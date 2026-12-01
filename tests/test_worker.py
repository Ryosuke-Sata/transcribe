"""Preservation, sequential processing, UI policy and spawn/stop regression tests."""
import csv
from pathlib import Path
import queue
import tempfile
import time
import tkinter as tk
import unittest
from unittest.mock import patch
import numpy as np

from app import TranscribeApp
from ui import TranscribeView
import worker


def blocking_worker(events, paths, model, language, device, precision, engine="faster-whisper"):
    events.put(("backend_status", "モデル初期化中"))
    while True:
        time.sleep(0.1)


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.audio = Path(self.temp.name) / "講義.mp4"
        self.audio.touch()
        self.events = queue.Queue()

    class FakeTranscriber:
        def __init__(self, fail=False):
            self.fail = fail

        def load_audio(self, path):
            return np.zeros(16000), 1.0

        def transcribe_audio(self, audio, **callbacks):
            callbacks["on_segments"]([{"start": 0, "end": 0.5, "text": "確定した文。" * 20}])
            if self.fail:
                raise RuntimeError("CUDA failure during inference")
            callbacks["on_progress"](1, 1)

    def test_existing_output_is_preserved_and_csv_quoted(self):
        old = self.audio.with_suffix(".txt")
        old.write_text("以前の結果", encoding="utf-8")
        worker._transcribe_one_file(self.events, self.FakeTranscriber(), str(self.audio), 1, 1, "ja")
        self.assertEqual(old.read_text(encoding="utf-8"), "以前の結果")
        output = self.audio.with_name("講義_1.txt")
        with output.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertTrue(rows)
        self.assertTrue(all(len(row) == 2 for row in rows))
        self.assertEqual("".join(row[1] for row in rows), "確定した文。" * 20)

    def test_saved_sentences_survive_inference_failure(self):
        with self.assertRaisesRegex(RuntimeError, "CUDA"):
            worker._transcribe_one_file(self.events, self.FakeTranscriber(True),
                                        str(self.audio), 1, 1, None)
        output = self.audio.with_suffix(".txt")
        self.assertTrue(output.read_text(encoding="utf-8").strip())
        events = list(self.events.queue)
        self.assertTrue(any(event[0] == "text_saved" for event in events))
        self.assertFalse(any(event[0] == "file_finished" for event in events))

    def test_multiple_files_continue_after_file_error_and_count_failures(self):
        fake = self.FakeTranscriber()
        fake.load_model = lambda name: None
        fake.close = lambda: None
        with patch.object(worker, "ensure_ffmpeg", return_value=(Path("ffmpeg.exe"), False)),              patch.object(worker, "WhisperTranscriber", return_value=fake),              patch.object(worker, "_transcribe_one_file", side_effect=[RuntimeError("bad media"), None]) as transcribe:
            worker.transcribe_worker(self.events, ["bad.mp4", "good.mp4"], "tiny", None)
        self.assertEqual(transcribe.call_count, 2)
        self.assertEqual(list(self.events.queue)[-1], ("all_finished", 1))


class GuiTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_defaults_and_cpu_build_controls(self):
        with patch("ui.build_variant", return_value="cpu"):
            view = TranscribeView(self.root)
        self.assertEqual(view.get_model(), "small")
        self.assertEqual(view.get_device(), "auto")
        self.assertEqual(view.get_cpu_precision(), "float32")
        self.assertNotIn("NVIDIA GPU (CUDA)", view.device_combo.cget("values"))
        view.set_running(True)
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "disabled")
        view.set_running(False)
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "readonly")

    def test_explicit_gpu_disables_cpu_precision(self):
        with patch("ui.build_variant", return_value="cuda"):
            view = TranscribeView(self.root)
        view.device_var.set("NVIDIA GPU (CUDA)")
        view._update_device_controls()
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "disabled")
        view.device_var.set("CPU")
        view._update_device_controls()
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "readonly")

    def test_openai_selection_uses_fp32_and_locks_int8_while_preserving_faster_setting(self):
        view = TranscribeView(self.root)
        self.assertEqual(view.get_engine(), "faster-whisper")
        view.cpu_precision_var.set("INT8（速度・メモリ効率を重視）")
        view.engine_var.set("OpenAI Whisper")
        view._update_device_controls()
        self.assertEqual(view.get_engine(), "openai-whisper")
        self.assertEqual(view.get_cpu_precision(), "float32")
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "disabled")
        view.set_running(True)
        self.assertEqual(str(view.engine_combo.cget("state")), "disabled")
        view.set_running(False)
        view.engine_var.set("faster-whisper")
        view._update_device_controls()
        self.assertEqual(view.get_cpu_precision(), "int8")
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "readonly")

    def test_model_initialization_can_be_stopped_and_restarted(self):
        app = TranscribeApp(self.root)
        with tempfile.TemporaryDirectory() as folder:
            audio = str(Path(folder) / "input.wav")
            Path(audio).touch()
            with patch("app.transcribe_worker", blocking_worker):
                for _ in range(2):
                    app.view.audio_paths.append(audio)
                    app.start_transcription()
                    process = app.worker_process
                    deadline = time.monotonic() + 10
                    while time.monotonic() < deadline:
                        self.root.update()
                        if "モデル初期化中" in app.view.status_var.get():
                            break
                        time.sleep(0.02)
                    self.assertTrue(process.is_alive())
                    app.stop_transcription()
                    while app.worker_process is not None and time.monotonic() < deadline:
                        self.root.update()
                        time.sleep(0.02)
                    self.assertIsNone(app.worker_process)
                    self.assertFalse(process.is_alive())
                    self.assertFalse(app.view._running)

    def test_unexpected_worker_exit_does_not_leave_gui_busy(self):
        app = TranscribeApp(self.root)
        process = app.mp_context.Process(target=int)
        process.start()
        process.join(10)
        app.worker_process = process
        app.event_queue = app.mp_context.Queue()
        app.view.set_running(True)
        with patch.object(app.view, "show_error"):
            for _ in range(4):
                app._read_worker_events()
        self.assertIsNone(app.worker_process)
        # The scheduled cleanup restores the start controls.
        deadline = time.monotonic() + 2
        while app.view._running and time.monotonic() < deadline:
            self.root.update()
            time.sleep(0.02)
        self.assertFalse(app.view._running)

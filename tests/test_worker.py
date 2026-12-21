"""Preservation, sequential processing, UI policy and spawn/stop regression tests."""
import csv
import os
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


def blocking_worker(events, paths, model, language, device, precision):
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
        if os.name != "nt" and not os.environ.get("DISPLAY"):
            self.skipTest("Tk needs a display; Windows CI runs these GUI tests")
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_defaults_and_cpu_build_controls(self):
        with patch("ui.load_settings", return_value={"model":"small", "gpu_enabled":False}):
            view = TranscribeView(self.root)
        self.assertEqual(view.get_model(), "small")
        self.assertEqual(view.get_device(), "cpu")
        self.assertEqual(view.get_cpu_precision(), "float32")
        self.assertEqual(tuple(view.model_combo.cget("values")), tuple(view.MODELS))
        self.assertNotIn("品質比較は未実施", view.device_info_var.get())
        self.assertEqual(view.gpu_button.winfo_manager(), "")
        self.assertEqual(view.device_combo.winfo_manager(), "")
        view.set_running(True)
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "disabled")
        view.set_running(False)
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "readonly")

    def test_gpu_preference_uses_automatic_fallback(self):
        with patch("ui.load_settings", return_value={"model":"large-v3", "gpu_enabled":True}):
            view = TranscribeView(self.root)
        view.set_gpu_state(True, True)
        self.assertEqual(view.get_model(), "large-v3")
        self.assertEqual(view.get_device(), "auto")
        self.assertEqual(view.device_combo.winfo_manager(), "grid")
        self.assertEqual(view.gpu_button.winfo_manager(), "")
        self.assertEqual(str(view.cpu_precision_combo.cget("state")), "readonly")

    def test_gpu_setup_control_only_shows_when_needed(self):
        with patch("ui.load_settings", return_value={"model":"small", "gpu_enabled":False}):
            view = TranscribeView(self.root)
        view.set_gpu_state(True, False)
        self.assertEqual(view.gpu_button.winfo_manager(), "grid")
        self.assertEqual(view.device_combo.winfo_manager(), "")
        view.device_var.set("自動（GPU優先）")
        self.assertEqual(view.get_device(), "cpu")
        view.set_gpu_preparing(True)
        self.assertEqual(str(view.gpu_button.cget("state")), "disabled")
        view.set_gpu_preparing(False)
        view.set_gpu_state(True, True, prefer_auto=True)
        self.assertEqual(view.gpu_button.winfo_manager(), "")
        self.assertEqual(view.get_device(), "auto")
        view.set_device_info({"model": "small", "device_name": "CPU", "compute_type": "float32"})
        self.assertIn("処理デバイス: CPU", view.device_info_var.get())

    def test_gpu_detection_does_not_download_and_decline_does_not_prepare(self):
        with patch("app.threading.Thread"), patch("app.gpu_available", return_value=False), \
             patch("app.runtime_ready") as ready:
            app = TranscribeApp(self.root)
            app._probe_gpu()
            app._read_gpu_events()
        ready.assert_not_called()
        self.assertFalse(app.view.can_prepare_gpu())
        with patch.object(app.view, "confirm_gpu_download") as confirm, patch("app.enable_gpu") as download:
            app.enable_gpu()
        confirm.assert_not_called()
        download.assert_not_called()

        app.view.set_gpu_state(True, False)
        with patch.object(app.view, "confirm_gpu_download", return_value=False) as confirm, \
             patch("app.enable_gpu") as download:
            app.enable_gpu()
        confirm.assert_called_once()
        download.assert_not_called()
        self.assertFalse(app._gpu_busy)

    def test_completed_gpu_setup_hides_button_and_selects_auto(self):
        with patch("app.threading.Thread"):
            app = TranscribeApp(self.root)
        app.view.set_gpu_state(True, False)
        app._gpu_events.put(("done", 1200000000))
        with patch("app.save_settings") as save:
            app._read_gpu_events()
        save.assert_called_once_with(gpu_enabled=True)
        self.assertEqual(app.view.gpu_button.winfo_manager(), "")
        self.assertEqual(app.view.get_device(), "auto")
        app.view.device_var.set("CPU")
        self.assertEqual(app.view.get_device(), "cpu")

    def test_engine_control_is_absent(self):
        view = TranscribeView(self.root)
        self.assertFalse(hasattr(view, "engine_combo"))
        view.set_running(True)
        self.assertEqual(str(view.gpu_button.cget("state")), "disabled")
        view.set_running(False)
        self.assertEqual(str(view.gpu_button.cget("state")), "normal")
        self.assertEqual(view.gpu_button.winfo_manager(), "")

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

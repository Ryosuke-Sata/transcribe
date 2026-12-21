"""Policy tests for device selection, fallback, lazy segments and offline models."""
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
import numpy as np

import model_store
import transcriber


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.ct = types.SimpleNamespace(
            __version__="test",
            get_cuda_device_count=Mock(return_value=1),
            get_supported_compute_types=Mock(side_effect=lambda device, index: (
                {"float16", "float32"} if device == "cuda" else {"float32", "int8"}
            )),
        )
        self.construct = Mock(side_effect=self.make_model)
        self.patches = [
            patch.dict("sys.modules", {"ctranslate2": self.ct,
                "faster_whisper": types.SimpleNamespace(WhisperModel=self.construct)}),
            patch.object(transcriber, "runtime_ready", return_value=True),
            patch.object(transcriber, "configure_cuda_libraries"),
            patch.object(transcriber, "prepare_model", return_value=Path("local-model")),
            patch.object(transcriber, "gpu_name", return_value="Test GPU"),
        ]
        for patcher in self.patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.status = []
        self.info = []

    @staticmethod
    def make_model(*args, **kwargs):
        model = Mock()
        model.model.compute_type = kwargs["compute_type"]
        model.transcribe.return_value = (iter(()), types.SimpleNamespace(
            language="ja", language_probability=0.99))
        return model

    def backend(self, device="auto", precision="float32"):
        backend = transcriber.WhisperTranscriber(device, precision,
            self.status.append, self.info.append)
        self.addCleanup(backend.close)
        return backend

    def test_cpu_never_queries_cuda(self):
        backend = self.backend("cpu")
        backend.load_model("small")
        self.ct.get_cuda_device_count.assert_not_called()
        self.assertEqual(self.info[-1]["compute_type"], "float32")
        self.assertEqual(self.construct.call_args.kwargs["cpu_threads"],
                         max(1, (os.cpu_count() or 1) - 1))

    def test_without_optional_runtime_auto_stays_on_cpu(self):
        with patch.object(transcriber, "runtime_ready", return_value=False):
            self.backend().load_model("small")
        self.ct.get_cuda_device_count.assert_not_called()
        self.assertEqual(self.construct.call_args.kwargs["device"], "cpu")

    def test_without_optional_runtime_explicit_cuda_fails(self):
        with patch.object(transcriber, "runtime_ready", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "GPUライブラリが未準備"):
                self.backend("cuda").load_model("small")
        self.construct.assert_not_called()

    def test_absent_gpu_auto_cpu_but_explicit_errors(self):
        self.ct.get_cuda_device_count.return_value = 0
        self.backend().load_model("small")
        self.assertEqual(self.info[-1]["device"], "cpu")
        with self.assertRaisesRegex(RuntimeError, "NVIDIA"):
            self.backend("cuda").load_model("small")

    def test_auto_probes_cuda_before_announcing_ready(self):
        backend = self.backend()
        backend.load_model("small")
        self.assertEqual(backend.device, "cuda")
        self.assertEqual(self.info[-1]["compute_type"], "float16")
        self.construct.return_value  # constructor side effect returns a real test object
        self.assertEqual(self.construct.call_args.kwargs["compute_type"], "float16")

    def test_gpu_kernel_failure_retries_cpu_once(self):
        failed = self.make_model(compute_type="float16")
        failed.transcribe.side_effect = RuntimeError("cuDNN DLL not found")
        cpu = self.make_model(compute_type="int8")
        self.construct.side_effect = [failed, cpu]
        backend = self.backend(precision="int8")
        backend.load_model("small")
        self.assertEqual(self.construct.call_count, 2)
        failed.model.unload_model.assert_called_once()
        self.assertEqual(self.info[-1]["device"], "cpu")
        self.assertEqual(self.info[-1]["compute_type"], "int8")

    def test_explicit_cuda_does_not_fallback(self):
        self.construct.side_effect = RuntimeError("CUDA out of memory")
        with self.assertRaisesRegex(RuntimeError, "メモリ"):
            self.backend("cuda").load_model("large")
        self.assertEqual(self.construct.call_count, 1)

    def test_bad_model_and_download_do_not_fallback(self):
        self.construct.side_effect = RuntimeError("Invalid model binary")
        with self.assertRaisesRegex(RuntimeError, "Invalid model"):
            self.backend().load_model("small")
        self.assertEqual(self.construct.call_count, 1)
        self.construct.reset_mock()
        with patch.object(transcriber, "prepare_model", side_effect=RuntimeError("Download error")):
            with self.assertRaisesRegex(RuntimeError, "Download"):
                self.backend().load_model("small")
        self.construct.assert_not_called()

    def test_bad_model_mentions_cuda_does_not_fallback(self):
        self.construct.side_effect = RuntimeError("Invalid model binary in cuda-model.bin")
        with self.assertRaisesRegex(RuntimeError, "Invalid model binary"):
            self.backend().load_model("small")
        self.assertEqual(self.construct.call_count, 1)

    def test_cpu_memory_error_is_actionable(self):
        self.construct.side_effect = MemoryError()
        with self.assertRaisesRegex(RuntimeError, "メモリ"):
            self.backend("cpu").load_model("large")
        self.assertEqual(self.construct.call_count, 1)

    def test_non_supported_int8_uses_fp32_and_reports_it(self):
        self.ct.get_supported_compute_types.side_effect = lambda *args: {"float32"}
        self.backend("cpu", "int8").load_model("small")
        self.assertTrue(any("INT8" in text for text in self.status))
        self.assertEqual(self.info[-1]["compute_type"], "float32")

    def test_reuse_key_contains_precision_and_model(self):
        backend = self.backend("cpu")
        backend.load_model("small")
        backend.load_model("small")
        self.assertEqual(self.construct.call_count, 1)
        old = backend.model
        backend.cpu_precision = "int8"
        backend.load_model("small")
        old.model.unload_model.assert_called_once()
        backend.load_model("base")
        self.assertEqual(self.construct.call_count, 3)

    def test_lazy_segments_settings_and_completion_progress(self):
        backend = self.backend("cpu")
        backend.load_model("tiny")
        observed = []
        def segments():
            for end, text in [(0.5, "最初。"), (1.0, "次。")]:
                observed.append(text)
                yield types.SimpleNamespace(start=end - 0.5, end=end, text=text)
        backend.model.transcribe.return_value = (segments(), types.SimpleNamespace(
            language="ja", language_probability=1.0))
        saved, progress, languages = [], [], []
        result = backend.transcribe_audio(np.zeros(16000, np.float32),
            on_segments=saved.extend, on_progress=lambda *args: progress.append(args),
            on_language=lambda *args: languages.append(args))
        self.assertEqual(len(observed), 2)
        self.assertEqual(saved[-1]["text"], "次。")
        self.assertLess(progress[-2][0], 1)
        self.assertEqual(progress[-1], (1, 1))
        self.assertEqual(result["segment_count"], 2)
        settings = backend.model.transcribe.call_args.kwargs
        self.assertEqual(settings["beam_size"], 1)
        self.assertFalse(settings["vad_filter"])
        self.assertFalse(settings["word_timestamps"])
        self.assertEqual(languages[0][0], "ja")

    def test_inference_failure_no_retry_or_false_completion(self):
        backend = self.backend("cpu")
        backend.load_model("tiny")
        def segments():
            yield types.SimpleNamespace(start=0, end=0.5, text="確定。")
            raise RuntimeError("CUDA out of memory")
        backend.model.transcribe.return_value = (segments(), types.SimpleNamespace(
            language="ja", language_probability=1.0))
        saved, progress = [], []
        with self.assertRaisesRegex(RuntimeError, "メモリ"):
            backend.transcribe_audio(np.zeros(16000, np.float32),
                on_segments=saved.extend, on_progress=lambda *x: progress.append(x))
        self.assertEqual(len(saved), 1)
        self.assertLess(progress[-1][0], 1)
        self.assertEqual(self.construct.call_count, 1)


class ModelStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        patcher = patch.object(model_store, "data_directory", return_value=self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.snapshot = self.root / "models/models--Systran--faster-whisper-tiny/snapshots" / model_store.MODELS["tiny"][1]
        self.snapshot.mkdir(parents=True)
        self.env = patch.dict(os.environ, {"HF_HUB_OFFLINE": "1", "TRANSCRIBE_OFFLINE": "1"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def complete(self, vocabulary="vocabulary.txt"):
        for name in (*model_store.REQUIRED_FILES, vocabulary):
            (self.snapshot / name).write_bytes(b"fixture")

    def test_complete_cache_never_calls_hub(self):
        self.complete()
        with patch("huggingface_hub.snapshot_download", side_effect=AssertionError("Network attempted")):
            self.assertEqual(model_store.prepare_model("tiny"), self.snapshot)

    def test_vocabulary_json_is_also_accepted(self):
        self.complete("vocabulary.json")
        self.assertTrue(model_store.snapshot_complete(self.snapshot))

    def test_partial_model_offline_fails_without_download(self):
        (self.snapshot / "model.bin").write_bytes(b"partial")
        with patch("huggingface_hub.snapshot_download") as download:
            with self.assertRaisesRegex(RuntimeError, "オンライン"):
                model_store.prepare_model("tiny")
            download.assert_not_called()

    def test_empty_file_is_incomplete(self):
        self.complete()
        (self.snapshot / "model.bin").write_bytes(b"")
        self.assertFalse(model_store.snapshot_complete(self.snapshot))

    def test_online_download_uses_fixed_revision(self):
        with patch.dict(os.environ, {"HF_HUB_OFFLINE": "0", "TRANSCRIBE_OFFLINE": "0"}):
            def acquire(**kwargs):
                self.complete()
                self.assertEqual(kwargs["revision"], model_store.MODELS["tiny"][1])
                return str(self.snapshot)
            with patch("huggingface_hub.snapshot_download", side_effect=acquire):
                self.assertEqual(model_store.prepare_model("tiny"), self.snapshot)

    def test_unknown_model_is_rejected(self):
        with self.assertRaises(ValueError):
            model_store.prepare_model("../other")

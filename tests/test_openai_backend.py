"""Engine isolation, original decoding defaults and model-cache integrity."""
from contextlib import nullcontext
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

import numpy as np

import openai_backend
import openai_model_store
from whisper_observer import WhisperTranscribeObserver


class OpenAIBackendTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock()
        self.model.dims.n_mels = 80
        self.model.transcribe.return_value = {"language": "ja", "segments": [
            {"start": 0, "end": 1, "text": "テスト。"}]}
        self.torch = types.SimpleNamespace(
            __version__="test", cuda=Mock(), set_num_threads=Mock(),
            no_grad=nullcontext, zeros=Mock(), tensor=Mock(), float16="float16",
        )
        self.torch.cuda.is_available.return_value = True
        self.whisper = types.SimpleNamespace(load_model=Mock(return_value=self.model))
        self.status, self.info = [], []
        for patcher in (
            patch.dict(sys.modules, torch=self.torch, whisper=self.whisper),
            patch.object(openai_backend, "build_variant", return_value="cuda"),
            patch.object(openai_backend.metadata, "version", return_value="20250625"),
            patch.object(openai_model_store, "prepare_openai_model", return_value=Path("large-v3.pt")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def backend(self, device="auto", precision="float32"):
        backend = openai_backend.OpenAIWhisperTranscriber(
            device, precision, self.status.append, self.info.append)
        self.addCleanup(backend.close)
        return backend

    def test_cpu_never_probes_cuda_and_uses_fp32(self):
        backend = self.backend("cpu", "int8")
        backend.load_model("large")
        self.torch.cuda.is_available.assert_not_called()
        self.assertEqual(backend.compute_type, "float32")
        self.assertEqual(self.whisper.load_model.call_args.kwargs["device"], "cpu")

    def test_cpu_build_auto_never_probes_cuda(self):
        with patch.object(openai_backend, "build_variant", return_value="cpu"):
            self.backend().load_model("tiny")
        self.torch.cuda.is_available.assert_not_called()

    def test_cpu_build_disallows_explicit_gpu(self):
        with patch.object(openai_backend, "build_variant", return_value="cpu"):
            with self.assertRaisesRegex(RuntimeError, "CPU版"):
                self.backend("cuda").load_model("tiny")

    def test_gpu_probes_encoder_and_decoder_before_reporting_ready(self):
        backend = self.backend("cuda")
        backend.load_model("large")
        self.model.encoder.assert_called_once()
        self.model.decoder.assert_called_once()
        self.model.half.assert_not_called()  # Original LayerNorm weights must stay FP32.
        self.assertEqual(self.info[-1]["compute_type"], "float16")
        self.assertEqual(self.info[-1]["engine"], "OpenAI Whisper")

    def test_auto_falls_back_once_before_saving(self):
        self.whisper.load_model.side_effect = [RuntimeError("CUDA kernel failed"), self.model]
        backend = self.backend()
        backend.load_model("small")
        self.assertEqual(self.whisper.load_model.call_count, 2)
        self.assertEqual(backend.device, "cpu")

    def test_explicit_gpu_does_not_fall_back(self):
        self.whisper.load_model.side_effect = RuntimeError("CUDA kernel failed")
        with self.assertRaisesRegex(RuntimeError, "CUDA"):
            self.backend("cuda").load_model("small")
        self.assertEqual(self.whisper.load_model.call_count, 1)

    def test_model_error_does_not_trigger_cpu_retry(self):
        with patch.object(openai_model_store, "prepare_openai_model", side_effect=RuntimeError("bad checkpoint")):
            with self.assertRaisesRegex(RuntimeError, "checkpoint"):
                self.backend().load_model("small")
        self.whisper.load_model.assert_not_called()

    def test_missing_cuda_auto_cpu_explicit_error(self):
        self.torch.cuda.is_available.return_value = False
        self.backend().load_model("tiny")
        with self.assertRaisesRegex(RuntimeError, "PyTorch"):
            self.backend("cuda").load_model("tiny")

    def test_cuda_detection_error_auto_uses_cpu(self):
        self.torch.cuda.is_available.side_effect = RuntimeError("driver check failed")
        backend = self.backend()
        backend.load_model("tiny")
        self.assertEqual(backend.device, "cpu")

    def test_uses_original_defaults_and_emits_results_once(self):
        backend = self.backend("cpu")
        backend.load_model("tiny")
        segments, languages = [], []
        backend.transcribe_audio(np.zeros(16000), language="ja",
                                 on_segments=segments.extend,
                                 on_language=lambda *values: languages.append(values))
        options = self.model.transcribe.call_args.kwargs
        self.assertFalse(options["fp16"])
        self.assertEqual(options["task"], "transcribe")
        self.assertTrue(options["condition_on_previous_text"])
        self.assertNotIn("best_of", options)
        self.assertNotIn("beam_size", options)
        self.assertEqual(len(segments), 1)
        self.assertEqual(languages, [("ja", None)])


class OpenAIModelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.payload = b"verified model"
        self.digest = hashlib.sha256(self.payload).hexdigest()
        url = f"https://example.test/{self.digest}/large-v3.pt"
        self.whisper = types.SimpleNamespace(_MODELS={"large-v3": url})
        self.cache = self.root / "models/openai-whisper/large-v3.pt"
        for patcher in (
            patch.dict(sys.modules, whisper=self.whisper),
            patch.object(openai_model_store, "data_directory", return_value=self.root),
            patch.dict(os.environ, TRANSCRIBE_OFFLINE="1", XDG_CACHE_HOME=str(self.root / "legacy")),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_cached_weights_work_offline_without_network(self):
        self.cache.parent.mkdir(parents=True)
        self.cache.write_bytes(self.payload)
        with patch.object(openai_model_store.urllib.request, "urlopen") as request:
            self.assertEqual(openai_model_store.prepare_openai_model("large"), self.cache)
        request.assert_not_called()

    def test_reuses_verified_legacy_cache_without_moving_it(self):
        legacy = self.root / "legacy/whisper/large-v3.pt"
        legacy.parent.mkdir(parents=True)
        legacy.write_bytes(self.payload)
        self.assertEqual(openai_model_store.prepare_openai_model("large"), legacy)
        self.assertFalse(self.cache.exists())

    def test_missing_or_corrupt_weights_fail_offline_without_network(self):
        self.cache.parent.mkdir(parents=True)
        self.cache.write_bytes(b"corrupt")
        with patch.object(openai_model_store.urllib.request, "urlopen") as request:
            with self.assertRaisesRegex(RuntimeError, "未取得または破損"):
                openai_model_store.prepare_openai_model("large")
        request.assert_not_called()

    def test_bad_download_is_never_promoted_to_ready_cache(self):
        response = io.BytesIO(b"corrupt")
        response.headers = {}
        with patch.dict(os.environ, TRANSCRIBE_OFFLINE="0", HF_HUB_OFFLINE="0"), \
                patch.object(openai_model_store.urllib.request, "urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                openai_model_store.prepare_openai_model("large")
        self.assertFalse(self.cache.exists())
        self.assertFalse(list(self.cache.parent.glob("*.part")))


class ObserverTests(unittest.TestCase):
    def test_streams_before_error_and_restores_existing_trace(self):
        namespace = {"__name__": "whisper.transcribe"}
        exec("def transcribe():\n all_segments = []\n seek = 0\n content_frames = 100\n"
             " all_segments.append({'start':0,'end':1,'text':'saved'})\n"
             " seek = 100\n raise RuntimeError('inference failed')", namespace)
        segments, progress = [], []
        previous = sys.gettrace()
        observer = WhisperTranscribeObserver(segments.extend, lambda *args: progress.append(args))
        with self.assertRaisesRegex(RuntimeError, "inference failed"):
            observer.run(namespace["transcribe"])
        self.assertEqual([s["text"] for s in segments], ["saved"])
        self.assertTrue(all(done < total for done, total in progress))
        self.assertIs(sys.gettrace(), previous)

    def test_final_result_is_not_duplicated(self):
        namespace = {"__name__": "whisper.transcribe"}
        exec("def transcribe():\n all_segments = [{'start':0,'end':1,'text':'once'}]\n"
             " seek = 100\n content_frames = 100\n return {'segments':all_segments}", namespace)
        segments, progress = [], []
        observer = WhisperTranscribeObserver(segments.extend, lambda *args: progress.append(args))
        observer.run(namespace["transcribe"])
        self.assertEqual(len(segments), 1)
        self.assertEqual(progress[-1], (1, 1))

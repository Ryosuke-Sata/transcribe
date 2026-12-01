"""Original OpenAI Whisper backend; imported only in its worker process."""
import gc
import importlib.metadata as metadata

from runtime_config import build_variant
from transcriber import WhisperTranscriber, cuda_error, describe_error


class OpenAIWhisperTranscriber(WhisperTranscriber):
    def close(self):
        model, self.model = self.model, None
        self._key = None
        if model is not None:
            del model
            gc.collect()
            if self.device == "cuda":
                import torch
                torch.cuda.empty_cache()

    def _select_torch_device(self, torch):
        if self.requested_device == "cuda" and build_variant() == "cpu":
            raise RuntimeError("この配布物はCPU版です。GPU対応版を使用してください。")
        if self.requested_device == "cpu" or build_variant() == "cpu":
            return "cpu"
        try:
            if torch.cuda.is_available():
                return "cuda"
            reason = "利用可能なCUDA GPUがありません。"
        except Exception as exc:
            reason = str(exc)
        if self.requested_device == "cuda":
            raise RuntimeError("OpenAI Whisper用のCUDA対応PyTorchを使用できません。CPUを選択するか、READMEのGPU用インストール手順を確認してください。\n" + reason)
        self.notify("OpenAI WhisperでCPUを使用します: " + reason)
        return "cpu"

    def load_model(self, model_name):
        import torch
        import whisper
        from openai_model_store import prepare_openai_model

        if metadata.version("openai-whisper") != "20250625":
            raise RuntimeError("OpenAI Whisperは20250625版を使用してください。requirements.txtを確認してください。")
        if self.cpu_precision == "int8":
            self.notify("OpenAI WhisperはCPU INT8非対応のため、CPU実行時はFP32を使用します。")
        device = self._select_torch_device(torch)
        if self.model is not None and self._key == (model_name, device):
            return
        self.close()
        checkpoint = prepare_openai_model(model_name, self.notify)
        torch.set_num_threads(self.cpu_threads)

        def initialize(target):
            self.notify(f"OpenAI Whisperモデル初期化: {target}")
            model = whisper.load_model(str(checkpoint), device=target)
            try:
                if target == "cuda":
                    # Exercise both encoder and decoder kernels before opening outputs.
                    with torch.no_grad():
                        features = model.encoder(torch.zeros(
                            (1, model.dims.n_mels, 3000), device=target, dtype=torch.float16))
                        model.decoder(torch.tensor([[50258]], device=target), features)
                return model
            except Exception:
                del model
                gc.collect()
                if target == "cuda":
                    torch.cuda.empty_cache()
                raise

        try:
            self.model = initialize(device)
        except Exception as exc:
            if device != "cuda" or self.requested_device != "auto" or not cuda_error(exc):
                raise RuntimeError(describe_error(exc)) from exc
            self.notify("GPU初期化失敗。保存開始前にCPUで1回だけ再試行します。\n" + str(exc))
            device = "cpu"
            self.model = initialize(device)
        self.device = device
        self.model_name = model_name
        self.compute_type = "float16" if device == "cuda" else "float32"
        self._key = (model_name, device)
        self.on_device({
            "variant": build_variant(), "engine": "OpenAI Whisper",
            "engine_version": metadata.version("openai-whisper"),
            "torch_version": torch.__version__, "device": device,
            "device_name": torch.cuda.get_device_name(0) if device == "cuda" else "CPU",
            "compute_type": self.compute_type, "model": model_name,
            "requested_device": self.requested_device, "requested_precision": self.cpu_precision,
            "model_revision": checkpoint.name, "cpu_threads": self.cpu_threads,
        })

    def transcribe_audio(self, audio, language=None, on_segments=None,
                         on_progress=None, on_language=None):
        from whisper_observer import WhisperTranscribeObserver
        if self.model is None:
            raise RuntimeError("モデルが読み込まれていません。")
        observer = WhisperTranscribeObserver(on_segments, on_progress)
        self.notify("OpenAI Whisperで文字起こし中（確定区間ごとに保存します）")
        try:
            result = observer.run(lambda: self.model.transcribe(
                audio, language=language, task="transcribe", verbose=None,
                fp16=self.device == "cuda", condition_on_previous_text=True,
                word_timestamps=False,
            ))
            if on_language:
                on_language(result["language"], None)
            return {"segment_count": len(result["segments"]), "language": result["language"]}
        except Exception as exc:
            raise RuntimeError(describe_error(exc)) from exc

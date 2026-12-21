"""faster-whisper inference on CPU/CUDA, with public segment callbacks."""
import ctypes
import gc
import importlib.metadata as metadata
import os
import subprocess

import numpy as np

from model_store import MODELS, prepare_model
from runtime_config import configure_cuda_libraries
from gpu_runtime import runtime_ready

SAMPLE_RATE = 16000


def cuda_error(exc):
    text = str(exc).lower()
    # Do not interpret a model/data error mentioning a CUDA-named path as a GPU failure.
    if any(word in text for word in (
        "invalid model", "unsupported model binary", "corrupt", "unable to open file",
        "failed to open file", "tokenizer", "download",
    )):
        return False
    return any(word in text for word in (
        "cuda", "cublas", "cudnn", "no kernel image", "invalid device function",
        "unsupported gpu architecture",
    ))


def describe_error(exc):
    text = str(exc)
    if text.startswith(("メモリが不足しています。", "CUDAでの処理に失敗しました。")):
        return text
    if isinstance(exc, MemoryError) or any(word in text.lower() for word in (
        "out of memory", "not enough memory", "bad_alloc", "unable to allocate", "alloc_failed",
    )):
        return "メモリが不足しています。小さいモデルを選択してください。GPUの場合はCPUへの切り替えも試せます。\n" + text
    if cuda_error(exc):
        return "CUDAでの処理に失敗しました。ドライバー・GPU対応版のDLLを確認するか、CPUを選択してください。\n" + text
    return text


def gpu_name():
    try:
        driver = ctypes.WinDLL("nvcuda.dll")
        name = ctypes.create_string_buffer(256)
        if driver.cuInit(0) == 0 and driver.cuDeviceGetName(name, len(name), 0) == 0:
            return name.value.decode("utf-8")
    except (AttributeError, OSError):
        pass
    return "NVIDIA GPU (CUDA:0)"


class WhisperTranscriber:
    """Keep the existing controller API, replacing only the inference backend."""
    def __init__(self, device="auto", cpu_precision="float32", on_status=None,
                 on_device=None):
        if device not in {"auto", "cpu", "cuda"}:
            raise ValueError("Unknown device")
        if cpu_precision not in {"float32", "int8"}:
            raise ValueError("Unknown CPU precision")
        self.requested_device = device
        self.cpu_precision = cpu_precision
        self.notify = on_status or (lambda text: None)
        self.on_device = on_device or (lambda info: None)
        self.model = None
        self.model_name = None
        self.device = None
        self.compute_type = None
        self._key = None
        self.cpu_threads = max(1, (os.cpu_count() or 1) - 1)

    def close(self):
        model, self.model = self.model, None
        self._key = None
        if model is not None:
            try:
                model.model.unload_model()
            except Exception as exc:
                self.notify("モデル解放時の通知: " + str(exc))
            finally:
                del model
                gc.collect()

    def _select_device(self, ct):
        if self.requested_device == "cpu":
            return "cpu"
        if not runtime_ready():
            if self.requested_device == "cuda":
                raise RuntimeError("GPUライブラリが未準備です。画面からGPUを有効にしてください。")
            self.notify("GPUライブラリが未準備のためCPUを使用します。")
            return "cpu"
        try:
            if ct.get_cuda_device_count() > 0 and "float16" in ct.get_supported_compute_types("cuda", 0):
                return "cuda"
            reason = "利用可能なFP16対応CUDA GPUがありません。"
        except Exception as exc:
            reason = str(exc)
        if self.requested_device == "cuda":
            raise RuntimeError("NVIDIA GPUを使用できません。CPUを選択してください。\n" + reason)
        self.notify("CPUへ切り替えます: " + reason)
        return "cpu"

    def load_model(self, model_name):
        if self.requested_device != "cpu" and runtime_ready():
            configure_cuda_libraries()
        import ctranslate2 as ct
        from faster_whisper import WhisperModel

        device = self._select_device(ct)
        precision = "float16" if device == "cuda" else self.cpu_precision
        supported = ct.get_supported_compute_types(device, 0)
        if precision not in supported:
            if device == "cpu" and precision == "int8" and "float32" in supported:
                self.notify("このCPUはINT8非対応のためFP32を使用します。")
                precision = "float32"
            else:
                raise RuntimeError(f"{device}で{precision}を利用できません: {sorted(supported)}")
        key = (model_name, device, precision)
        if self.model is not None and self._key == key:
            return
        self.close()
        # Model/network errors occur outside the GPU-fallback block.
        model_path = prepare_model(model_name, self.notify)

        def initialize(target, compute):
            self.notify(f"モデル初期化: {target} / {compute}")
            model = WhisperModel(
                str(model_path), device=target, device_index=0,
                compute_type=compute, cpu_threads=self.cpu_threads,
                num_workers=1, local_files_only=True,
            )
            try:
                # CUDA DLL loading and kernels may fail only on first inference.
                # Probe before any output text file is opened, allowing a safe CPU fallback.
                if target == "cuda":
                    parts, _ = model.transcribe(
                        np.zeros(SAMPLE_RATE, np.float32), language="en",
                        beam_size=1, max_new_tokens=1, vad_filter=False,
                        word_timestamps=False, condition_on_previous_text=False,
                    )
                    for _ in parts:
                        pass
                return model
            except Exception:
                model.model.unload_model()
                del model
                gc.collect()
                raise

        try:
            self.model = initialize(device, precision)
        except Exception as exc:
            if device != "cuda" or self.requested_device != "auto" or not cuda_error(exc):
                raise RuntimeError(describe_error(exc)) from exc
            self.notify("GPU初期化失敗。保存開始前にCPUで1回だけ再試行します。\n" + str(exc))
            gc.collect()
            device = "cpu"
            supported = ct.get_supported_compute_types("cpu", 0)
            precision = self.cpu_precision
            if precision not in supported and precision == "int8" and "float32" in supported:
                precision = "float32"
                self.notify("このCPUはINT8非対応のためFP32を使用します。")
            if precision not in supported:
                raise RuntimeError(f"CPUで{precision}を利用できません。") from exc
            self.model = initialize(device, precision)

        self.model_name, self.device, self.compute_type = model_name, device, precision
        self._key = (model_name, device, precision)
        info = {
            "engine": "faster-whisper",
            "engine_version": metadata.version("faster-whisper"),
            "ctranslate2": ct.__version__, "device": device,
            "device_name": gpu_name() if device == "cuda" else "CPU",
            "compute_type": str(self.model.model.compute_type),
            "requested_device": self.requested_device, "requested_precision": self.cpu_precision,
            "model": model_name, "model_revision": MODELS[model_name][1],
            "cpu_threads": self.cpu_threads,
            "model_storage_precision": "float16 reference (not INT8-quantized)",
        }
        self.on_device(info)

    @staticmethod
    def load_audio(audio_path):
        """
        音声・動画ファイルの音声を16kHz monoのNumPy配列として読み込む。

        WindowsではFFmpeg実行時に
        コンソールウィンドウを表示しない。

        Returns:
            tuple:
                音声データ
                音声時間（秒）
        """

        if not os.path.isfile(
            audio_path
        ):
            raise FileNotFoundError(
                "ファイルが見つかりません: "
                f"{audio_path}"
            )

        audio = (
            WhisperTranscriber
            ._load_audio_with_ffmpeg(
                audio_path
            )
        )

        duration = (
            len(audio)
            / SAMPLE_RATE
        )

        return (
            audio,
            duration,
        )

    @staticmethod
    def _load_audio_with_ffmpeg(
        audio_path,
    ):
        """
        FFmpegを使用して最初の音声トラックだけを
        16kHz mono PCMへ変換する。

        Whisperのload_audio()と同等の処理を行うが、
        WindowsではCREATE_NO_WINDOWを指定する。
        """

        command = [
            "ffmpeg",
            "-nostdin",
            "-threads",
            "0",
            "-i",
            audio_path,
            "-map",
            "0:a:0",
            "-vn",
            "-sn",
            "-dn",
            "-f",
            "s16le",
            "-ac",
            "1",
            "-acodec",
            "pcm_s16le",
            "-ar",
            str(
                SAMPLE_RATE
            ),
            "-",
        ]

        creation_flags = 0

        if os.name == "nt":
            creation_flags = getattr(
                subprocess,
                "CREATE_NO_WINDOW",
                0,
            )

        try:
            result = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
                creationflags=(
                    creation_flags
                ),
            )

        except FileNotFoundError as exc:
            raise RuntimeError(
                "FFmpegを実行できませんでした。"
            ) from exc

        except subprocess.CalledProcessError as exc:
            error_message = (
                exc.stderr.decode(
                    "utf-8",
                    errors="replace",
                )
            )

            if (
                "matches no streams" in error_message
                and "0:a:0" in error_message
            ):
                raise RuntimeError(
                    "選択したファイルに音声トラックがありません。"
                    "音声を含む音声・動画ファイルを選択してください。"
                ) from exc

            raise RuntimeError(
                "音声・動画ファイルの音声読み込みに"
                "失敗しました。"
                "\n"
                f"{error_message}"
            ) from exc

        return (
            np.frombuffer(
                result.stdout,
                np.int16,
            )
            .flatten()
            .astype(
                np.float32
            )
            / 32768.0
        )



    def transcribe_audio(self, audio, language=None, on_segments=None,
                         on_progress=None, on_language=None):
        if self.model is None:
            raise RuntimeError("モデルが読み込まれていません。")
        total = len(audio) / SAMPLE_RATE
        try:
            self.notify("言語判定・音声解析を開始します。")
            segments, info = self.model.transcribe(
                audio, language=language, task="transcribe",
                beam_size=1, best_of=5,
                temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
                condition_on_previous_text=True,
                word_timestamps=False, vad_filter=False,
            )
            if on_language:
                on_language(info.language, info.language_probability)
            self.notify("文字起こし中（認識区間の確定ごとに進捗を更新します）")
            count = 0
            for segment in segments:
                count += 1
                value = {"start": segment.start, "end": segment.end, "text": segment.text}
                if on_segments:
                    on_segments([value])
                if on_progress:
                    # Leave 100% for successful end, not the last observed segment.
                    on_progress(min(max(0.0, segment.end), max(0.0, total - 0.001)), total)
            if on_progress:
                on_progress(total, total)
            return {"segment_count": count, "language": info.language}
        except Exception as exc:
            raise RuntimeError(describe_error(exc)) from exc

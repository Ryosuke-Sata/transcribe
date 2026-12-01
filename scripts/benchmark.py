"""Repeat offline inference under fixed settings; never upload the input."""
import argparse
import difflib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from transcriber import WhisperTranscriber


def device_memory_sampler(device):
    """Optional NVML metric: whole device, including display/other applications."""
    if device != "cuda" or os.name != "nt":
        return lambda: None, lambda: None
    import ctypes
    try:
        library = ctypes.WinDLL("nvml.dll")
        if library.nvmlInit_v2() != 0:
            return lambda: None, lambda: None
        handle = ctypes.c_void_p()
        if library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
            library.nvmlShutdown()
            return lambda: None, lambda: None
        class Memory(ctypes.Structure):
            _fields_ = [("total", ctypes.c_ulonglong), ("free", ctypes.c_ulonglong),
                        ("used", ctypes.c_ulonglong)]
        def read():
            value = Memory()
            if library.nvmlDeviceGetMemoryInfo(handle, ctypes.byref(value)) == 0:
                return value.used
            return None
        return read, library.nvmlShutdown
    except (OSError, AttributeError):
        return lambda: None, lambda: None


def measure(audio_path, model, device, precision, repeats, condition, engine="faster-whisper"):
    import psutil
    from ffmpeg_manager import ensure_ffmpeg
    ffmpeg_path, _ = ensure_ffmpeg()
    ffmpeg_version = subprocess.run([str(ffmpeg_path), "-version"], check=True, capture_output=True, text=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.splitlines()[0]
    rss, vram = [], []
    read_vram, close_vram = device_memory_sampler(device)
    baseline_vram = read_vram()
    finished = threading.Event()
    def sample():
        process = psutil.Process()
        while not finished.wait(0.05):
            rss.append(process.memory_info().rss)
            used = read_vram()
            if used is not None:
                vram.append(used)
    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    backend_info = []
    if engine == "openai-whisper":
        from openai_backend import OpenAIWhisperTranscriber
        backend_type = OpenAIWhisperTranscriber
    else:
        backend_type = WhisperTranscriber
    backend = backend_type(device, precision, on_device=backend_info.append)
    total_started = time.perf_counter()
    report = {"audio_file": Path(audio_path).name, "ffmpeg_version": ffmpeg_version, "condition": condition,
              "system": platform.platform(), "processor": platform.processor(),
              "logical_cpus": os.cpu_count(), "ram_bytes": psutil.virtual_memory().total,
              "runs": [], "warmup_runs": 1, "repeats": repeats,
              "decode": {"beam_size": 1, "best_of": 5,
                         "temperature": [0, 0.2, 0.4, 0.6, 0.8, 1],
                         "condition_on_previous_text": True, "vad_filter": False,
                         "word_timestamps": False, "batched": False},
              "notes": "Offline cached models. Initialization includes CUDA kernel probe. RSS covers this process. VRAM is optional NVML whole-device usage, including display/other applications; not process allocation."}
    if engine == "openai-whisper":
        report["decode"] = {"implementation": "OpenAI Whisper 20250625 Python API defaults",
                                    "fp16": device == "cuda", "condition_on_previous_text": True,
                                    "word_timestamps": False, "task": "transcribe"}
    try:
        started = time.perf_counter()
        backend.load_model(model)
        report["initialization_seconds"] = time.perf_counter() - started
        report["backend"] = backend_info[-1]
        started = time.perf_counter()
        audio, duration = backend.load_audio(str(audio_path))
        report["audio_extraction_seconds"] = time.perf_counter() - started
        report["audio_seconds"] = duration
        for run in range(repeats + 1):
            segments = []
            started = time.perf_counter()
            backend.transcribe_audio(audio, on_segments=segments.extend)
            elapsed = time.perf_counter() - started
            transcript = "".join(segment["text"] for segment in segments)
            if run:
                report["runs"].append({"inference_seconds": elapsed,
                                       "rtf": elapsed / duration if duration else None,
                                       "transcript": transcript, "segments": segments})
            else:
                report["warmup_seconds"] = elapsed
        report["median_inference_seconds"] = statistics.median(
            run["inference_seconds"] for run in report["runs"])
        report["status"] = "ok"
    finally:
        backend.close()
        finished.set()
        sampler.join(2)
        report["peak_rss_bytes"] = max(rss, default=0)
        report["baseline_device_vram_bytes"] = baseline_vram
        report["peak_device_vram_bytes"] = max(vram, default=None)
        close_vram()
        report["total_seconds"] = time.perf_counter() - total_started
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--model", choices=("tiny", "base", "small", "medium", "large"), default="small")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--cpu-precision", choices=("float32", "int8"), default="float32")
    parser.add_argument("--engine", choices=("faster-whisper", "openai-whisper"), default="faster-whisper")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--condition", required=True, help="Machine/power/thermal/test-audio conditions")
    parser.add_argument("--compare", help="Previous JSON report to create a transcript diff")
    args = parser.parse_args()
    if args.repeats < 2:
        parser.error("--repeats must be >=2 after warmup")
    os.environ["TRANSCRIBE_OFFLINE"] = "1"
    os.environ["HF_HUB_OFFLINE"] = "1"
    report = measure(args.audio, args.model, args.device, args.cpu_precision,
                     args.repeats, args.condition, args.engine)
    if args.compare:
        previous = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        before = previous["runs"][0]["transcript"]
        after = report["runs"][0]["transcript"]
        report["transcript_diff"] = "\n".join(difflib.unified_diff(
            before.splitlines(), after.splitlines(), fromfile="reference", tofile="current"))
        report["quality_passed"] = None
    Path(args.report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Median inference: {report['median_inference_seconds']:.3f}s; peak RSS: {report['peak_rss_bytes']}")


if __name__ == "__main__":
    main()

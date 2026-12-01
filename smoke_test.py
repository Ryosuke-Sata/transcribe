"""Run real inference and collect reproducible smoke/benchmark evidence."""
import json
import os
import multiprocessing
import queue
import time
from pathlib import Path


def run_smoke(report_path, audio_path, model="tiny", device="cpu", precision="float32", engine="faster-whisper"):
    import tkinter as tk
    from app import TranscribeApp
    from worker import transcribe_worker

    root = tk.Tk()
    root.withdraw()
    app = TranscribeApp(root)
    root.update_idletasks()
    started = time.perf_counter()
    context = multiprocessing.get_context("spawn")
    events = context.Queue()
    process = context.Process(target=transcribe_worker, args=(
        events, [str(Path(audio_path).resolve())], model, None, device, precision, engine,
    ))
    report = {"network_connections_blocked": os.environ.get("TRANSCRIBE_TEST_BLOCK_NETWORK") == "1",
              "status": "error", "events": [], "model": model, "engine": engine,
              "requested_device": device, "requested_precision": precision}
    memory_peak = 0
    try:
        import psutil
    except ImportError:
        psutil = None
    terminal = False
    try:
        process.start()
        deadline = time.monotonic() + 600
        exited_at = None
        while time.monotonic() < deadline:
            root.update_idletasks()
            if psutil:
                try:
                    memory_peak = max(memory_peak, psutil.Process(process.pid).memory_info().rss)
                except psutil.Error:
                    pass
            try:
                event = events.get(timeout=0.1)
            except queue.Empty:
                if not process.is_alive():
                    exited_at = exited_at or time.monotonic()
                    if time.monotonic() - exited_at > 1:
                        break
                continue
            report["events"].append(event)
            if event[0] == "device_ready":
                report["backend"] = event[1]
            elif event[0] == "file_started":
                report["audio_seconds"] = event[5]
                report["output_path"] = event[4]
            elif event[0] == "fatal_error":
                raise RuntimeError(event[1])
            elif event[0] == "all_finished":
                terminal = True
                if event[1]:
                    raise RuntimeError("File transcription failed; see events")
                break
        if not terminal:
            raise RuntimeError("Worker exited or timed out without successful completion")
        process.join(timeout=10)
        if process.is_alive() or process.exitcode != 0:
            raise RuntimeError(f"Worker cleanup failed: {process.exitcode}")
        output = Path(report["output_path"])
        if not output.is_file() or not output.read_text(encoding="utf-8").strip():
            raise RuntimeError("No speech was saved; use a speech fixture, not silence")
        report["status"] = "ok"
    except Exception as exc:
        report["error"] = str(exc)
        raise
    finally:
        if process.is_alive():
            process.terminate()
            process.join(timeout=10)
        report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
        report["peak_worker_rss_bytes"] = memory_peak if psutil else None
        duration = report.get("audio_seconds", 0)
        report["rtf"] = round(report["elapsed_seconds"] / duration, 4) if duration else None
        report["worker_exitcode"] = process.exitcode
        report["worker_alive"] = process.is_alive()
        events.close()
        root.destroy()
        Path(report_path).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

"""Exercise real spawn/termination and saved-output preservation on local audio."""
import argparse
import json
import multiprocessing
from pathlib import Path
import queue
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from worker import transcribe_worker


def check(audio, model, device, phase, report, engine="faster-whisper"):
    context = multiprocessing.get_context("spawn")
    events = context.Queue()
    process = context.Process(target=transcribe_worker,
        args=(events, [str(Path(audio).resolve())], model, None, device, "float32", engine))
    result = {"phase": phase, "device": device, "engine": engine, "status": "error"}
    output = None
    stopped = False
    try:
        process.start()
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            try:
                event = events.get(timeout=0.1)
            except queue.Empty:
                if not process.is_alive():
                    raise RuntimeError("Worker exited before the stop point")
                continue
            if event[0] in {"fatal_error", "file_error"}:
                raise RuntimeError(str(event))
            if event[0] == "file_started":
                output = Path(event[4])
            ready = ((phase == "initialization" and event[0] == "backend_status"
                      and event[1].startswith(("モデル初期化:", "OpenAI Whisperモデル初期化:")))
                     or (phase == "inference" and event[0] == "text_saved"))
            if ready:
                if not process.is_alive():
                    raise RuntimeError("Input completed too quickly; use a longer speech file")
                before = output.read_bytes() if output else None
                process.terminate()
                process.join(timeout=10)
                if process.is_alive():
                    raise RuntimeError("Worker survived termination")
                if before is not None and (not before or not output.read_bytes().startswith(before)):
                    raise RuntimeError("Flushed output was lost or changed")
                stopped = True
                break
        if not stopped:
            raise RuntimeError("Timed out waiting for stop point")
        result.update(status="ok", worker_alive=process.is_alive(),
                      worker_exitcode=process.exitcode, saved_bytes=len(before or b""))
    finally:
        if process.is_alive():
            process.terminate()
            process.join(timeout=10)
        events.close()
        Path(report).write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--model", default="small")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--engine", choices=("faster-whisper", "openai-whisper"), default="faster-whisper")
    parser.add_argument("--phase", choices=("initialization", "inference"), required=True)
    args = parser.parse_args()
    check(args.audio, args.model, args.device, args.phase, args.report, args.engine)

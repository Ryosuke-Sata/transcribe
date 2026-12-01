"""Transcribe entry point, including an actual-inference smoke command."""
import multiprocessing
import os


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Local audio/video transcription")
    parser.add_argument("--smoke-test", metavar="REPORT_JSON")
    parser.add_argument("--audio")
    parser.add_argument("--model", default="tiny")
    parser.add_argument("--device", choices=("auto", "cpu", "cuda"), default="cpu")
    parser.add_argument("--cpu-precision", choices=("float32", "int8"), default="float32")
    parser.add_argument("--engine", choices=("faster-whisper", "openai-whisper"), default="faster-whisper")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    if args.smoke_test:
        if not args.audio:
            parser.error("--smoke-test requires --audio with real speech")
        if args.offline:
            os.environ["TRANSCRIBE_OFFLINE"] = "1"
            os.environ["HF_HUB_OFFLINE"] = "1"
        from smoke_test import run_smoke
        run_smoke(args.smoke_test, args.audio, args.model, args.device, args.cpu_precision, args.engine)
        return
    import tkinter as tk
    from app import TranscribeApp
    root = tk.Tk()
    TranscribeApp(root)
    root.mainloop()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()

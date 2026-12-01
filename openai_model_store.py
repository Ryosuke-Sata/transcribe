"""Cache original .pt weights separately and verify the upstream SHA-256."""
import hashlib
import os
import time
import urllib.request
import uuid
from pathlib import Path

from runtime_config import data_directory


def prepare_openai_model(name, notify=None):
    import whisper
    notify = notify or (lambda text: None)
    if name not in {"tiny", "base", "small", "medium", "large"}:
        raise ValueError("Unknown model: " + name)
    # Resolve large explicitly so a future alias change cannot select another model.
    upstream = "large-v3" if name == "large" else name
    url = whisper._MODELS[upstream]
    expected = url.split("/")[-2]
    filename = url.rsplit("/", 1)[-1]
    directory = data_directory() / "models" / "openai-whisper"
    destination = directory / filename
    legacy = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "whisper" / filename
    for cached in (destination, legacy):
        if cached.is_file():
            notify("OpenAI WhisperモデルのSHA-256を確認しています。")
            with cached.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                    return cached
    if any(os.environ.get(key, "").lower() in {"1", "true", "yes"}
           for key in ("TRANSCRIBE_OFFLINE", "HF_HUB_OFFLINE")):
        raise RuntimeError("OpenAI Whisperのモデルが未取得または破損しています。オンラインで一度取得してください。")
    directory.mkdir(parents=True, exist_ok=True)
    partial = directory / (filename + "." + uuid.uuid4().hex + ".part")
    digest = hashlib.sha256()
    try:
        notify("OpenAI Whisperモデルをダウンロードしています（faster-whisperとは別のモデルです）。")
        with urllib.request.urlopen(url, timeout=30) as response, partial.open("xb") as stream:
            total = int(response.headers.get("Content-Length", 0))
            received, last = 0, 0.0
            while chunk := response.read(1024 * 1024):
                stream.write(chunk)
                digest.update(chunk)
                received += len(chunk)
                if time.monotonic() - last >= 0.5:
                    progress = f"{received / total:.0%}" if total else f"{received // 1048576} MiB"
                    notify("OpenAI Whisperモデル取得: " + progress)
                    last = time.monotonic()
        if digest.hexdigest() != expected:
            raise RuntimeError("OpenAI WhisperモデルのSHA-256が一致しません。再取得してください。")
        partial.replace(destination)
        return destination
    finally:
        partial.unlink(missing_ok=True)

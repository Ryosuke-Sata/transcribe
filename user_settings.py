"""Small, atomic user preference file; never store model or GPU binaries here."""
import json
import os
from pathlib import Path
import tempfile

from runtime_config import data_directory

MODELS = ("tiny", "base", "small", "medium", "large-v3")


def load_settings():
    try:
        settings = json.loads((data_directory() / "settings.json").read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            raise ValueError("Invalid settings")
    except (OSError, ValueError):
        settings = {}
    return {"model": settings.get("model") if settings.get("model") in MODELS else "small",
            "gpu_enabled": settings.get("gpu_enabled") is True}


def save_settings(**changes):
    settings = load_settings()
    settings.update(changes)
    if settings["model"] not in MODELS or type(settings["gpu_enabled"]) is not bool:
        raise ValueError("Invalid settings")
    directory = data_directory()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "settings.json"
    temporary = None
    try:
        with tempfile.NamedTemporaryFile("w", dir=directory, prefix="settings-", suffix=".json",
                                         encoding="utf-8", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(settings, stream, ensure_ascii=False)
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)

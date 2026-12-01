"""Build identity and process-local DLL lookup; safe to import without CUDA."""
import json
import os
from pathlib import Path
import sys

DEFAULT_CPU_PRECISION = "float32"  # Japanese INT8 quality comparison is pending.
_DLL_HANDLES = []


def resource_root():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def build_variant():
    config = resource_root() / "build_variant.json"
    if config.is_file():
        variant = json.loads(config.read_text(encoding="utf-8"))["variant"]
        if variant not in {"cpu", "cuda"}:
            raise RuntimeError("Invalid build variant")
        return variant
    # A source checkout supports CUDA if the optional runtime has been installed.
    return "cuda"


def data_directory():
    base = os.environ.get("TRANSCRIBE_DATA_DIR")
    if base:
        return Path(base)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "Transcribe"


def configure_cuda_libraries():
    """Never change machine-wide PATH or load NVIDIA DLLs in a CPU build."""
    if build_variant() != "cuda" or os.name != "nt" or _DLL_HANDLES:
        return
    roots = [
        resource_root() / "nvidia",
        Path(sys.prefix) / "Lib" / "site-packages" / "nvidia",
    ]
    for root in roots:
        if not root.is_dir():
            continue
        for directory in sorted(root.glob("*/bin")):
            if directory.is_dir():
                _DLL_HANDLES.append(os.add_dll_directory(str(directory.resolve())))
                os.environ["PATH"] = str(directory.resolve()) + os.pathsep + os.environ.get("PATH", "")


def block_network_for_validation():
    """Smoke-test guard; does not alter normal GUI execution or OS settings."""
    if os.environ.get("TRANSCRIBE_TEST_BLOCK_NETWORK") != "1":
        return
    import socket
    def denied(*args, **kwargs):
        raise RuntimeError("Network connection attempted during offline validation")
    socket.socket.connect = denied
    socket.socket.connect_ex = denied

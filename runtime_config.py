"""User data and process-local NVIDIA DLL lookup."""
import os
from pathlib import Path
import sys

DEFAULT_CPU_PRECISION = "float32"
_DLL_HANDLES = []


def resource_root():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def data_directory():
    base = os.environ.get("TRANSCRIBE_DATA_DIR")
    if base:
        return Path(base)
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "Transcribe"


def configure_cuda_libraries():
    """Only the worker calls this after verified optional runtime installation."""
    if os.name != "nt" or _DLL_HANDLES:
        return
    from gpu_runtime import installed_bin_directories
    for directory in installed_bin_directories():
        _DLL_HANDLES.append(os.add_dll_directory(str(directory.resolve())))
        # CTranslate2 also loads DLLs by name. This changes only the worker.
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

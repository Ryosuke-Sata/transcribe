"""Build-only lazy import patch for the unused PyAV decoder.

Transcribe passes NumPy PCM to faster-whisper, using its existing external
FFmpeg loader. Moving av imports into decoder functions permits excluding
the unused PyAV/FFmpeg binaries from the frozen application.
The installed package is never changed.
"""
import ast
import hashlib
import importlib.metadata as metadata
from pathlib import Path
import shutil

VERSION = "1.2.1"
AUDIO_SHA256 = "60a1d8638f718cbf6d245aed3e5a5aa61c1f822a0b0fe9b48a7c928d47c23909"


def lazy_decoder_source(source):
    tree = ast.parse(source)
    imports = [node for node in tree.body if isinstance(node, ast.Import)
               and any(alias.name == "av" for alias in node.names)]
    if len(imports) != 1 or len(imports[0].names) != 1:
        raise RuntimeError("Unexpected faster-whisper audio imports; review the build patch")
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    targets = ("decode_audio", "_ignore_invalid_frames", "_group_frames")
    if any(name not in functions for name in targets):
        raise RuntimeError("Unexpected faster-whisper decoder API")
    lines = source.splitlines(keepends=True)
    edits = [(imports[0].lineno - 1, imports[0].end_lineno, "# PyAV is loaded only by its unused decoder.\n")]
    for name in targets:
        node = functions[name]
        first = node.body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            line = first.end_lineno
        else:
            line = first.lineno - 1
        edits.append((line, line, "    import av\n"))
    for start, end, replacement in sorted(edits, reverse=True):
        lines[start:end] = [replacement]
    result = "".join(lines)
    compile(result, "<bundled faster_whisper.audio>", "exec")
    return result


def prepare_backend(directory):
    distribution = metadata.distribution("faster-whisper")
    if distribution.version != VERSION:
        raise RuntimeError(f"Build patch requires faster-whisper {VERSION}")
    source = Path(distribution.locate_file("faster_whisper"))
    original = (source / "audio.py").read_text(encoding="utf-8")
    if hashlib.sha256(original.encode()).hexdigest() != AUDIO_SHA256:
        raise RuntimeError("Unexpected decoder source; review the av lazy-import patch")
    patched = lazy_decoder_source(original)
    directory = Path(directory)
    destination = directory / "faster_whisper"
    directory.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    (destination / "audio.py").write_text(patched, encoding="utf-8")
    notice = directory / "BUNDLED_BACKEND_PATCH.txt"
    notice.write_text(
        f"faster-whisper {VERSION}: build-only av lazy imports in audio.py.\n"
        "Source package and inference/feature extraction/decoder settings are unchanged.\n"
        "Transcribe uses external FFmpeg and NumPy input; the optional PyAV decoder is excluded.\n"
        "Calling the optional decoder directly in this frozen build is unsupported.\n"
        f"Original audio.py SHA-256: {hashlib.sha256(original.encode()).hexdigest()}\n"
        f"Patched audio.py SHA-256: {hashlib.sha256(patched.encode()).hexdigest()}\n"
        "Patch source: scripts/prepare_backend.py. Original MIT license is bundled.\n",
        encoding="utf-8")
    return directory, notice

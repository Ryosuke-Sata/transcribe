"""Create separate CPU/CUDA archives and verify their runtime contents."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

VERSION_PATTERN = re.compile(
    r"(?:v(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-(?:alpha|beta|rc)\.[1-9][0-9]*)?|dev-[0-9a-f]{7,40})"
)
CUDA_DLL_PATTERN = re.compile(r"^(?:cublas|cudnn|cudart|nvrtc|nvjitlink|cupti).*\.dll$", re.I)
MAX_ASSET_BYTES = 2 * 1024 ** 3


def verify_runtime(app, variant):
    marker = app / "_internal" / "build_variant.json"
    if not marker.is_file() or json.loads(marker.read_text(encoding="utf-8")).get("variant") != variant:
        raise ValueError("Build variant marker is missing or mismatched")
    names = {p.name.lower() for p in app.rglob("*") if p.is_file()}
    cuda = {name for name in names if CUDA_DLL_PATTERN.match(name)}
    if variant == "cpu" and cuda:
        raise ValueError(f"CPU archive contains CUDA DLLs: {sorted(cuda)}")
    if variant == "cuda":
        for required in ("cublas64_12.dll", "cublaslt64_12.dll", "cudnn64_9.dll"):
            if required not in names:
                raise ValueError(f"Missing CUDA runtime: {required}")
    if names & {"ffmpeg.exe", "ffprobe.exe"}:
        raise ValueError("External FFmpeg executable must not be bundled")
    # The optional PyAV decoder is excluded; external FFmpeg remains separate.
    if any(name.startswith(("avcodec", "avformat", "avutil", "avdevice", "avfilter", "swresample", "swscale")) and name.endswith(".dll") for name in names):
        raise ValueError("Unexpected PyAV/FFmpeg DLL; review its redistribution licenses")
    for old in ("torch", "whisper", "tiktoken"):
        if (app / "_internal" / old).exists():
            raise ValueError(f"Obsolete runtime bundled: {old}")


def package_release(version, root=Path("."), variant="cpu", app_directory=None):
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError("Invalid archive version")
    if variant not in {"cpu", "cuda"}:
        raise ValueError("Invalid build variant")
    root = Path(root)
    app = Path(app_directory) if app_directory else root / "dist" / "Transcribe"
    required = [app / "Transcribe.exe"] + [
        root / name for name in ("LICENSE", "README.md", "THIRD_PARTY_NOTICES.txt")
    ]
    for source in required:
        if not source.is_file() or source.stat().st_size == 0:
            raise FileNotFoundError(f"Missing or empty distribution file: {source}")
    verify_runtime(app, variant)
    licenses = root / "third_party_licenses"
    if not licenses.is_dir() or not any(p.is_file() for p in licenses.rglob("*")):
        raise FileNotFoundError("Third-party license files were not collected")
    for name in ("LICENSE", "README.md", "THIRD_PARTY_NOTICES.txt"):
        shutil.copy2(root / name, app / name)
    shutil.copytree(licenses, app / "third_party_licenses", dirs_exist_ok=True)
    freeze = subprocess.run([sys.executable, "-m", "pip", "freeze"],
                            check=True, capture_output=True, text=True)
    (app / "BUILD_DEPENDENCIES.txt").write_text(freeze.stdout, encoding="utf-8")
    output = root / "release"
    output.mkdir(exist_ok=True)
    archive = output / f"Transcribe-{version}-win-x64-{variant}.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        for source in sorted(app.rglob("*")):
            if source.is_file():
                bundle.write(source, source.relative_to(app).as_posix())
    if archive.stat().st_size >= MAX_ASSET_BYTES:
        archive.unlink()
        raise ValueError("Archive exceeds the 2 GiB release asset limit")
    with zipfile.ZipFile(archive) as bundle:
        bad_file = bundle.testzip()
        if bad_file is not None:
            raise ValueError(f"Corrupt archive member: {bad_file}")
        for source in required:
            if source.name not in bundle.namelist():
                raise ValueError(f"Missing archive member: {source.name}")
    with archive.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="ascii")
    print(f"Created {archive}\nSHA-256 {digest}")
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--variant", choices=("cpu", "cuda"), required=True)
    parser.add_argument("--app-directory", help="Override dist/Transcribe for local variant builds")
    args = parser.parse_args()
    package_release(args.version, variant=args.variant, app_directory=args.app_directory)

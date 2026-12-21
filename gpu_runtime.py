"""Install verified optional NVIDIA Windows wheels outside the application ZIP."""
import ctypes
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import tempfile
import urllib.request
import zipfile

from runtime_config import data_directory

# SHA-256 of NVIDIA's Windows x64 wheels published on PyPI. Do not resolve
# 'latest': changing these versions requires a reviewed compatibility test.
WHEELS = {
    "cublas": ("nvidia-cublas-cu12", "12.8.4.1",
               "47e9b82132fa8d2b4944e708049229601448aaad7e6f296f630f2d1a32de35af"),
    "cudnn": ("nvidia-cudnn-cu12", "9.10.2.21",
              "c6288de7d63e6cf62988f0923f96dc339cea362decb1bf5b3141883392a7d65e"),
}
REQUIRED = {"cublas": {"cublas64_12.dll", "cublaslt64_12.dll"},
            "cudnn": {"cudnn64_9.dll"}}


def gpu_available():
    """Ask the driver, without requiring any CUDA toolkit installation."""
    if os.name != "nt":
        return False
    try:
        driver = ctypes.WinDLL("nvcuda.dll")
        count = ctypes.c_int()
        return driver.cuInit(0) == 0 and driver.cuDeviceGetCount(ctypes.byref(count)) == 0 and count.value > 0
    except (AttributeError, OSError):
        return False


def _directory(package):
    return data_directory() / "gpu" / package


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _verified_directory(package):
    root = _directory(package)
    try:
        manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        if manifest["wheel_sha256"] != WHEELS[package][2]:
            return None
        hashes = manifest["files"]
        if not isinstance(hashes, dict) or not REQUIRED[package] <= {name.lower() for name in hashes}:
            return None
        if any(not name.lower().endswith(".dll") or name != Path(name).name or
               not (root / "bin" / name).is_file() or
               _hash(root / "bin" / name) != digest for name, digest in hashes.items()):
            return None
        # Files not in the verified manifest must never enter the DLL search path.
        if {p.name for p in (root / "bin").iterdir()} != set(hashes):
            return None
        return root / "bin"
    except (OSError, ValueError, KeyError, TypeError):
        return None


def installed_bin_directories():
    return [directory for package in WHEELS if (directory := _verified_directory(package))]


def runtime_ready():
    return len(installed_bin_directories()) == len(WHEELS)


def _wheel_url(package):
    name, version, expected = WHEELS[package]
    filename = f"{name.replace('-', '_')}-{version}-py3-none-win_amd64.whl"
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as response:
        metadata = json.load(response)
    matches = [item for item in metadata["urls"] if item["filename"] == filename]
    if len(matches) != 1 or matches[0]["digests"]["sha256"] != expected:
        raise RuntimeError(f"{name} の配布ファイルを確認できません。")
    url = matches[0]["url"]
    if not url.startswith("https://files.pythonhosted.org/"):
        raise RuntimeError("GPUライブラリの取得先が正しくありません。")
    return url


def _download_and_install(package, notify):
    url = _wheel_url(package)
    root = _directory(package)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent, prefix="gpu-download-") as temporary:
        stage = Path(temporary)
        wheel = stage / "runtime.whl"
        digest = hashlib.sha256()
        downloaded = 0
        with urllib.request.urlopen(url, timeout=120) as response, wheel.open("wb") as target:
            if response.url != url:
                raise RuntimeError("GPUライブラリの取得先が変更されました。")
            while chunk := response.read(1024 * 1024):
                downloaded += len(chunk)
                if downloaded > 800_000_000:
                    raise RuntimeError("GPUライブラリの容量が想定を超えました。")
                target.write(chunk)
                digest.update(chunk)
                if downloaded % (32 * 1024 * 1024) < len(chunk):
                    notify(f"GPUライブラリを取得中: {package} ({downloaded // 1_000_000} MB)")
        if digest.hexdigest() != WHEELS[package][2]:
            raise RuntimeError(f"{package} のSHA-256照合に失敗しました。")

        prefix = f"nvidia/{package}/bin/"
        hashes = {}
        with zipfile.ZipFile(wheel) as archive:
            members = [m for m in archive.infolist() if m.filename.startswith(prefix) and m.filename.lower().endswith(".dll")]
            if sum(m.file_size for m in members) > 2_000_000_000:
                raise RuntimeError("GPUライブラリの展開サイズが想定を超えました。")
            for member in members:
                name = member.filename[len(prefix):]
                if (not name or PurePosixPath(name).name != name or
                    not name.lower().endswith(".dll") or name in hashes or
                    member.file_size > 800_000_000):
                    raise RuntimeError("GPUライブラリに不正なファイル名があります。")
                target = stage / "bin" / name
                target.parent.mkdir(exist_ok=True)
                with archive.open(member) as source, target.open("wb") as output:
                    file_hash = hashlib.sha256()
                    while block := source.read(1024 * 1024):
                        output.write(block)
                        file_hash.update(block)
                hashes[name] = file_hash.hexdigest()
        if not REQUIRED[package] <= {name.lower() for name in hashes}:
            raise RuntimeError(f"{package} に必要なDLLがありません。")
        (stage / "manifest.json").write_text(json.dumps({
            "wheel_sha256": WHEELS[package][2], "files": hashes,
        }, indent=2), encoding="utf-8")
        wheel.unlink()
        # Never replace a verified installation until the new one is complete.
        if root.exists():
            import shutil
            shutil.rmtree(root)
        stage.rename(root)
    if not _verified_directory(package):
        raise RuntimeError(f"{package} を保存できませんでした。")
    return downloaded


def enable_gpu(notify=lambda message: None):
    if not gpu_available():
        raise RuntimeError("利用可能なNVIDIA GPUまたはドライバーが見つかりません。")
    total = 0
    for package in WHEELS:
        if _verified_directory(package):
            continue
        notify(f"GPUライブラリを準備しています: {package}")
        total += _download_and_install(package, notify)
    if not runtime_ready():
        raise RuntimeError("GPUライブラリの確認に失敗しました。")
    return total

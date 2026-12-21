# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata

from scripts.prepare_backend import prepare_backend
vendor, patch_notice = prepare_backend(Path("build") / "backend")
sys.path.insert(0, str(vendor.resolve()))
datas = [(str(patch_notice), "."),
         ("scripts/prepare_backend.py", "build_sources")]
binaries = []
hiddenimports = []
for package in ("faster_whisper", "ctranslate2", "tokenizers"):
    package_data, package_bins, package_imports = collect_all(package)
    datas += package_data
    # The common CTranslate2 wheel itself includes cuDNN; use only the pinned
    # NVIDIA package in CUDA builds and no CUDA runtime in CPU builds.
    package_bins = [entry for entry in package_bins
                    if not Path(entry[0]).name.lower().startswith(("cudnn", "cublas", "cudart", "nvrtc"))]
    binaries += package_bins
    hiddenimports += package_imports
for package in ("faster-whisper", "ctranslate2"):
    datas += copy_metadata(package)

a = Analysis(
    ["transcribe.py"], pathex=[str(vendor.resolve())], binaries=binaries, datas=datas,
    hiddenimports=hiddenimports, hookspath=[], hooksconfig={},
    runtime_hooks=[], excludes=["av", "torch", "whisper", "torchvision", "torchaudio", "tensorboard", "nvidia", "onnxruntime", "hf_xet"],
    noarchive=False, optimize=0,
)
# Binary dependency scanning can discover the wheel's optional cuDNN again.
# Apply the variant rule to the final collection, including scanned dependencies.
def keep_runtime(entry):
    destination = entry[0].replace("\\", "/").lower()
    filename = destination.rsplit("/", 1)[-1]
    cuda_dll = filename.startswith(("cublas", "cudnn", "cudart", "nvrtc", "nvjitlink", "cupti")) and filename.endswith(".dll")
    if cuda_dll:
        return False
    if destination.startswith("ctranslate2/") and cuda_dll:
        return False
    return True

a.binaries = [entry for entry in a.binaries if keep_runtime(entry)]
a.datas = [entry for entry in a.datas if keep_runtime(entry)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="Transcribe",
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False, argv_emulation=False,
    target_arch=None, codesign_identity=None, entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="Transcribe")

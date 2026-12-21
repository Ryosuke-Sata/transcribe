"""Create one Windows ZIP, checksum it, and reject bundled optional runtimes."""
import argparse
import hashlib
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
MAX_ASSET_BYTES = 2 * 1024 ** 3


def verify_runtime(app):
    names = {p.name.lower() for p in app.rglob('*') if p.is_file()}
    if 'transcribe.exe' not in names:
        raise ValueError('Transcribe.exe is missing')
    if 'model.bin' in names:
        raise ValueError('Whisper model must not be bundled')
    if names & {'ffmpeg.exe', 'ffprobe.exe'}:
        raise ValueError('FFmpeg must not be bundled')
    if any(name.startswith(('cublas', 'cudnn', 'cudart', 'nvrtc', 'nvjitlink', 'cupti',
                            'cusparse', 'cusolver', 'cufft', 'curand'))
           and name.endswith('.dll') for name in names):
        raise ValueError('NVIDIA CUDA DLLs must not be bundled')
    if any(name.startswith(('avcodec', 'avformat', 'avutil', 'avdevice', 'avfilter', 'swresample', 'swscale'))
           and name.endswith('.dll') for name in names):
        raise ValueError('Unexpected PyAV/FFmpeg DLL; review its redistribution licenses')
    if any(p.name.lower() in {'torch', 'whisper', 'nvidia'} for p in app.rglob('*') if p.is_dir()):
        raise ValueError('PyTorch, OpenAI Whisper and NVIDIA packages must not be bundled')


def package_release(version, root=Path('.'), app_directory=None):
    if not VERSION_PATTERN.fullmatch(version):
        raise ValueError('Invalid archive version')
    root = Path(root)
    app = Path(app_directory) if app_directory else root / 'dist' / 'Transcribe'
    required = [app / 'Transcribe.exe'] + [root / name for name in
               ('LICENSE', 'README.md', 'THIRD_PARTY_NOTICES.txt')]
    for source in required:
        if not source.is_file() or not source.stat().st_size:
            raise FileNotFoundError(f'Missing or empty distribution file: {source}')
    verify_runtime(app)
    licenses = root / 'third_party_licenses'
    if not licenses.is_dir() or not any(p.is_file() for p in licenses.rglob('*')):
        raise FileNotFoundError('Third-party license files were not collected')
    for name in ('LICENSE', 'README.md', 'THIRD_PARTY_NOTICES.txt'):
        shutil.copy2(root / name, app / name)
    shutil.copytree(licenses, app / 'third_party_licenses', dirs_exist_ok=True)
    freeze = subprocess.run([sys.executable, '-m', 'pip', 'freeze'],
                            check=True, capture_output=True, text=True)
    (app / 'BUILD_DEPENDENCIES.txt').write_text(freeze.stdout, encoding='utf-8')
    output = root / 'release'
    output.mkdir(exist_ok=True)
    archive = output / f'Transcribe-{version}-win-x64.zip'
    try:
        with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
            for source in sorted(p for p in app.rglob('*') if p.is_file()):
                bundle.write(source, source.relative_to(app).as_posix())
        if archive.stat().st_size >= MAX_ASSET_BYTES:
            raise ValueError('Archive exceeds the 2 GiB release asset limit')
        with zipfile.ZipFile(archive) as bundle:
            if bundle.testzip() is not None or not {p.name for p in required} <= set(bundle.namelist()):
                raise ValueError('Incomplete or corrupt archive')
        with archive.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='ascii')
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    print(f'{archive}: {archive.stat().st_size} bytes (GPU download is separate)')
    return archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', required=True)
    parser.add_argument('--app-directory')
    args = parser.parse_args()
    package_release(args.version, app_directory=args.app_directory)

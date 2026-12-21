"""One-ZIP distribution and dependency exclusion contract."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('package_release', ROOT / 'scripts/package_release.py')
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class PackageReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        app = self.root / 'dist/Transcribe'
        (app / '_internal').mkdir(parents=True)
        (app / 'Transcribe.exe').write_bytes(b'test executable')
        (app / '_internal/runtime.dll').write_bytes(b'test runtime')
        for name in ('LICENSE', 'README.md', 'THIRD_PARTY_NOTICES.txt'):
            (self.root / name).write_text(name, encoding='utf-8')
        licenses = self.root / 'third_party_licenses/test-package'
        licenses.mkdir(parents=True)
        (licenses / 'LICENSE').write_text('license', encoding='utf-8')

    def test_one_archive_contains_runtime_licenses_and_checksum(self):
        with patch.object(package.subprocess, 'run', return_value=types.SimpleNamespace(stdout='test==1.0\n')):
            archive = package.package_release('v1.2.0', self.root)
        self.assertEqual(list((self.root / 'release').glob('*.zip')), [archive])
        with zipfile.ZipFile(archive) as bundle:
            self.assertTrue({'Transcribe.exe', '_internal/runtime.dll', 'LICENSE', 'README.md',
                             'THIRD_PARTY_NOTICES.txt', 'third_party_licenses/test-package/LICENSE',
                             'BUILD_DEPENDENCIES.txt'} <= set(bundle.namelist()))
        self.assertEqual(archive.with_suffix('.zip.sha256').read_text().strip(),
                         f'{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}')

    def test_rejects_missing_license(self):
        (self.root / 'LICENSE').unlink()
        with self.assertRaises(FileNotFoundError):
            package.package_release('v1.2.0', self.root)

    def test_rejects_bundled_gpu_ffmpeg_and_torch(self):
        app = self.root / 'dist/Transcribe'
        for relative in ('_internal/cublas64_12.dll', 'ffmpeg.exe', '_internal/torch/lib/x.dll'):
            path = app / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'x')
            with self.assertRaises(ValueError):
                package.verify_runtime(app)
            path.unlink()

    def test_asset_limit_removes_oversized_zip(self):
        with patch.object(package.subprocess, 'run', return_value=types.SimpleNamespace(stdout='test==1.0\n')), \
             patch.object(package, 'MAX_ASSET_BYTES', 1):
            with self.assertRaisesRegex(ValueError, '2 GiB'):
                package.package_release('v1.2.0', self.root)
        self.assertFalse(list((self.root / 'release').glob('*.zip')))

    def test_version_validation(self):
        for version in ('v1.2.3', 'v1.2.3-rc.1', 'dev-abcdef0'):
            self.assertIsNotNone(package.VERSION_PATTERN.fullmatch(version))
        for version in ('../bad', 'v1.2', 'v01.2.3', 'v1.2.3;cmd'):
            with self.assertRaises(ValueError):
                package.package_release(version, self.root)

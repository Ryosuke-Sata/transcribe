"""Release packaging regression tests; no build dependencies required."""
import hashlib
import os
import importlib.util
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "package_release", ROOT / "scripts" / "package_release.py"
)
package = importlib.util.module_from_spec(spec)
spec.loader.exec_module(package)


class PackageReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        app = self.root / "dist" / "Transcribe"
        (app / "_internal").mkdir(parents=True)
        (app / "_internal" / "build_variant.json").write_text('{"variant":"cpu"}', encoding="utf-8")
        (app / "Transcribe.exe").write_bytes(b"test executable")
        (app / "_internal" / "runtime.dll").write_bytes(b"test runtime")
        for name in ["LICENSE", "README.md", "THIRD_PARTY_NOTICES.txt"]:
            (self.root / name).write_text(name, encoding="utf-8")
        licenses = self.root / "third_party_licenses" / "test-package"
        licenses.mkdir(parents=True)
        (licenses / "LICENSE").write_text("third-party license", encoding="utf-8")

    def test_archive_contains_runtime_licenses_and_checksum(self):
        with patch.object(package.subprocess, "run",
                          return_value=types.SimpleNamespace(stdout="test==1.0\n")):
            archive = package.package_release("v1.1.0", self.root)
        with zipfile.ZipFile(archive) as bundle:
            names = set(bundle.namelist())
            self.assertTrue({
                "Transcribe.exe", "_internal/runtime.dll", "LICENSE", "README.md",
                "THIRD_PARTY_NOTICES.txt", "third_party_licenses/test-package/LICENSE",
                "BUILD_DEPENDENCIES.txt",
            }.issubset(names))
            self.assertIsNone(bundle.testzip())
        expected = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(archive.with_suffix(".zip.sha256").read_text().strip(),
                         f"{expected}  {archive.name}")

    def test_rejects_missing_license(self):
        (self.root / "LICENSE").unlink()
        with self.assertRaises(FileNotFoundError):
            package.package_release("v1.1.0", self.root)
        self.assertFalse((self.root / "release").exists())

    def test_rejects_empty_third_party_licenses(self):
        (self.root / "third_party_licenses" / "test-package" / "LICENSE").unlink()
        with self.assertRaises(FileNotFoundError):
            package.package_release("v1.1.0", self.root)

    def test_rejects_bundled_ffmpeg(self):
        (self.root / "dist" / "Transcribe" / "ffmpeg.exe").write_bytes(b"ffmpeg")
        with self.assertRaisesRegex(ValueError, "FFmpeg"):
            package.package_release("v1.1.0", self.root)

    def test_cpu_rejects_cuda_dll(self):
        (self.root / "dist/Transcribe/_internal/cublas64_12.dll").write_bytes(b"DLL")
        with self.assertRaisesRegex(ValueError, "CPU archive contains CUDA"):
            package.package_release("v1.2.0", self.root)

    def test_cuda_requires_matching_marker_and_dlls(self):
        with self.assertRaisesRegex(ValueError, "marker"):
            package.package_release("v1.2.0", self.root, "cuda")
        (self.root / "dist/Transcribe/_internal/build_variant.json").write_text(
            '{"variant":"cuda"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Missing CUDA"):
            package.package_release("v1.2.0", self.root, "cuda")

    def test_unreviewed_pyav_ffmpeg_libraries_are_rejected(self):
        (self.root / "dist/Transcribe/_internal/avcodec-62.dll").write_bytes(b"libavcodec")
        with self.assertRaisesRegex(ValueError, "redistribution licenses"):
            package.package_release("v1.2.0", self.root)

    def test_asset_size_limit_is_enforced(self):
        with patch.object(package.subprocess, "run", return_value=types.SimpleNamespace(stdout="test==1")), \
             patch.object(package, "MAX_ASSET_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "2 GiB"):
                package.package_release("v1.2.0", self.root)
        self.assertFalse(any((self.root / "release").glob("*.zip")))

    def test_large_runtime_archives_extract_together_without_missing_files(self):
        app = self.root / "dist/Transcribe"
        library = app / "_internal/torch/lib"
        library.mkdir(parents=True)
        for name in ("first.dll", "second.dll", "third.dll"):
            (library / name).write_bytes(os.urandom(15000))
        archive = self.root / "bundle.zip"
        with patch.object(package, "MAX_ASSET_BYTES", 22000):
            archives = package.write_archives(app, archive)
        self.assertGreater(len(archives), 1)
        output = self.root / "extracted"
        members = []
        for item in archives:
            self.assertLess(item.stat().st_size, 22000)
            self.assertTrue(item.with_suffix(".zip.sha256").is_file())
            with zipfile.ZipFile(item) as bundle:
                members.extend(bundle.namelist())
                bundle.extractall(output)
        self.assertEqual(len(members), len(set(members)))
        for source in app.rglob("*"):
            if source.is_file():
                self.assertEqual(source.read_bytes(), (output / source.relative_to(app)).read_bytes())
        self.assertIn("runtime-1.zip", archive.with_name("bundle-EXTRACT.txt").read_text())

    def test_version_validation(self):
        for version in ["v1.2.3", "v1.2.3-rc.1", "v1.2.3-beta.2", "dev-abcdef0"]:
            self.assertIsNotNone(package.VERSION_PATTERN.fullmatch(version))
        for version in ["../bad", "v1.2", "v01.2.3", "v1.2.3;cmd", "v1.2.3-rc.0"]:
            with self.subTest(version=version), self.assertRaises(ValueError):
                package.package_release(version, self.root)


if __name__ == "__main__":
    unittest.main()

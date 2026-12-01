"""FFmpeg download selection and integrity regression tests (no network required)."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ffmpeg_manager as manager


def asset(name):
    return {
        "name": name,
        "browser_download_url": "https://github.com/example/releases/download/latest/" + name,
    }


class FFmpegDownloadTests(unittest.TestCase):
    def setUp(self):
        self.archive_name = "ffmpeg-n9.1-latest-win64-lgpl-9.1.zip"
        self.archive = asset(self.archive_name)
        self.checksums = asset("checksums.sha256")
        self.release = {"assets": [self.archive, self.checksums]}

    def test_selects_latest_version_numerically(self):
        for versions, expected in [
            (["9.0", "9.1", "8.1"], "9.1"),
            (["9.9", "9.10"], "9.10"),
            (["9.1", "10.0"], "10.0"),
        ]:
            with self.subTest(versions=versions):
                release = {"assets": [
                    asset(f"ffmpeg-n{v}-latest-win64-lgpl-{v}.zip") for v in versions
                ] + [self.checksums]}
                archive, checksum = manager._select_ffmpeg_release_assets(release)
                self.assertEqual(archive["name"],
                                 f"ffmpeg-n{expected}-latest-win64-lgpl-{expected}.zip")
                self.assertEqual(checksum, self.checksums)

    def test_excludes_wrong_platform_license_variant_and_master(self):
        excluded = [
            "ffmpeg-n99.0-latest-win64-gpl-99.0.zip",
            "ffmpeg-n99.0-latest-win64-lgpl-shared-99.0.zip",
            "ffmpeg-n99.0-latest-winarm64-lgpl-99.0.zip",
            "ffmpeg-n99.0-latest-linux64-lgpl-99.0.tar.xz",
            "ffmpeg-master-latest-win64-lgpl.zip",
            "ffmpeg-n99.0-rc1-latest-win64-lgpl-99.0-rc1.zip",
            "ffmpeg-n99.0-latest-win64-lgpl-9.1.zip",
        ]
        release = {"assets": [asset(n) for n in excluded] + self.release["assets"]}
        archive, _ = manager._select_ffmpeg_release_assets(release)
        self.assertEqual(archive, self.archive)

    def test_missing_archive_and_checksums_are_distinct_errors(self):
        with self.assertRaisesRegex(RuntimeError, "LGPL static"):
            manager._select_ffmpeg_release_assets({"assets": [self.checksums]})
        with self.assertRaisesRegex(RuntimeError, "checksums.sha256"):
            manager._select_ffmpeg_release_assets({"assets": [self.archive]})

    def test_reads_release_metadata(self):
        with patch.object(manager.urllib.request, "urlopen",
                          return_value=io.BytesIO(json.dumps(self.release).encode())) as fetch:
            self.assertEqual(manager._get_ffmpeg_release_assets(),
                             (self.archive, self.checksums))
        self.assertEqual(fetch.call_args.args[0].full_url, manager.FFMPEG_RELEASE_URL)

    def test_release_network_and_json_errors_are_explained(self):
        with patch.object(manager.urllib.request, "urlopen", side_effect=OSError("offline")):
            with self.assertRaisesRegex(RuntimeError, "配布ファイル一覧"):
                manager._get_ffmpeg_release_assets()
        with patch.object(manager.urllib.request, "urlopen",
                          return_value=io.BytesIO(b"invalid JSON")):
            with self.assertRaisesRegex(RuntimeError, "配布ファイル一覧"):
                manager._get_ffmpeg_release_assets()

    def test_reads_checksum_for_selected_file(self):
        digest = "a" * 64
        for prefix in ["", "*", "./", "*./"]:
            with self.subTest(prefix=prefix):
                data = f"{'b' * 64}  other.zip\n{digest}  {prefix}{self.archive_name}\n"
                with patch.object(manager.urllib.request, "urlopen",
                                  return_value=io.BytesIO(data.encode())):
                    self.assertEqual(manager._get_expected_sha256(
                        self.archive_name, self.checksums["browser_download_url"]), digest)

    def test_missing_or_invalid_checksum_includes_filename(self):
        for data in [b"", b"not-a-hash  " + self.archive_name.encode()]:
            with self.subTest(data=data), patch.object(
                manager.urllib.request, "urlopen", return_value=io.BytesIO(data)
            ):
                with self.assertRaises(RuntimeError) as error:
                    manager._get_expected_sha256(
                        self.archive_name, self.checksums["browser_download_url"]
                    )
                self.assertIn(self.archive_name, str(error.exception))

    def test_checksum_network_error(self):
        with patch.object(manager.urllib.request, "urlopen", side_effect=OSError("offline")):
            with self.assertRaisesRegex(RuntimeError, "チェックサム情報"):
                manager._get_expected_sha256(
                    self.archive_name, self.checksums["browser_download_url"]
                )

    def install_fixture(self, directory, expected_digest=None, include_exe=True):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("ffmpeg/bin/" + ("ffmpeg.exe" if include_exe else "other.txt"),
                             b"test ffmpeg executable")
        data = buffer.getvalue()
        digest = expected_digest or hashlib.sha256(data).hexdigest()
        checksum_data = f"{digest}  {self.archive_name}\n".encode()
        responses = [
            io.BytesIO(json.dumps(self.release).encode()),
            io.BytesIO(checksum_data),
            io.BytesIO(data),
        ]
        target = Path(directory) / "ffmpeg.exe"
        with patch.object(manager.urllib.request, "urlopen", side_effect=responses) as fetch:
            manager._download_and_install_ffmpeg(target)
        self.assertEqual([c.args[0].full_url for c in fetch.call_args_list], [
            manager.FFMPEG_RELEASE_URL, self.checksums["browser_download_url"],
            self.archive["browser_download_url"],
        ])
        return target

    def test_download_checks_hash_and_extracts_only_ffmpeg(self):
        with tempfile.TemporaryDirectory() as directory:
            target = self.install_fixture(directory)
            self.assertEqual(target.read_bytes(), b"test ffmpeg executable")
            self.assertEqual(list(Path(directory).iterdir()), [target])

    def test_hash_mismatch_does_not_install_or_replace(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "ffmpeg.exe"
            target.write_bytes(b"existing")
            with self.assertRaisesRegex(RuntimeError, "SHA-256"):
                self.install_fixture(directory, expected_digest="0" * 64)
            self.assertEqual(target.read_bytes(), b"existing")
            self.assertFalse((Path(directory) / "ffmpeg.download.exe").exists())

    def test_archive_without_ffmpeg_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "ffmpeg.exe"):
                self.install_fixture(directory, include_exe=False)
            self.assertFalse((Path(directory) / "ffmpeg.exe").exists())

    def test_existing_usable_ffmpeg_skips_network(self):
        with patch.object(manager, "get_ffmpeg_path") as get_path, \
             patch.object(manager, "_is_ffmpeg_usable", return_value=True), \
             patch.object(manager, "_add_ffmpeg_to_process_path"), \
             patch.object(manager, "_get_ffmpeg_release_assets") as fetch:
            get_path.return_value.is_file.return_value = True
            self.assertEqual(manager.ensure_ffmpeg(), (get_path.return_value, False))
            fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()

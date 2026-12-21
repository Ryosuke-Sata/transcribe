"""Build contracts: locked patch input, excluded decoder, license provenance."""
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import collect_licenses
from scripts.prepare_backend import prepare_backend

ROOT = Path(__file__).resolve().parents[1]


class BuildContractTests(unittest.TestCase):
    def test_backend_can_import_with_pyav_blocked(self):
        with tempfile.TemporaryDirectory() as directory:
            vendor, notice = prepare_backend(directory)
            script = (
                "import sys;sys.path.insert(0,sys.argv[1]);sys.modules['av']=None;"
                "from faster_whisper import WhisperModel;"
                "from faster_whisper.audio import pad_or_trim;"
                "import numpy as np;"
                "assert pad_or_trim(np.ones(2),4).tolist()==[1,1,0,0]"
            )
            subprocess.run([sys.executable, "-c", script, str(vendor)], check=True,
                           capture_output=True, timeout=30)
            self.assertIn("Original audio.py SHA-256", notice.read_text(encoding="utf-8"))

    def test_patch_rejects_unreviewed_version(self):
        with patch("scripts.prepare_backend.metadata.distribution") as distribution:
            distribution.return_value.version = "999"
            with tempfile.TemporaryDirectory() as directory:
                with self.assertRaisesRegex(RuntimeError, "requires"):
                    prepare_backend(directory)

    def test_upstream_license_hashes_are_verified(self):
        manifest = json.loads((ROOT / "license_sources/manifest.json").read_text(encoding="utf-8"))
        for name, entry in manifest.items():
            self.assertIn(metadata.version(name), entry.get("versions", [entry["version"]]))
            self.assertTrue(entry["files"])
            for item in entry["files"]:
                with self.subTest(package=name, file=item["path"]):
                    self.assertTrue(item["url"].startswith("https://"))
                    self.assertEqual(hashlib.sha256((ROOT / item["path"]).read_bytes()).hexdigest(),
                                     item["sha256"])

    def test_cpu_license_graph_excludes_decoder_and_nvidia_runtimes(self):
        with patch.object(collect_licenses, "ADDITIONAL_PACKAGES", ("setuptools", "pyinstaller", "psutil")):
            names = {collect_licenses.normalize_package_name(d.metadata["Name"])
                     for d in collect_licenses.get_runtime_distributions()}
        self.assertIn("ctranslate2", names)
        self.assertIn("faster-whisper", names)
        self.assertNotIn("av", names)
        self.assertNotIn("nvidia-cublas-cu12", names)
        self.assertNotIn("onnxruntime", names)
        self.assertNotIn("torch", names)
        self.assertNotIn("openai-whisper", names)

"""Optional GPU payload is never acquired on CPU-only machines; cached DLLs stay verified."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import gpu_runtime
import user_settings


class Response(io.BytesIO):
    url = 'https://files.pythonhosted.org/example.whl'


class GpuRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.data = patch.object(gpu_runtime, 'data_directory', return_value=self.folder)
        self.data.start()
        self.addCleanup(self.data.stop)

    def test_no_gpu_never_calls_network(self):
        with patch.object(gpu_runtime, 'gpu_available', return_value=False), \
             patch.object(gpu_runtime, '_wheel_url') as url:
            with self.assertRaisesRegex(RuntimeError, 'NVIDIA GPU'):
                gpu_runtime.enable_gpu()
            url.assert_not_called()

    def test_pypi_metadata_must_match_pinned_wheel_and_digest(self):
        item = {"filename": "nvidia_cublas_cu12-12.8.4.1-py3-none-win_amd64.whl",
                "digests": {"sha256": gpu_runtime.WHEELS["cublas"][2]},
                "url": "https://files.pythonhosted.org/example.whl"}
        with patch.object(gpu_runtime.urllib.request, 'urlopen', return_value=Response(json.dumps({"urls": [item]}).encode())):
            self.assertEqual(gpu_runtime._wheel_url('cublas'), item['url'])
        item['digests']['sha256'] = '0' * 64
        with patch.object(gpu_runtime.urllib.request, 'urlopen', return_value=Response(json.dumps({"urls": [item]}).encode())):
            with self.assertRaisesRegex(RuntimeError, '確認できません'):
                gpu_runtime._wheel_url('cublas')

    def test_verified_cache_works_offline_and_detects_corruption(self):
        packages = {}
        files = {'cublas': ['cublas64_12.dll', 'cublasLt64_12.dll'],
                 'cudnn': ['cudnn64_9.dll']}
        for package, names in files.items():
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, 'w') as bundle:
                for name in names:
                    bundle.writestr(f'nvidia/{package}/bin/{name}', name.encode())
            packages[package] = buffer.getvalue()
        wheels = {package: (package, 'test', hashlib.sha256(payload).hexdigest())
                  for package, payload in packages.items()}
        with patch.object(gpu_runtime, 'WHEELS', wheels), \
             patch.object(gpu_runtime, 'gpu_available', return_value=True), \
             patch.object(gpu_runtime, '_wheel_url', return_value=Response.url), \
             patch.object(gpu_runtime.urllib.request, 'urlopen', side_effect=[Response(packages[p]) for p in files]):
            self.assertEqual(gpu_runtime.enable_gpu(), sum(map(len, packages.values())))
        with patch.object(gpu_runtime, 'WHEELS', wheels), \
             patch.object(gpu_runtime, 'gpu_available', return_value=True), \
             patch.object(gpu_runtime, '_wheel_url') as url:
            self.assertTrue(gpu_runtime.runtime_ready())
            self.assertEqual(gpu_runtime.enable_gpu(), 0)
            url.assert_not_called()
            (self.folder / 'gpu/cublas/bin/cublas64_12.dll').write_bytes(b'corrupt')
            self.assertFalse(gpu_runtime.runtime_ready())

    def test_settings_persist_only_supported_models(self):
        with patch.object(user_settings, 'data_directory', return_value=self.folder):
            self.assertEqual(user_settings.load_settings()['model'], 'small')
            user_settings.save_settings(model='medium', gpu_enabled=True)
            self.assertEqual(user_settings.load_settings(), {'model': 'medium', 'gpu_enabled': True})
            self.assertIn('medium', (self.folder / 'settings.json').read_text())
            with self.assertRaises(ValueError):
                user_settings.save_settings(model='../outside')

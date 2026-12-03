# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 NXUnbound contributors
"""Regression tests for clean CPython packaging and verified HTTPS functionality."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import unittest
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def _load_build_bundle():
    spec = importlib.util.spec_from_file_location('build_bundle', ROOT / 'packaging/build_bundle.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PackagingHttpsTests(unittest.TestCase):
    def test_verify_clean_build_runtime_rejects_codex_paths_and_patched_ssl(self):
        build_bundle = _load_build_bundle()
        with tempfile.TemporaryDirectory() as td:
            clean_ssl = Path(td) / 'ssl.py'
            clean_ssl.write_text('import _ssl\n', encoding='utf-8')
            # Clean paths pass.
            build_bundle.verify_clean_build_runtime(
                executable=str(Path(td) / 'python.exe'),
                base_prefix=str(Path(td) / 'python'),
                ssl_file=str(clean_ssl),
            )
            # Codex/AI-agent runtime prefix must be rejected.
            with self.assertRaisesRegex(RuntimeError, 'codex-runtimes'):
                build_bundle.verify_clean_build_runtime(
                    executable=str(Path(td) / 'python.exe'),
                    base_prefix=r'C:\Users\dev\.cache\codex-runtimes\codex-primary-runtime\dependencies\python',
                    ssl_file=str(clean_ssl),
                )
            # Patched ssl.py referencing codex-rejected-cas.pem must be rejected.
            patched_ssl = Path(td) / 'patched_ssl.py'
            patched_ssl.write_text(
                "_SSLContext.load_verify_locations(self, cafile=os.path.join(os.path.dirname(__file__), 'codex-rejected-cas.pem'))\n",
                encoding='utf-8',
            )
            with self.assertRaisesRegex(RuntimeError, 'codex-rejected-cas'):
                build_bundle.verify_clean_build_runtime(
                    executable=str(Path(td) / 'python.exe'),
                    base_prefix=str(Path(td) / 'python'),
                    ssl_file=str(patched_ssl),
                )

    def test_default_ssl_context_enforces_certificate_and_hostname_verification(self):
        ctx = ssl.create_default_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)

    def test_updater_requires_https_only(self):
        from porter import updater
        with self.assertRaises(ValueError):
            updater._open('http://api.github.com/repos/ItsKorayYT/NXUnbound/releases', 'application/json', 5)

    def test_live_https_certificate_validation_and_frozen_bundle_updater(self):
        """Live HTTPS regression test for release verification and frozen executables.

        Runs automatically when NXUNBOUND_TEST_LIVE_HTTPS=1 or NXUNBOUND_TEST_BUNDLE_EXE
        is set; skipped during offline unit runs where network access or a frozen bundle
        is not guaranteed.
        """
        bundle_exe = os.environ.get('NXUNBOUND_TEST_BUNDLE_EXE', '').strip()
        run_live = os.environ.get('NXUNBOUND_TEST_LIVE_HTTPS') == '1' or bool(bundle_exe)
        if not run_live:
            self.skipTest('set NXUNBOUND_TEST_LIVE_HTTPS=1 or NXUNBOUND_TEST_BUNDLE_EXE to run live HTTPS checks')

        # 1. Verify live HTTPS succeeds with certificate verification enabled and rejects a wrong hostname.
        ctx = ssl.create_default_context()
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        req = urllib.request.Request(
            'https://api.github.com/repos/ItsKorayYT/NXUnbound',
            headers={'User-Agent': 'NXUnbound-Test/1.0'},
        )
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            self.assertEqual(resp.status, 200)
        with self.assertRaises(ssl.SSLCertVerificationError):
            with socket.create_connection(('api.github.com', 443), timeout=15) as raw:
                with ctx.wrap_socket(raw, server_hostname='invalid.example.test'):
                    pass

        # 2. If a standalone frozen executable is supplied, exercise its SSL context and live update checker.
        if bundle_exe:
            exe_path = Path(bundle_exe)
            self.assertTrue(exe_path.is_file(), f'frozen executable not found: {exe_path}')
            build_bundle = _load_build_bundle()
            build_bundle.verify_frozen_https(exe_path, live_https=True)
            out = subprocess.run(
                [str(exe_path), '-m', 'porter', 'update', 'check', '--channel', 'prerelease', '--json'],
                capture_output=True, text=True, check=True,
            )
            payload = json.loads(out.stdout)
            self.assertNotIn('error', payload)
            self.assertEqual(payload.get('repo'), 'ItsKorayYT/NXUnbound')
            self.assertTrue(payload.get('latest_version'))
            asset = payload.get('asset') or {}
            self.assertRegex(asset.get('sha256', ''), r'^[0-9a-f]{64}$')


if __name__ == '__main__':
    unittest.main()

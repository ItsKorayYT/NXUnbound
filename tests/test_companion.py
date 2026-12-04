# SPDX-License-Identifier: GPL-3.0-only
"""Tests for NXUnbound Installer APK delivery (QR encoder, Wi-Fi server, release asset, dialog)."""
import hashlib
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from porter import companion, qrcode, updater


def _make_dummy_apk(path):
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr('AndroidManifest.xml', b'A' * 600)
        zf.writestr('classes.dex', b'B' * 800)
    return path


class TestQrCodeEncoder(unittest.TestCase):
    def test_encodes_short_and_long_urls(self):
        for text, expected_min_ver in (
            ('http://192.168.1.5:8080/dl/abc/', 2),
            ('http://192.168.178.117:54321/dl/a1b2c3d4e5/', 3),
            ('https://example.com/' + 'x' * 160, 8),
        ):
            m = qrcode.encode_qr(text)
            n = len(m)
            self.assertEqual(n, len(m[0]))
            self.assertGreaterEqual((n - 17) // 4, expected_min_ver)
            # Finder pattern dark border in top-left, top-right, bottom-left
            for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
                for i in range(7):
                    self.assertTrue(m[r0][c0 + i])
                    self.assertTrue(m[r0 + 6][c0 + i])
                    self.assertTrue(m[r0 + i][c0])
                    self.assertTrue(m[r0 + i][c0 + 6])
                # 3x3 dark core
                for dr in range(2, 5):
                    for dc in range(2, 5):
                        self.assertTrue(m[r0 + dr][c0 + dc])
            # Fixed dark module
            self.assertTrue(m[n - 8][8])

    def test_rejects_oversized_payload(self):
        with self.assertRaises(ValueError):
            qrcode.encode_qr('a' * 300)


class TestCompanionServerAndHelpers(unittest.TestCase):
    def test_apk_validation_and_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            bad = td / 'not_apk.apk'
            bad.write_bytes(b'not a zip')
            self.assertFalse(companion.valid_apk(bad))

            good = _make_dummy_apk(td / 'good.apk')
            self.assertTrue(companion.valid_apk(good))

            dest = td / 'exported'
            saved = companion.save_apk(dest, apk_path=good)
            self.assertTrue(Path(saved['path']).is_file())
            self.assertEqual(saved['sha256'], hashlib.sha256(good.read_bytes()).hexdigest())

    def test_wifi_share_server_serves_landing_and_apk_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = _make_dummy_apk(Path(tmp) / 'installer.apk')
            expected_bytes = apk.read_bytes()
            events = []
            with companion.ApkShareServer(apk, bind_host='127.0.0.1', port=0, on_download=events.append) as srv:
                # Landing page
                with urllib.request.urlopen(srv.url_for('127.0.0.1'), timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    body = resp.read().decode('utf-8')
                    self.assertIn('NXUnbound Installer', body)
                    self.assertIn(srv.apk_url_path, body)
                # APK download
                with urllib.request.urlopen(srv.apk_url_for('127.0.0.1'), timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get('Content-Type'), 'application/vnd.android.package-archive')
                    self.assertEqual(resp.read(), expected_bytes)
                self.assertEqual(srv.downloads, 1)
                self.assertEqual(events, [1])
                # Unknown path rejected with 404
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f'http://127.0.0.1:{srv.port}/etc/passwd', timeout=5)
                self.assertEqual(ctx.exception.code, 404)

    def test_updater_selects_installer_apk_asset(self):
        sha = 'a' * 64
        releases = [{
            'tag_name': 'v0.6.0',
            'draft': False,
            'prerelease': False,
            'published_at': '2026-12-01T00:00:00Z',
            'body': 'Release notes',
            'assets': [{
                'name': 'NXUnboundInstaller-v0.6.0.apk',
                'browser_download_url': 'https://github.com/ItsKorayYT/NXUnbound/releases/download/v0.6.0/NXUnboundInstaller-v0.6.0.apk',
                'digest': f'sha256:{sha}',
                'size': 90000,
            }],
        }]
        res = updater.select_release(releases, current_version='0.6.0', channel='stable', repo='ItsKorayYT/NXUnbound')
        self.assertIsNotNone(res.get('installer_asset'))
        self.assertEqual(res['installer_asset']['name'], 'NXUnboundInstaller-v0.6.0.apk')
        self.assertEqual(res['installer_asset']['sha256'], sha)


try:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    from gui.dialogs import InstallerDialog
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, 'PySide6 is needed for GUI dialog tests')
class TestInstallerDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_dialog_starts_wifi_server_renders_qr_and_stops_on_close(self):
        with tempfile.TemporaryDirectory() as tmp:
            apk = _make_dummy_apk(Path(tmp) / 'installer.apk')
            meta = companion._apk_meta(apk, 'local')
            with patch.object(InstallerDialog, '_load_status'):
                dlg = InstallerDialog()
            self.addCleanup(dlg.deleteLater)
            dlg._on_status({
                'apk': meta,
                'adb_available': True,
                'devices': [],
                'device_connected': False,
                'device_serial': '',
                'device_model': '',
                'installed_on_device': False,
                'lan_ips': ['192.168.1.42'],
                'release_url': 'https://github.com/ItsKorayYT/NXUnbound/releases',
            }, 0)
            self.assertIsNotNone(dlg._server)
            self.assertIn('http://192.168.1.42:', dlg.url_edit.text())
            self.assertFalse(dlg.qr_lbl.pixmap().isNull())
            self.assertTrue(dlg.save_btn.isEnabled())
            self.assertFalse(dlg.adb_btn.isEnabled())
            dlg.close()
            self.assertIsNone(dlg._server)


if __name__ == '__main__':
    unittest.main()

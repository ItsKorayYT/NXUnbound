# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 nx2android-mali contributors
"""Compliance regression checks for GPL-3.0-only licensing, packaging, and repo hygiene."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GPLV3_SHA256 = '8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903'


class LicensingAndPackaging(unittest.TestCase):
    def test_root_license_is_official_gplv3(self):
        lic = ROOT / 'LICENSE'
        self.assertTrue(lic.is_file(), 'missing root LICENSE')
        raw = lic.read_bytes()
        self.assertIn(b'GNU GENERAL PUBLIC LICENSE', raw)
        self.assertIn(b'Version 3, 29 June 2007', raw)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), GPLV3_SHA256)

    def test_upstream_and_third_party_notices_preserved(self):
        for rel in (
            'nxnative/LICENSE',
            'THIRD_PARTY_NOTICES.md',
            'docs/LICENSING_AND_LEGAL_AUDIT.md',
            'nxnative/dm/third_party/README.md',
            'nxnative/dm/third_party/bcdec/LICENSE',
            'nxnative/dm/third_party/flip/LICENSE',
            'nxnative/dm/third_party/fusion-pixel-font/OFL.txt',
            'nxnative/dm/third_party/libadrenotools/LICENSE',
            'nxnative/dm/third_party/libadrenotools/lib/linkernsbypass/LICENSE',
            'nxnative/dm/third_party/libvpx/LICENSE',
            'nxnative/dm/third_party/libvpx/PATENTS',
            'nxnative/dm/third_party/macnativegames/LICENSE',
            'nxnative/dm/third_party/ryujinx/LICENSE.txt',
            'nxnative/dm/third_party/ryujinx/src/Spv.Generator/LICENSE',
            'nxnative/dm/third_party/stb_vorbis/LICENSE',
            'nxnative/dm/third_party/vulkan-headers/LICENSE.md',
            'nxnative/dm/third_party/zstd/LICENSE',
            'nxnative/dm/android/shaders/sgsr1.LICENSE',
        ):
            self.assertTrue((ROOT / rel).is_file(), f'missing license/notice file: {rel}')
        self.assertIn('MIT License', (ROOT / 'nxnative/LICENSE').read_text(encoding='utf-8'))

    def test_compiled_in_fallback_font_is_gplv3_clean_room(self):
        hdr = (ROOT / 'nxnative/dm/android/pixel_font_latin1.h').read_text(encoding='utf-8')
        self.assertIn('SPDX-License-Identifier: GPL-3.0-only', hdr)
        self.assertNotIn('OFL', hdr)
        self.assertNotIn('fusion-pixel-font', hdr)
        gen = ROOT / 'nxnative/dm/tools/make_builtin_latin1_font.py'
        self.assertTrue(gen.is_file())
        self.assertIn('SPDX-License-Identifier: GPL-3.0-only', gen.read_text(encoding='utf-8'))

    def test_no_private_defaults_in_mali_devtools_or_docs(self):
        ps1 = (ROOT / 'devtools/mali-device.ps1').read_text(encoding='utf-8')
        # Parameter defaults must not embed a personal device model, codename, or title ID.
        self.assertRegex(ps1, r"\$TitleId\s*=\s*''")
        self.assertRegex(ps1, r"\$Model\s*=\s*''")
        self.assertRegex(ps1, r"\$DeviceCode\s*=\s*''")
        self.assertNotIn('Split-Path $repo', ps1)
        for rel in ('devtools/mali-device.ps1', 'devtools/mali-pack.py', 'docs/MALI_DEVELOPMENT.md'):
            txt = (ROOT / rel).read_text(encoding='utf-8')
            self.assertNotRegex(txt, r'(?i)[A-Z]:\\Users\\|/Users/[A-Za-z0-9._-]+|/home/[A-Za-z0-9._-]+', f'{rel} has a personal user path')
            self.assertNotRegex(txt, r'\b(?:192\.168|10\.\d{1,3})\.\d{1,3}\.\d{1,3}\b', f'{rel} has a LAN IP address')
            self.assertNotRegex(txt, r'BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY', f'{rel} has private key material')
        mali_doc = (ROOT / 'docs/MALI_DEVELOPMENT.md').read_text(encoding='utf-8')
        self.assertNotRegex(mali_doc, r'(?i)\bapk\b[^\n]*[0-9a-f]{64}', 'docs/MALI_DEVELOPMENT.md must not include local APK SHA-256 digests')

    def test_readme_declares_gplv3_and_upstream_mit(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn('GPL-3.0-only', readme)
        self.assertIn('nxnative/LICENSE', readme)
        self.assertIn('THIRD_PARTY_NOTICES.md', readme)
        self.assertIn('docs/LICENSING_AND_LEGAL_AUDIT.md', readme)

    def test_source_release_archive_helper(self):
        pkg_script = (ROOT / 'packaging/build_bundle.py').read_text(encoding='utf-8')
        for marker in ('CORRESPONDING_SOURCE.txt', 'BUILD_PYTHON_DEPS.txt', 'THIRD_PARTY_NOTICES.md', 'UPSTREAM_MIT_LICENSE', 'git'):
            self.assertIn(marker, pkg_script)
        # Verify corresponding_source_text and python_deps_manifest without polluting dist/.
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_bundle', ROOT / 'packaging/build_bundle.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        notice = m.corresponding_source_text('v0.5.0-rc1', 'deadbeef', 'nxunbound-v0.5.0-rc1-source.tar.gz')
        self.assertIn('NXUnbound', notice)
        self.assertIn('GPL-3.0-only', notice)
        self.assertIn('UPSTREAM_MIT_LICENSE', notice)
        self.assertIn('LGPL-3.0-only', notice)
        self.assertIn('nxunbound-v0.5.0-rc1-source.tar.gz', notice)
        self.assertIn(m.THIRD_PARTY_SOURCE_TAG, notice)
        self.assertIn(m.THIRD_PARTY_SOURCE_ARCHIVES['windows-x64'][1], notice)
        self.assertIn(m.THIRD_PARTY_SOURCE_ARCHIVES['linux-x64'][1], notice)
        self_notice = m.corresponding_source_text('v0.6.2', 'deadbeef', 'nxunbound-v0.6.2-source.tar.gz', third_party_tag='self')
        self.assertIn('nxunbound-v0.6.2-windows-x64-third-party-source.zip', self_notice)
        deps = m.python_deps_manifest()
        self.assertTrue(re.search(r'^[\w.-]+==\S+$', deps, re.M), 'expected package==version lines')
        dep_lines = [ln for ln in deps.splitlines() if ln.strip()]
        self.assertEqual(len(dep_lines), len(set(dep_lines)), 'python_deps_manifest must not emit duplicate lines')

    def test_windows_and_linux_third_party_source_tooling_present(self):
        import json
        for rel in (
            'packaging/windows-x64-requirements.txt',
            'packaging/windows-native-sources.json',
            'packaging/collect_windows_sources.py',
            'packaging/WINDOWS_NATIVE_NOTICES.txt',
            'packaging/QT_WINDOWS_NOTICES.txt',
            'packaging/linux-x64-requirements.txt',
            'packaging/linux-native-sources.json',
            'packaging/collect_linux_sources.py',
            'packaging/LINUX_NATIVE_NOTICES.txt',
            'packaging/QT_LINUX_NOTICES.txt',
            'packaging/APPIMAGE_RUNTIME_LICENSE.txt',
            'packaging/Qt-LGPL-3.0.txt',
        ):
            self.assertTrue((ROOT / rel).is_file(), f'missing platform packaging/licensing file: {rel}')
        for lock_rel in ('packaging/windows-native-sources.json', 'packaging/linux-native-sources.json'):
            rows = json.loads((ROOT / lock_rel).read_text(encoding='utf-8'))
            self.assertTrue(rows, f'empty native lock: {lock_rel}')
            for row in rows:
                self.assertRegex(row['sha256'], r'^[0-9a-f]{64}$')
                self.assertTrue(row['url'].startswith('https://'))

    def test_prebuilt_bootstrap_dex_matches_java_sources(self):
        from porter import android_dex
        dex = ROOT / 'nxnative/dm/android/apk/bootstrap.dex'
        fp_file = ROOT / 'nxnative/dm/android/apk/bootstrap.dex.sha256'
        self.assertTrue(dex.is_file(), 'missing prebuilt bootstrap.dex')
        self.assertTrue(fp_file.is_file(), 'missing bootstrap.dex.sha256')
        self.assertEqual(fp_file.read_text(encoding='utf-8').strip(), android_dex.source_fingerprint())


if __name__ == '__main__':
    unittest.main()

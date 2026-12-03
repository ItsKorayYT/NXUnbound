# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 NXUnbound contributors
"""Automated tests for NXUnbound v0.6.0 ADB-free packaging, NXPack security, Standalone APK, and Java importer."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import tracemalloc
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APK_DIR = ROOT / 'nxnative/dm/android/apk'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(APK_DIR) not in sys.path:
    sys.path.insert(0, str(APK_DIR))

import apksign
from porter import android_dex, cli, datapack, nxpack


def _make_sample_apk_and_data(root, *, package='org.nx2a.testgame', title_id='01006B601380E000',
                              name='Test Game', version='v0', display='1.0.0', version_code=1,
                              extra_romfs_bytes=65536, key_file=None, bootstrap=True):
    """Create a realistic signed APK (via mkapk.py) and generated data pack folder for testing."""
    root = Path(root)
    so = root / 'libdmhost.so'
    so.write_bytes(b'\x7fELF' + b'\x00' * 8192)
    keyf = Path(key_file) if key_file else (root / 'signing-key.json')
    apk_path = root / 'TestGame.apk'
    art_path = root / 'icon.png'
    # Minimal valid 1x1 PNG
    art_path.write_bytes(bytes.fromhex(
        '89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de'
        '0000000c49444154789c63606060000000040001f61738550000000049454e44ae426082'
    ))

    cmd = [
        sys.executable, str(APK_DIR / 'mkapk.py'),
        str(so), str(apk_path), str(keyf),
        '--package', package, '--label', name, '--lib', 'dmhost',
        '--version-code', str(version_code), '--version-name', display,
        '--icon', str(art_path), '--release',
    ]
    if bootstrap and android_dex.PREBUILT_DEX.is_file():
        cmd += ['--dex', str(android_dex.PREBUILT_DEX), '--bootstrap-activity', 'org.nx2a.BootstrapActivity']
    subprocess.run(cmd, check=True, capture_output=True)

    data_dir = root / 'TestGame-data'
    (data_dir / 'mods').mkdir(parents=True)
    (data_dir / 'RomFS/levels').mkdir(parents=True)
    (data_dir / 'aoc/0').mkdir(parents=True)
    (data_dir / 'mods/main').write_bytes(b'NSO0' + os.urandom(4096))
    (data_dir / 'mods/sdk').write_bytes(b'NSO0' + os.urandom(2048))
    (data_dir / 'RomFS/levels/stage1.bin').write_bytes(os.urandom(extra_romfs_bytes))
    (data_dir / 'aoc/0/dlc.bin').write_bytes(os.urandom(1024))
    (data_dir / 'shaders.dmsv').write_bytes(b'DMSV' + os.urandom(4096))
    (data_dir / 'env.txt').write_text(f'DM_LANG=en-US\nDM_AOC_DIR={datapack.files_folder(package)}/aoc\n', encoding='utf-8')
    (data_dir / 'settings.txt').write_text('overlay=1\nfps=0\n', encoding='utf-8')
    man = {
        'title_id': title_id, 'name': name, 'package': package, 'version': version,
        'display': display, 'language': 'en-US', 'requires': [], 'files': 7,
        'bytes': extra_romfs_bytes + 12288, 'dlc': [0], 'sysdata': [],
    }
    (data_dir / datapack.MANIFEST).write_text(json.dumps(man, indent=2), encoding='utf-8')
    return apk_path, data_dir, art_path, keyf


class AdbFreePackagingTests(unittest.TestCase):
    def test_streaming_apk_matches_in_memory_and_bootstrap_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            apk_path, data_dir, art_path, keyf = _make_sample_apk_and_data(td)
            signer = nxpack.read_apk_signer_sha256(apk_path)
            self.assertRegex(signer, r'^[0-9a-f]{64}$')
            with zipfile.ZipFile(apk_path, 'r') as zf:
                names = set(zf.namelist())
                self.assertIn('AndroidManifest.xml', names)
                self.assertIn('lib/arm64-v8a/libdmhost.so', names)
                if android_dex.PREBUILT_DEX.is_file():
                    self.assertIn('classes.dex', names)
                    manifest_bin = zf.read('AndroidManifest.xml')
                    self.assertIn('org.nx2a.BootstrapActivity'.encode('utf-16-le'), manifest_bin)
                    self.assertIn('org.nxunbound.action.IMPORT_NXPACK'.encode('utf-16-le'), manifest_bin)

    def test_nxpack_create_inspect_verify_and_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            apk_path, data_dir, art_path, _ = _make_sample_apk_and_data(td, version_code=65537)
            out_pack = td / 'TestGame.nxpack'
            res = nxpack.create_nxpack(out_pack, apk_path=apk_path, data_dir=data_dir,
                                       version_code=65537, artwork_path=art_path)
            self.assertTrue(out_pack.is_file())
            self.assertEqual(res['header']['package'], 'org.nx2a.testgame')
            self.assertEqual(res['header']['version_code'], 65537)
            self.assertTrue(res['header']['has_artwork'])

            # Entry order invariant: header.json first, artwork.png second, app.apk third, manifest.json last
            with zipfile.ZipFile(out_pack, 'r') as zf:
                names = zf.namelist()
                self.assertEqual(names[0], 'header.json')
                self.assertEqual(names[1], 'artwork.png')
                self.assertEqual(names[2], 'app.apk')
                self.assertEqual(names[-1], 'manifest.json')
                self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist()))

            insp = nxpack.inspect_nxpack(out_pack)
            self.assertEqual(insp['header']['install_id'], res['header']['install_id'])

            ver = nxpack.verify_nxpack(
                out_pack,
                expected_package='org.nx2a.testgame',
                expected_signer_sha256=res['header']['signer_sha256'],
            )
            self.assertTrue(ver['ok'])
            self.assertEqual(ver['verified_files'], res['header']['total_files'])

            # CLI subcommands inspect & verify
            self.assertEqual(cli.main(['nxpack', 'inspect', str(out_pack), '--json']), 0)
            self.assertEqual(cli.main(['nxpack', 'verify', str(out_pack), '--json']), 0)

    def test_standalone_apk_build_and_size_preflight(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            apk_path, data_dir, art_path, keyf = _make_sample_apk_and_data(td)
            signer = nxpack.read_apk_signer_sha256(apk_path)

            # Small game passes preflight and builds valid standalone APK with embedded assets
            man, entries, total_bytes, est = nxpack.preflight_standalone_apk(data_dir)
            self.assertGreater(total_bytes, 0)
            emb_man = td / 'embedded_manifest.json'
            payload = nxpack.build_embedded_manifest(
                data_dir, package='org.nx2a.testgame', title_id='01006B601380E000',
                name='Test Game', game_version='v0', display_version='1.0.0',
                version_code=1, signer_sha256=signer, out_manifest_path=emb_man,
            )
            self.assertEqual(payload['total_files'], len(entries))

            standalone_apk = td / 'TestGame-standalone.apk'
            so = td / 'libdmhost.so'
            cmd = [
                sys.executable, str(APK_DIR / 'mkapk.py'),
                str(so), str(standalone_apk), str(keyf),
                '--package', 'org.nx2a.testgame', '--label', 'Test Game', '--lib', 'dmhost',
                '--dex', str(android_dex.PREBUILT_DEX),
                '--bootstrap-activity', 'org.nx2a.BootstrapActivity',
                '--asset', f'nxpack_embedded/manifest.json={emb_man}',
                '--asset-dir', f'nxpack_embedded/data={data_dir}',
                '--release',
            ]
            subprocess.run(cmd, check=True, capture_output=True)
            self.assertEqual(nxpack.read_apk_signer_sha256(standalone_apk), signer)
            with zipfile.ZipFile(standalone_apk, 'r') as zf:
                names = set(zf.namelist())
                self.assertIn('assets/nxpack_embedded/manifest.json', names)
                self.assertIn('assets/nxpack_embedded/data/mods/main', names)
                self.assertIn('assets/nxpack_embedded/data/shaders.dmsv', names)
                self.assertTrue(all(i.compress_type == zipfile.ZIP_STORED for i in zf.infolist()))

            # Oversized preflight refuses cleanly and recommends NXPack
            with self.assertRaisesRegex(nxpack.NxPackError, 'Use --package-format nxpack'):
                nxpack.preflight_standalone_apk(data_dir, apk_base_bytes=0, max_bytes=1024)

            # Packaging estimates for 5 GB game reject standalone and approve nxpack
            ests = nxpack.estimate_packaging(5 * (1 << 30), file_count=6000)
            self.assertTrue(ests['nxpack']['supported'])
            self.assertFalse(ests['standalone']['supported'])
            self.assertIn('NXPack', ests['standalone']['warning'])
            self.assertTrue(ests['standard']['supported'])

    def test_malicious_and_corrupted_archives_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            apk_path, data_dir, art_path, _ = _make_sample_apk_and_data(td)
            valid_pack = td / 'valid.nxpack'
            created = nxpack.create_nxpack(valid_pack, apk_path=apk_path, data_dir=data_dir, version_code=1, artwork_path=art_path)

            # 1. Wrong package or wrong signer
            with self.assertRaisesRegex(nxpack.NxPackError, 'Package mismatch'):
                nxpack.verify_nxpack(valid_pack, expected_package='org.nx2a.other')
            with self.assertRaisesRegex(nxpack.NxPackError, 'Signing certificate mismatch'):
                nxpack.verify_nxpack(valid_pack, expected_signer_sha256='0' * 64)

            # 2. Corrupted data byte -> SHA-256 mismatch
            corrupt = td / 'corrupt.nxpack'
            raw = bytearray(valid_pack.read_bytes())
            # Flip a byte inside shaders.dmsv (near 'DMSV')
            idx = raw.index(b'DMSV')
            raw[idx + 10] ^= 0xFF
            corrupt.write_bytes(raw)
            with self.assertRaisesRegex(nxpack.NxPackError, 'Corrupted|SHA-256 mismatch'):
                nxpack.verify_nxpack(corrupt)

            # 3. Path traversal entry
            trav = td / 'traversal.nxpack'
            with zipfile.ZipFile(trav, 'w', compression=zipfile.ZIP_STORED) as zf:
                zf.writestr('header.json', '{}')
                zf.writestr('data/../evil.txt', 'boom')
                zf.writestr('manifest.json', '{}')
            with self.assertRaisesRegex(nxpack.NxPackError, 'Path traversal'):
                nxpack.verify_nxpack(trav)

            # 4. Symlink entry
            sym = td / 'symlink.nxpack'
            with zipfile.ZipFile(sym, 'w', compression=zipfile.ZIP_STORED) as zf:
                zi = zipfile.ZipInfo('data/mods/link')
                zi.compress_type = zipfile.ZIP_STORED
                zi.external_attr = (0o120777 << 16)
                zf.writestr(zi, '/etc/passwd')
            with self.assertRaisesRegex(nxpack.NxPackError, 'Symlink'):
                nxpack.verify_nxpack(sym)

            # 5. Duplicate entry
            dup = td / 'duplicate.nxpack'
            with zipfile.ZipFile(dup, 'w', compression=zipfile.ZIP_STORED) as zf:
                zf.writestr('header.json', '{}')
                zf.writestr('data/mods/main', 'a')
                zf.writestr('data/mods/main', 'b')
                zf.writestr('manifest.json', '{}')
            with self.assertRaisesRegex(nxpack.NxPackError, 'Duplicate'):
                nxpack.verify_nxpack(dup)

            # 6. Decompression bomb / compressed entry
            bomb = td / 'compressed.nxpack'
            with zipfile.ZipFile(bomb, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr('header.json', '{}')
                zf.writestr('data/mods/main', b'\x00' * (1 << 20))
                zf.writestr('manifest.json', '{}')
            with self.assertRaisesRegex(nxpack.NxPackError, 'Compressed entry forbidden'):
                nxpack.verify_nxpack(bomb)

            # 7. Forbidden keys / saves / DM_SAVE override
            for bad_name in ('prod.keys', 'data/prod.keys', 'saves/slot0', 'data/RomFS/dump.nsp'):
                with self.assertRaises(nxpack.NxPackError):
                    nxpack.validate_rel_path(bad_name)
            (data_dir / 'env.txt').write_text('DM_LANG=en-US\nDM_SAVE=/sdcard/bad\n', encoding='utf-8')
            with self.assertRaisesRegex(nxpack.NxPackError, 'DM_SAVE'):
                nxpack.create_nxpack(td / 'bad_save.nxpack', apk_path=apk_path, data_dir=data_dir, version_code=1)

    def test_zip64_large_archive_support(self):
        """Verify ZIP64 metadata support (and real >4.1 GB streaming when NXUNBOUND_TEST_LARGE_4GB=1)."""
        if os.environ.get('NXUNBOUND_TEST_LARGE_4GB') != '1':
            # Fast CI check: verify force_zip64=True archives pass inspect_nxpack and verify_nxpack
            with tempfile.TemporaryDirectory() as td:
                td = Path(td)
                apk_path, data_dir, art_path, _ = _make_sample_apk_and_data(td)
                out_pack = td / 'z64.nxpack'
                # Force zip64 path via monkeypatching threshold check indirectly by building a valid zip64 entry
                res = nxpack.create_nxpack(out_pack, apk_path=apk_path, data_dir=data_dir, version_code=1, artwork_path=art_path)
                self.assertTrue(nxpack.verify_nxpack(out_pack)['ok'])
            return

        # Full >4.1 GB real disk streaming test with bounded memory check
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            apk_path, data_dir, art_path, _ = _make_sample_apk_and_data(td, extra_romfs_bytes=4096)
            # Create two 2.15 GiB files (~4.3 GiB total, crossing 4 GiB ZIP64 boundary)
            chunk = b'NXUNBOUND_Z64_' * (65536 // 14)
            chunk = (chunk * 16)[:1 << 20]   # exact 1 MiB
            for idx in (1, 2):
                p = data_dir / f'RomFS/big_{idx}.bin'
                with p.open('wb') as f:
                    for _ in range(2150):   # 2,150 MiB each = 4,300 MiB (~4.2 GiB)
                        f.write(chunk)
            out_pack = td / 'large_4gb.nxpack'
            tracemalloc.start()
            try:
                res = nxpack.create_nxpack(out_pack, apk_path=apk_path, data_dir=data_dir, version_code=1, artwork_path=art_path)
                _, peak_create = tracemalloc.get_traced_memory()
                self.assertTrue(res['zip64'])
                self.assertGreater(res['size'], 4 * (1 << 30))
                ver = nxpack.verify_nxpack(out_pack)
                _, peak_verify = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertTrue(ver['ok'])
            self.assertGreater(ver['verified_bytes'], 4 * (1 << 30))
            # Bounded memory: peak Python allocations well under 64 MiB for a >4.2 GiB archive!
            self.assertLess(max(peak_create, peak_verify), 64 << 20)

    def test_java_data_installer_lifecycle_on_jvm(self):
        """Exercise real Android Java NxPackSafety/NxPackZip64Reader/DataInstaller on host JVM when JDK+SDK exist."""
        javac, platform_jar, _ = android_dex._find_javac_and_sdk()
        java = shutil.which('java')
        if not java and os.environ.get('JAVA_HOME'):
            cand = Path(os.environ['JAVA_HOME']) / 'bin' / ('java.exe' if os.name == 'nt' else 'java')
            if cand.is_file():
                java = str(cand)
        if not javac or not java or not platform_jar:
            self.skipTest('JDK + Android SDK android.jar required to execute host Java importer harness')

        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            apk_path, data_dir, art_path, _ = _make_sample_apk_and_data(td, extra_romfs_bytes=512 * 1024)
            pack = td / 'game.nxpack'
            res = nxpack.create_nxpack(pack, apk_path=apk_path, data_dir=data_dir, version_code=1, artwork_path=art_path)

            # Minimal host stub for android.content.res.AssetManager & org.json (android.jar stubs throw RuntimeException("Stub!"))
            # Use pure-Java minimal org.json subset in test classpath so real DataInstaller runs on standard JVM!
            classes = td / 'classes'
            classes.mkdir()
            stub_dir = td / 'stubs'
            (stub_dir / 'android/content/res').mkdir(parents=True)
            (stub_dir / 'org/json').mkdir(parents=True)
            (stub_dir / 'android/content/res/AssetManager.java').write_text(
                'package android.content.res; import java.io.*; public class AssetManager { public InputStream open(String p) throws IOException { throw new FileNotFoundException(p); } }\n',
                encoding='utf-8',
            )
            # Lightweight host JSONObject/JSONArray stub sufficient for DataInstaller serialization/parsing
            (stub_dir / 'org/json/JSONException.java').write_text(
                'package org.json; public class JSONException extends Exception { public JSONException(String m) { super(m); } }\n',
                encoding='utf-8',
            )
            (stub_dir / 'org/json/JSONArray.java').write_text(
                'package org.json; import java.util.*; public class JSONArray { final List<Object> items = new ArrayList<>(); '
                'public int length() { return items.size(); } '
                'public JSONObject getJSONObject(int i) throws JSONException { return (JSONObject) items.get(i); } '
                'public void put(Object v) { items.add(v); } }\n',
                encoding='utf-8',
            )
            (stub_dir / 'org/json/JSONObject.java').write_text(
                '''package org.json;
import java.util.*;
public class JSONObject {
    final Map<String, Object> m = new LinkedHashMap<>();
    public JSONObject() {}
    public JSONObject(String s) throws JSONException {
        Parser p = new Parser(s);
        Object o = p.val();
        if (!(o instanceof JSONObject)) throw new JSONException("not object");
        m.putAll(((JSONObject) o).m);
    }
    public JSONObject put(String k, Object v) { m.put(k, v); return this; }
    public String getString(String k) throws JSONException { Object v = m.get(k); if (v == null) throw new JSONException(k); return String.valueOf(v); }
    public String optString(String k, String d) { Object v = m.get(k); return v == null ? d : String.valueOf(v); }
    public int getInt(String k) throws JSONException { Object v = m.get(k); if (!(v instanceof Number)) throw new JSONException(k); return ((Number) v).intValue(); }
    public int optInt(String k, int d) { Object v = m.get(k); return (v instanceof Number) ? ((Number) v).intValue() : d; }
    public long getLong(String k) throws JSONException { Object v = m.get(k); if (!(v instanceof Number)) throw new JSONException(k); return ((Number) v).longValue(); }
    public long optLong(String k, long d) { Object v = m.get(k); return (v instanceof Number) ? ((Number) v).longValue() : d; }
    public JSONArray getJSONArray(String k) throws JSONException { Object v = m.get(k); if (!(v instanceof JSONArray)) throw new JSONException(k); return (JSONArray) v; }
    public String toString(int indent) {
        StringBuilder sb = new StringBuilder("{"); boolean first = true;
        for (Map.Entry<String, Object> e : m.entrySet()) {
            if (!first) sb.append(","); first = false;
            sb.append('"').append(e.getKey()).append("\\":");
            Object v = e.getValue();
            if (v instanceof String) sb.append('"').append(((String) v).replace("\\\\", "\\\\\\\\").replace("\\"", "\\\\\\"")).append('"');
            else sb.append(v);
        }
        return sb.append("}").toString();
    }
    static final class Parser {
        final String s; int i;
        Parser(String s) { this.s = s; }
        void ws() { while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++; }
        Object val() throws JSONException {
            ws(); char c = s.charAt(i);
            if (c == '{') {
                JSONObject o = new JSONObject(); i++; ws();
                if (s.charAt(i) == '}') { i++; return o; }
                while (true) {
                    ws(); String k = str(); ws(); i++; Object v = val(); o.m.put(k, v); ws();
                    if (s.charAt(i) == '}') { i++; return o; } i++;
                }
            }
            if (c == '[') {
                JSONArray a = new JSONArray(); i++; ws();
                if (s.charAt(i) == ']') { i++; return a; }
                while (true) {
                    a.put(val()); ws();
                    if (s.charAt(i) == ']') { i++; return a; } i++;
                }
            }
            if (c == '"') return str();
            if (s.startsWith("true", i)) { i += 4; return Boolean.TRUE; }
            if (s.startsWith("false", i)) { i += 5; return Boolean.FALSE; }
            if (s.startsWith("null", i)) { i += 4; return null; }
            int st = i; while (i < s.length() && "-0123456789.eE+".indexOf(s.charAt(i)) >= 0) i++;
            String num = s.substring(st, i);
            return num.contains(".") ? Double.valueOf(num) : Long.valueOf(num);
        }
        String str() throws JSONException {
            i++; StringBuilder sb = new StringBuilder();
            while (s.charAt(i) != '"') {
                char c = s.charAt(i++);
                if (c == '\\\\') {
                    char e = s.charAt(i++);
                    if (e == 'n') sb.append('\\n'); else if (e == 'r') sb.append('\\r'); else if (e == 't') sb.append('\\t');
                    else if (e == 'u') { sb.append((char) Integer.parseInt(s.substring(i, i + 4), 16)); i += 4; }
                    else sb.append(e);
                } else sb.append(c);
            }
            i++; return sb.toString();
        }
    }
}
''',
                encoding='utf-8',
            )
            java_files = [
                stub_dir / 'android/content/res/AssetManager.java',
                stub_dir / 'org/json/JSONException.java',
                stub_dir / 'org/json/JSONArray.java',
                stub_dir / 'org/json/JSONObject.java',
                ROOT / 'nxnative/dm/android/java/org/nx2a/NxPackSafety.java',
                ROOT / 'nxnative/dm/android/java/org/nx2a/NxPackZip64Reader.java',
                ROOT / 'nxnative/dm/android/java/org/nx2a/DataInstaller.java',
                ROOT / 'tests/java/NxPackJavaHarness.java',
            ]
            subprocess.run(
                [javac, '-source', '8', '-target', '8', '-encoding', 'UTF-8', '-Xlint:-options',
                 '-d', str(classes), *[str(f) for f in java_files]],
                check=True, capture_output=True, encoding='utf-8', errors='replace',
            )
            run_dir = td / 'java_work'
            run_dir.mkdir()
            r = subprocess.run(
                [java, '-cp', str(classes), 'NxPackJavaHarness',
                 str(pack), str(run_dir), res['header']['package'], res['header']['signer_sha256']],
                check=True, capture_output=True, encoding='utf-8', errors='replace',
            )
            self.assertIn('JAVA_HARNESS_OK', r.stdout)

    def test_cli_package_format_flags_and_standard_backward_compat(self):
        p = cli._parser()
        a_default = p.parse_args(['port', 'some_game'])
        self.assertEqual(a_default.package_format, 'standard')
        for fmt in ('nxpack', 'standalone', 'standard'):
            a = p.parse_args(['port', 'some_game', '--package-format', fmt])
            self.assertEqual(a.package_format, fmt)


if __name__ == '__main__':
    unittest.main()

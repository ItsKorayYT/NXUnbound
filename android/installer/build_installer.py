#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 NXUnbound contributors
"""Reproducible builder for the standalone NXUnbound Installer Android APK (org.nxunbound.installer).

Uses official Android SDK build-tools (aapt2 + d8 + apksigner verify) and JDK javac,
with zero external Maven/Gradle dependencies and zero network access during compilation.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent


def find_sdk():
    candidates = []
    for env_key in ('ANDROID_HOME', 'ANDROID_SDK_ROOT'):
        if os.environ.get(env_key):
            candidates.append(Path(os.environ[env_key]))
    candidates.append(REPO.parent / '.android-sdk')
    candidates.append(Path.home() / 'AppData/Local/Android/Sdk')
    candidates.append(Path.home() / 'Android/Sdk')
    for root in candidates:
        if not root.is_dir():
            continue
        plats = list((root / 'platforms').glob('android-*/android.jar'))
        bts = [p for p in (root / 'build-tools').glob('*') if (p / ('aapt2.exe' if os.name == 'nt' else 'aapt2')).is_file()]
        if plats and bts:
            ver = lambda p: tuple(int(x) for x in re.findall(r'\d+', p.parent.name if p.is_file() else p.name))
            return root, max(plats, key=ver), max(bts, key=ver)
    raise SystemExit('Android SDK with platforms/android-* and build-tools/* (aapt2, d8) is required (set ANDROID_HOME).')


def find_javac():
    if os.environ.get('JAVA_HOME'):
        c = Path(os.environ['JAVA_HOME']) / 'bin' / ('javac.exe' if os.name == 'nt' else 'javac')
        if c.is_file():
            return str(c)
    c = shutil.which('javac')
    if not c:
        raise SystemExit('JDK javac not found (set JAVA_HOME).')
    return c


def _default_version():
    sys.path.insert(0, str(REPO))
    from porter import __version__
    parts = [int(x) for x in re.findall(r'\d+', __version__)[:3]]
    while len(parts) < 3:
        parts.append(0)
    return __version__, parts[0] * 10000 + parts[1] * 100 + parts[2]


def build_installer(out_apk, key_file=None, version_name=None, version_code=None):
    def_name, def_code = _default_version()
    version_name = version_name or def_name
    version_code = version_code if version_code is not None else def_code
    sdk, platform_jar, bt_dir = find_sdk()
    javac = find_javac()
    aapt2 = bt_dir / ('aapt2.exe' if os.name == 'nt' else 'aapt2')
    d8 = bt_dir / ('d8.bat' if os.name == 'nt' else 'd8')
    apksigner = bt_dir / ('apksigner.bat' if os.name == 'nt' else 'apksigner')

    sys.path.insert(0, str(REPO / 'nxnative/dm/android/apk'))
    import apksign

    out_apk = Path(out_apk).resolve()
    out_apk.parent.mkdir(parents=True, exist_ok=True)
    key_path = Path(key_file) if key_file else (out_apk.parent / 'installer-signing-key.json')
    if key_path.is_file():
        raw_k = json.loads(key_path.read_text(encoding='utf-8'))
        k = {a: int(v) for a, v in raw_k.items() if a != 'cert'}
        crt = bytes.fromhex(raw_k['cert'])
    else:
        k = apksign.gen_key()
        crt = apksign.cert(k)
        key_path.parent.mkdir(parents=True, exist_ok=True)
        key_path.write_text(json.dumps({**{a: str(v) for a, v in k.items()}, 'cert': crt.hex()}), encoding='utf-8')

    run_env = os.environ.copy()
    if os.environ.get('JAVA_HOME'):
        run_env['PATH'] = str(Path(os.environ['JAVA_HOME']) / 'bin') + os.pathsep + run_env.get('PATH', '')

    with tempfile.TemporaryDirectory(prefix='nxu_installer_build_') as td:
        td = Path(td)
        res_stage = td / 'res'
        shutil.copytree(HERE / 'res', res_stage)
        # Copy official NXUnbound adaptive launcher icons from docs/brand/
        nodpi = res_stage / 'drawable-nodpi'
        nodpi.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / 'docs/brand/android-icon-512.png', nodpi / 'ic_launcher.png')
        shutil.copy2(REPO / 'docs/brand/android-icon-fg.png', nodpi / 'ic_launcher_fg.png')
        shutil.copy2(REPO / 'docs/brand/android-icon-bg.png', nodpi / 'ic_launcher_bg.png')

        compiled_res = td / 'res.zip'
        subprocess.run([str(aapt2), 'compile', '--dir', str(res_stage), '-o', str(compiled_res)], check=True, env=run_env)

        linked_apk = td / 'linked.apk'
        gen_java = td / 'gen'
        gen_java.mkdir()
        subprocess.run([
            str(aapt2), 'link',
            '-I', str(platform_jar),
            '--manifest', str(HERE / 'AndroidManifest.xml'),
            '--version-name', str(version_name),
            '--version-code', str(version_code),
            '--java', str(gen_java),
            '-o', str(linked_apk),
            str(compiled_res),
        ], check=True, env=run_env)

        # Compile installer Java + shared NxPackSafety & NxPackZip64Reader + generated R.java
        sources = sorted((HERE / 'src').rglob('*.java')) + sorted(gen_java.rglob('*.java')) + [
            REPO / 'nxnative/dm/android/java/org/nx2a/NxPackSafety.java',
            REPO / 'nxnative/dm/android/java/org/nx2a/NxPackZip64Reader.java',
        ]
        classes_dir = td / 'classes'
        dex_dir = td / 'dex'
        classes_dir.mkdir()
        dex_dir.mkdir()
        r_jc = subprocess.run(
            [javac, '-source', '8', '-target', '8', '-encoding', 'UTF-8', '-Xlint:-options',
             '-classpath', str(platform_jar), '-d', str(classes_dir), *[str(s) for s in sources]],
            capture_output=True, encoding='utf-8', errors='replace', env=run_env,
        )
        if r_jc.returncode != 0:
            raise SystemExit(f'javac failed:\n{r_jc.stderr or r_jc.stdout}')
        r_d8 = subprocess.run(
            [str(d8), '--min-api', '29', '--lib', str(platform_jar), '--output', str(dex_dir),
             *[str(c) for c in sorted(classes_dir.rglob('*.class'))]],
            capture_output=True, encoding='utf-8', errors='replace', env=run_env,
        )
        if r_d8.returncode != 0:
            raise SystemExit(f'd8 failed:\n{r_d8.stderr or r_d8.stdout}')

        # Repack aapt2-linked entries (uncompressed, 4-byte aligned) + classes.dex and sign v2
        entries = []
        with zipfile.ZipFile(linked_apk, 'r') as zf:
            for info in zf.infolist():
                entries.append((info.filename, zf.read(info), 4))
        entries.append(('classes.dex', dex_dir / 'classes.dex', 4))
        total = apksign.write_signed_apk_stream(out_apk, entries, k, crt)

    # Verify with official Google apksigner if present
    if apksigner.is_file():
        r_v = subprocess.run([str(apksigner), 'verify', '--verbose', str(out_apk)],
                             capture_output=True, encoding='utf-8', errors='replace', env=run_env)
        if r_v.returncode != 0:
            raise SystemExit(f'apksigner verify failed:\n{r_v.stderr or r_v.stdout}')

    signer_sha = hashlib.sha256(crt).hexdigest()
    print(f'{out_apk}: {total:,} bytes, signer SHA-256 {signer_sha[:16]}...')
    return out_apk, signer_sha


def main():
    def_name, def_code = _default_version()
    ap = argparse.ArgumentParser(description='Build NXUnbound Installer standalone Android APK.')
    ap.add_argument('-o', '--out', default=str(REPO / f'dist/NXUnboundInstaller-v{def_name}.apk'))
    ap.add_argument('--key', default='', help='signing key JSON path')
    ap.add_argument('--version-name', default=def_name)
    ap.add_argument('--version-code', type=int, default=def_code)
    args = ap.parse_args()
    build_installer(args.out, args.key or None, args.version_name, args.version_code)


if __name__ == '__main__':
    main()

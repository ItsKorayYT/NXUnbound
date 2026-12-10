# SPDX-License-Identifier: GPL-3.0-only
# Build the NXUnbound desktop bundle: dist/nxunbound/ with nxunbound.exe (the app, and the Python runtime the pipeline runs engine tools with),
# the committed nxnative/ tree beside it, documentation, and GPL-3.0-only + upstream MIT + third-party license materials.
# Also creates dist/nxunbound-<version>-source.tar.gz (Corresponding Source via git archive) and dist/nxunbound-<version>-<os>-<cpu>-deps.txt
# (exact Python package versions) to satisfy GPLv3 Section 6 / LGPLv3 Section 4.
#   python packaging/build_bundle.py                 (full binary bundle + source tarball + deps manifest)
#   python packaging/build_bundle.py --source-only   (Corresponding Source tarball + license check only)
import argparse, importlib.metadata, os, platform, shutil, ssl, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST, WORK = ROOT / 'dist', ROOT / 'build/pyinstaller'
APP = DIST / 'nxunbound'
APPLE_TRANSLATOR = 'nxnative/dm/gfx/tools/dmsh_xlate_bin/'
PLATFORM = {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, 'linux') + '-' + ('arm64' if platform.machine().lower() in ('arm64', 'aarch64') else 'x64')
THIRD_PARTY_SOURCE_TAG = 'third-party-sources-20260825'
THIRD_PARTY_SOURCE_RELEASE_URL = f'https://github.com/ItsKorayYT/NXUnbound/releases/tag/{THIRD_PARTY_SOURCE_TAG}'
THIRD_PARTY_SOURCE_ARCHIVES = {
    'windows-x64': (
        f'nxunbound-{THIRD_PARTY_SOURCE_TAG}-windows-x64.zip',
        '210b43bde9a66b5bc93925cd9ba8319686f36b26ab4570a4e765475866057c11',
    ),
    'linux-x64': (
        f'nxunbound-{THIRD_PARTY_SOURCE_TAG}-linux-x64.zip',
        '9636bf4d73a7d771324d74254a5314e2c8ddbcfe51be90c3e2951f2ae3006d7b',
    ),
}
FORBIDDEN_RUNTIME_MARKERS = ('codex-runtimes', 'codex-primary-runtime', 'codex-rejected-cas')
REQUIRED_LICENSE_FILES = (
    'LICENSE',
    'UPSTREAM_MIT_LICENSE',
    'THIRD_PARTY_NOTICES.md',
    'CORRESPONDING_SOURCE.txt',
    'BUILD_PYTHON_DEPS.txt',
    'nxnative/LICENSE',
)


def git_out(*args, env=None):
    return subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True, encoding='utf-8',
                          check=True, env=env).stdout


def tracked(tree, prefix):
    return [p for p in git_out('ls-tree', '-r', '--name-only', '-z', tree, '--', prefix).split('\0') if p]


def source_tree(from_worktree):
    if not from_worktree:
        if git_out('status', '--porcelain', '--untracked-files=no').strip():
            sys.exit('Build from a clean checkout or use --from-worktree for a local candidate.')
        return git_out('rev-parse', 'HEAD^{tree}').strip()
    with tempfile.TemporaryDirectory() as directory:
        index = Path(directory) / 'index'
        original_index = Path(git_out('rev-parse', '--path-format=absolute', '--git-path', 'index').strip())
        env = dict(os.environ, GIT_INDEX_FILE=str(index))
        shutil.copy2(original_index, index)
        git_out('add', '-u', '--', '.', env=env)
        return git_out('write-tree', env=env).strip()


def copy_dependency_licenses(app_dir):
    license_dir = app_dir / 'licenses'
    license_dir.mkdir(exist_ok=True)
    shutil.copy2(ROOT / 'packaging/Qt-LGPL-3.0.txt', license_dir / 'Qt-LGPL-3.0.txt')
    if sys.platform == 'win32':
        for name in ('WINDOWS_NATIVE_NOTICES.txt', 'QT_WINDOWS_NOTICES.txt'):
            shutil.copy2(ROOT / 'packaging' / name, license_dir / name)
    elif sys.platform.startswith('linux'):
        for name in ('LINUX_NATIVE_NOTICES.txt', 'QT_LINUX_NOTICES.txt', 'APPIMAGE_RUNTIME_LICENSE.txt'):
            shutil.copy2(ROOT / 'packaging' / name, license_dir / name)
    (license_dir / 'PySide6-Shiboken6-LGPL-3.0-NOTICE.txt').write_text(
        'Qt for Python (PySide6_Essentials and shiboken6) and Qt 6\n'
        '========================================================\n\n'
        'This bundle uses Qt for Python (PySide6_Essentials, shiboken6) and Qt 6\n'
        'under the GNU Lesser General Public License v3.0 only (LGPL-3.0-only).\n'
        'See Qt-LGPL-3.0.txt in this directory for the full license text and\n'
        'QT_WINDOWS_NOTICES.txt / QT_LINUX_NOTICES.txt for Qt third-party attributions.\n\n'
        'You may modify or replace Qt, PySide6, and shiboken6, debug those\n'
        'modifications, and run NXUnbound with your build from source (`python -m gui`)\n'
        'or rebuild the portable bundle / AppImage with your modified wheels.\n',
        encoding='utf-8',
    )
    prefix = Path(sys.base_prefix)
    python_version = f'{sys.version_info.major}.{sys.version_info.minor}'
    runtime_licenses = (prefix / 'LICENSE.txt', prefix / 'LICENSE',
                        prefix / f'lib64/python{python_version}/LICENSE.txt',
                        prefix / f'lib/python{python_version}/LICENSE.txt',
                        prefix / 'share/doc' / f'python{python_version}' / 'copyright')
    for runtime_license in runtime_licenses:
        if runtime_license.is_file():
            shutil.copy2(runtime_license, license_dir / 'CPython-LICENSE.txt')
            break
    else:
        sys.exit('Missing CPython license in the Python installation.')
    seen = set()
    for dist in importlib.metadata.distributions():
        key = (dist.metadata.get('Name'), dist.version)
        if key in seen:
            continue
        seen.add(key)
        for entry in dist.files or ():
            parts = entry.parts
            if '.dist-info' not in parts[0] or not (parts[1:2] == ('licenses',) or entry.name.upper().startswith(('LICENSE', 'COPYING', 'NOTICE'))):
                continue
            target = license_dir.joinpath(*parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dist.locate_file(entry), target)


def python_deps_manifest():
    rows = sorted({
        f'{d.metadata["Name"]}=={d.version}'
        for d in importlib.metadata.distributions()
        if d.metadata.get('Name')
    })
    return '\n'.join(rows) + '\n'


def corresponding_source_text(ver, commit, source_name, tree=None, *, third_party_tag=THIRD_PARTY_SOURCE_TAG):
    tree_line = f'Source tree:     {tree}\n' if tree else ''
    commit_label = 'Base Git commit' if tree else 'Git commit'
    if third_party_tag and third_party_tag != 'self':
        win_name, win_sha = THIRD_PARTY_SOURCE_ARCHIVES['windows-x64']
        lin_name, lin_sha = THIRD_PARTY_SOURCE_ARCHIVES['linux-x64']
        if third_party_tag != THIRD_PARTY_SOURCE_TAG:
            win_name = f'nxunbound-{third_party_tag}-windows-x64.zip'
            lin_name = f'nxunbound-{third_party_tag}-linux-x64.zip'
            win_sha = lin_sha = ''
        tp_url = f'https://github.com/ItsKorayYT/NXUnbound/releases/tag/{third_party_tag}'
        win_line = f'    - {win_name}' + (f' (SHA-256: {win_sha})' if win_sha else '')
        lin_line = f'    - {lin_name}' + (f' (SHA-256: {lin_sha})' if lin_sha else '')
        third_party_block = (
            f'  The NXUnbound source snapshot is {source_name} (attached to this release).\n'
            '  The pinned platform third-party corresponding source archives (CPython 3.12.14,\n'
            '  Qt 6.12.0 / PySide6 6.12.0, PyInstaller, Python packages, and native libraries)\n'
            f'  are permanently hosted at:\n'
            f'    {tp_url}\n'
            f'{win_line}\n'
            f'{lin_line}\n'
            '  Offer the release source archive and the matching platform third-party archive\n'
            '  alongside any binary redistribution.\n'
        )
    else:
        third_party_block = (
            f'  The NXUnbound source snapshot is {source_name}.\n'
            '  Offer this archive and the accompanying platform third-party source archive\n'
            f'  (nxunbound-{ver}-windows-x64-third-party-source.zip or\n'
            f'  nxunbound-{ver}-linux-x64-third-party-source.zip) alongside the binary.\n'
        )
    return (
        'NXUnbound — License and Corresponding Source Notice\n'
        '===================================================\n\n'
        f'Version:         {ver}\n'
        f'{commit_label}: {commit}\n'
        f'{tree_line}'
        f'Source archive:  {source_name}\n\n'
        'License:\n'
        '  NXUnbound (an independent fork of nx2android) and this binary distribution\n'
        '  as a whole are licensed under the GNU General Public License v3.0 only\n'
        '  (GPL-3.0-only); see LICENSE.\n'
        '  Upstream code from shirai91/nx2android and seedds/nxnative retains its\n'
        '  original MIT License notices (UPSTREAM_MIT_LICENSE and nxnative/LICENSE).\n'
        '  All third-party components retain their original licenses as documented\n'
        '  in THIRD_PARTY_NOTICES.md.\n\n'
        'Corresponding Source (GPLv3 Section 6):\n'
        f'{third_party_block}'
        '  You can also rebuild this exact bundle from a clean source checkout:\n'
        '    1. See the build instructions in the Corresponding Source for the pinned Python\n'
        '       runtime. Install the Python packages from BUILD_PYTHON_DEPS.txt.\n'
        '    2. On Windows: `python packaging/build_bootloader.py`\n'
        '    3. Run `python packaging/build_bundle.py`\n'
        '    4. On Linux (AppImage): `python packaging/build_appimage.py`\n\n'
        'Bundled Third-Party Python / LGPLv3 / LGPLv2.1 Libraries:\n'
        '  Exact Python package versions bundled in this build are listed in\n'
        '  BUILD_PYTHON_DEPS.txt and their license texts are collected under licenses/.\n'
        '  PySide6, shiboken6, and Qt 6 use LGPL-3.0-only terms. You may modify or\n'
        '  replace them, debug those modifications, and run NXUnbound with your build\n'
        '  using `python -m gui` from the source archive, or rebuild the portable\n'
        '  bundle / AppImage using your modified wheels.\n'
        '  On Linux, the AppImage type2-runtime statically links libfuse3 (LGPL-2.1-only);\n'
        '  you may extract the payload (`--appimage-extract`) and run it directly or\n'
        '  repack it with a modified runtime (`appimagetool --runtime-file`).\n'
        '  The Windows build uses the system Microsoft Visual C++ v14 runtime.\n'
        '  See THIRD_PARTY_NOTICES.md for the separate library source archive.\n'
    )


def build_source_archive(ver, tree='HEAD'):
    DIST.mkdir(parents=True, exist_ok=True)
    src_name = f'nxunbound-{ver}-source.tar.gz'
    src_path = DIST / src_name
    src_path.unlink(missing_ok=True)
    subprocess.run(
        ['git', '-C', str(ROOT), 'archive', '--format=tar.gz', f'--prefix=nxunbound-{ver}-source/', '-o', str(src_path), tree],
        check=True,
    )
    return src_path


def verify_clean_build_runtime(executable=None, base_prefix=None, ssl_file=None):
    """Refuse to freeze bundles from Codex/AI-agent runtimes or patched ssl.py environments."""
    exe = str(executable or sys.executable)
    base = str(base_prefix or sys.base_prefix)
    ssl_path = Path(ssl_file or ssl.__file__)
    for label, value in (('sys.executable', exe), ('sys.base_prefix', base), ('ssl.__file__', str(ssl_path))):
        low = value.lower()
        for marker in FORBIDDEN_RUNTIME_MARKERS:
            if marker in low:
                raise RuntimeError(f'Refusing to build from non-standard runtime ({label} contains {marker!r}: {value})')
    if ssl_path.is_file():
        ssl_src = ssl_path.read_text(encoding='utf-8', errors='ignore').lower()
        for marker in FORBIDDEN_RUNTIME_MARKERS:
            if marker in ssl_src:
                raise RuntimeError(f'Refusing to build from patched ssl.py ({ssl_path} references {marker!r})')
    ctx = ssl.create_default_context()
    if ctx.verify_mode != ssl.CERT_REQUIRED or not ctx.check_hostname:
        raise RuntimeError('Default SSL context does not enforce certificate and hostname verification')


def verify_frozen_https(exe_path, live_https=False):
    """Verify the frozen executable initializes verified TLS and optionally passes live HTTPS checks."""
    probe_lines = [
        'import json, os, socket, ssl, sys, urllib.request',
        'ctx = ssl.create_default_context()',
        'assert ctx.verify_mode == ssl.CERT_REQUIRED, f"unexpected verify_mode={ctx.verify_mode!r}"',
        'assert ctx.check_hostname is True, f"unexpected check_hostname={ctx.check_hostname!r}"',
    ]
    if live_https:
        probe_lines.extend([
            'hdrs = {"User-Agent": "NXUnbound-Packaging-Check/1.0"}',
            'tok = os.environ.get("GITHUB_TOKEN", "").strip()',
            'if tok: hdrs["Authorization"] = f"Bearer {tok}"',
            'req = urllib.request.Request("https://api.github.com/repos/ItsKorayYT/NXUnbound", headers=hdrs)',
            'with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:',
            '    assert resp.status == 200, f"unexpected HTTPS status {resp.status}"',
            'try:',
            '    with socket.create_connection(("api.github.com", 443), timeout=15) as raw:',
            '        with ctx.wrap_socket(raw, server_hostname="invalid.example.test"):',
            '            raise AssertionError("hostname verification did not reject mismatched certificate")',
            'except ssl.SSLCertVerificationError:',
            '    pass',
        ])
    with tempfile.NamedTemporaryFile('w', suffix='.py', encoding='utf-8', delete=False) as tf:
        tf.write('\n'.join(probe_lines) + '\n')
        probe_path = Path(tf.name)
    try:
        res = subprocess.run([str(exe_path), str(probe_path)], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f'Frozen SSL/HTTPS verification failed ({res.returncode}):\n{res.stdout}\n{res.stderr}')
        if live_https:
            upd = subprocess.run([str(exe_path), '-m', 'porter', 'update', 'check', '--channel', 'prerelease', '--json'],
                                 capture_output=True, text=True, check=True)
            import json
            payload = json.loads(upd.stdout)
            if payload.get('error'):
                raise RuntimeError(f'Frozen update checker failed live HTTPS check: {payload["error"]}')
    finally:
        probe_path.unlink(missing_ok=True)


def verify_license_files(app_dir):
    missing = [rel for rel in REQUIRED_LICENSE_FILES if not (app_dir / rel).is_file()]
    if missing:
        sys.exit(f'Bundle is missing required licensing/compliance files: {", ".join(missing)}')


def main(argv=None):
    ap = argparse.ArgumentParser(description='Build NXUnbound binary bundle and GPLv3 Corresponding Source archive.')
    ap.add_argument('--source-only', action='store_true', help='Only generate the git-archive Corresponding Source tarball and verify root license files.')
    ap.add_argument('--from-worktree', action='store_true', help='Snapshot changes to tracked files for a local candidate without editing the Git index.')
    ap.add_argument('--check-live-https', action='store_true', help='Also verify live HTTPS certificate validation and the update checker in the built executable.')
    ap.add_argument('--no-clean', action='store_true', help='Reuse PyInstaller build cache for faster local iterative rebuilds (release builds should stay clean).')
    ap.add_argument('--third-party-source-tag', default=THIRD_PARTY_SOURCE_TAG, help='Shared compliance release tag hosting the pinned third-party source ZIPs (use "self" if attached to this release).')
    args = ap.parse_args(argv)

    for rel in ('LICENSE', 'nxnative/LICENSE', 'THIRD_PARTY_NOTICES.md'):
        if not (ROOT / rel).is_file():
            sys.exit(f'Missing required repository license file: {rel}')

    sys.path.insert(0, str(ROOT))
    from porter import __version__ as pkg_ver
    commit = git_out('rev-parse', 'HEAD').strip()
    short_sha = commit[:8]
    ver = f'v{pkg_ver}' if pkg_ver else (git_out('describe', '--always', '--dirty').strip() or short_sha)
    tree = source_tree(args.from_worktree)
    src_archive = build_source_archive(ver, tree if args.from_worktree else commit)
    if args.source_only:
        print(f'{src_archive} ({src_archive.stat().st_size / 2**20:.1f} MB)')
        return

    verify_clean_build_runtime()
    if os.name == 'nt':   # the prebuilt launcher is flagged by Windows antivirus engines only
        sys.path.insert(0, str(ROOT / 'packaging'))
        import build_bootloader
        if not build_bootloader.is_local():
            sys.exit('PyInstaller has its prebuilt bootloader, which antivirus engines flag: run python packaging/build_bootloader.py first')
    pyi_cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm']
    if not args.no_clean:
        pyi_cmd.append('--clean')
    pyi_cmd += ['--distpath', str(DIST), '--workpath', str(WORK), str(ROOT / 'packaging/nx2android.spec')]
    subprocess.run(pyi_cmd, cwd=ROOT, check=True)
    live_https = args.check_live_https or os.environ.get('NXUNBOUND_CHECK_LIVE_HTTPS') == '1'
    package_frozen(ver, commit, tree, src_archive, args.from_worktree, live_https=live_https, third_party_tag=args.third_party_source_tag)
    if not args.no_clean:
        shutil.rmtree(WORK, ignore_errors=True)


def package_frozen(ver, commit, tree, src_archive, from_worktree, live_https=False, *, third_party_tag=THIRD_PARTY_SOURCE_TAG):
    short_sha = commit[:8]
    files = [path for path in tracked(tree, 'nxnative') if not path.startswith(APPLE_TRANSLATOR)]
    for f in files:
        d = APP / f
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / f, d)
    for src, dst in (
        ('packaging/INSTALL.md', 'INSTALL.md'),
        ('README.md', 'README.md'),
        ('CHANGELOG.md', 'CHANGELOG.md'),
        ('docs/RELEASE_NOTES.md', 'RELEASE_NOTES.md'),
        ('docs/ADB_FREE_INSTALL.md', 'docs/ADB_FREE_INSTALL.md'),
        ('docs/NXPACK_FORMAT.md', 'docs/NXPACK_FORMAT.md'),
        ('docs/ARCHITECTURE.md', 'docs/ARCHITECTURE.md'),
        ('docs/ARCHITECTURE_SUMMARY.md', 'docs/ARCHITECTURE_SUMMARY.md'),
        ('docs/BRAND_GUIDE.md', 'docs/BRAND_GUIDE.md'),
        ('docs/COMPATIBILITY_MATRIX.md', 'docs/COMPATIBILITY_MATRIX.md'),
        ('docs/TESTED_DEVICES.md', 'docs/TESTED_DEVICES.md'),
        ('docs/DEVELOPMENT_GUIDE.md', 'docs/DEVELOPMENT_GUIDE.md'),
        ('docs/MALI_DEVELOPMENT.md', 'docs/MALI_DEVELOPMENT.md'),
        ('docs/UPSTREAM_SYNC.md', 'docs/UPSTREAM_SYNC.md'),
        ('data/nxunbound_compat.json', 'data/nxunbound_compat.json'),
        ('LICENSE', 'LICENSE'),
        ('nxnative/LICENSE', 'UPSTREAM_MIT_LICENSE'),
        ('THIRD_PARTY_NOTICES.md', 'THIRD_PARTY_NOTICES.md'),
    ):
        (APP / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / src, APP / dst)
    for asset_dir in ('docs/images', 'docs/brand', 'docs/screenshots'):
        for f in tracked(tree, asset_dir):
            (APP / f).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / f, APP / f)
    # Bundle the companion Android Installer APK beside the desktop app when built so Wi-Fi/USB install works offline.
    for cand in (DIST / f'NXUnboundInstaller-{ver}.apk', DIST / 'NXUnboundInstaller.apk'):
        if cand.is_file():
            shutil.copy2(cand, APP / f'NXUnboundInstaller-{ver}.apk')
            break
    (APP / 'VERSION').write_text(f'{ver} ({short_sha})\n', encoding='utf-8')
    deps_txt = python_deps_manifest()
    (APP / 'BUILD_PYTHON_DEPS.txt').write_text(deps_txt, encoding='utf-8')
    deps_out = DIST / f'nxunbound-{ver}-{PLATFORM}-deps.txt'
    deps_out.write_text(deps_txt, encoding='utf-8')
    copy_dependency_licenses(APP)
    (APP / 'CORRESPONDING_SOURCE.txt').write_text(
        corresponding_source_text(ver, commit, src_archive.name, tree if from_worktree else None, third_party_tag=third_party_tag),
        encoding='utf-8',
    )
    verify_license_files(APP)
    if not (APP / 'nxnative/dm/android/apk/bootstrap.dex').is_file():
        sys.exit('Missing nxnative/dm/android/apk/bootstrap.dex in staged bundle')
    exe_name = 'nxunbound.exe' if sys.platform == 'win32' else 'nxunbound'
    if (APP / exe_name).is_file():
        # Exercise the same frozen CLI entry point the GUI uses from the staging directory.
        subprocess.run([str(APP / exe_name), '-m', 'porter', 'profiles', '--json'], cwd=DIST,
                       stdout=subprocess.DEVNULL, check=True)
        verify_frozen_https(APP / exe_name, live_https=live_https)
    z = DIST / f'nxunbound-{ver}-{PLATFORM}.zip'
    z.unlink(missing_ok=True)
    if sys.platform == 'darwin':
        subprocess.run(['ditto', '-c', '-k', '--keepParent', str(APP), str(z)], check=True)
    else:
        shutil.make_archive(str(z.with_suffix('')), 'zip', DIST, 'nxunbound')
    print(f'{APP} ({len(files)} nxnative files)\n{z} ({z.stat().st_size / 2**20:.0f} MB)\n{src_archive} ({src_archive.stat().st_size / 2**20:.1f} MB)\n{deps_out}')


if __name__ == '__main__':
    main()

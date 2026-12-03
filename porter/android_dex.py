# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 NXUnbound contributors
"""Reproducible compiler and cache for the shared Android Bootstrap/GameActivity DEX."""
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from porter import paths, toolchain
from porter.paths import DM

PREBUILT_DEX = DM / 'android/apk/bootstrap.dex'
JAVA_DIR = DM / 'android/java/org/nx2a'


def _java_sources():
    return sorted(JAVA_DIR.glob('*.java'))


def source_fingerprint():
    """Return deterministic SHA-256 fingerprint of all committed org.nx2a Java sources."""
    h = hashlib.sha256()
    for p in _java_sources():
        h.update(p.name.encode('utf-8') + b'\0')
        h.update(p.read_bytes().replace(b'\r\n', b'\n'))
        h.update(b'\0')
    return h.hexdigest()


def _find_javac_and_sdk():
    javac = shutil.which('javac')
    if not javac and os.environ.get('JAVA_HOME'):
        cand = Path(os.environ['JAVA_HOME']) / 'bin' / ('javac.exe' if os.name == 'nt' else 'javac')
        if cand.is_file():
            javac = str(cand)
    roots = list(toolchain._sdk_roots())
    # Also check sibling .android-sdk for local developer checkouts
    local_sdk = paths.REPO.parent / '.android-sdk'
    if local_sdk.is_dir() and local_sdk not in roots:
        roots.append(local_sdk)
    platforms = [p for root in roots for p in (root / 'platforms').glob('android-*/android.jar')]
    d8s = [p for root in roots for p in (root / 'build-tools').glob('*/d8' + ('.bat' if os.name == 'nt' else ''))]
    if not javac or not platforms or not d8s:
        return None, None, None
    def ver(p):
        return tuple(int(x) for x in re.findall(r'\d+', p.parent.name))
    return javac, max(platforms, key=ver), max(d8s, key=ver)


def compile_dex(out_dex, *, log_path=None, env=None):
    """Compile all org.nx2a Java sources into a single min-api 29 classes.dex."""
    javac, platform_jar, d8 = _find_javac_and_sdk()
    if not javac:
        raise RuntimeError('Compiling bootstrap.dex requires javac and an Android SDK (android.jar + d8).')
    sources = _java_sources()
    if not sources:
        raise RuntimeError(f'No Java sources found in {JAVA_DIR}')
    out_dex = Path(out_dex)
    out_dex.parent.mkdir(parents=True, exist_ok=True)
    run_env = dict(os.environ if env is None else env)
    if os.environ.get('JAVA_HOME'):
        run_env.setdefault('JAVA_HOME', os.environ['JAVA_HOME'])

    with tempfile.TemporaryDirectory(prefix='nxu_dex_') as td:
        td = Path(td)
        classes_dir = td / 'classes'
        dex_dir = td / 'dex'
        classes_dir.mkdir()
        dex_dir.mkdir()
        r1 = subprocess.run(
            [javac, '-source', '8', '-target', '8', '-encoding', 'UTF-8', '-Xlint:-options', '-classpath', str(platform_jar),
             '-d', str(classes_dir), *[str(s) for s in sources]],
            capture_output=True, encoding='utf-8', errors='replace', env=run_env,
        )
        if r1.returncode != 0:
            if log_path:
                Path(log_path).write_text(r1.stdout + '\n' + r1.stderr, encoding='utf-8')
            raise RuntimeError(f'javac failed:\n{r1.stderr or r1.stdout}')
        class_files = sorted(classes_dir.rglob('*.class'))
        r2 = subprocess.run(
            [str(d8), '--min-api', '29', '--lib', str(platform_jar), '--output', str(dex_dir),
             *[str(c) for c in class_files]],
            capture_output=True, encoding='utf-8', errors='replace', env=run_env,
        )
        if r2.returncode != 0:
            if log_path:
                Path(log_path).write_text(r2.stdout + '\n' + r2.stderr, encoding='utf-8')
            raise RuntimeError(f'd8 failed:\n{r2.stderr or r2.stdout}')
        built = dex_dir / 'classes.dex'
        if not built.is_file():
            raise RuntimeError('d8 succeeded without producing classes.dex')
        tmp = out_dex.with_name(out_dex.name + '.partial')
        shutil.copy2(built, tmp)
        tmp.replace(out_dex)
    return out_dex


def ensure_bootstrap_dex(force_rebuild=False, log_path=None):
    """Return path to an up-to-date bootstrap.dex (compiles if SDK is present, else uses prebuilt)."""
    fp = source_fingerprint()
    cache_dir = paths.user_dir() / 'tools'
    cached_dex = cache_dir / 'bootstrap.dex'
    cached_key = cache_dir / 'bootstrap.dex.key'
    prebuilt_key = PREBUILT_DEX.with_suffix('.dex.sha256')

    if not force_rebuild and PREBUILT_DEX.is_file() and prebuilt_key.is_file():
        if prebuilt_key.read_text(encoding='utf-8').strip() == fp:
            return PREBUILT_DEX

    if not force_rebuild and cached_dex.is_file() and cached_key.is_file():
        if cached_key.read_text(encoding='utf-8').strip() == fp:
            return cached_dex

    javac, _, _ = _find_javac_and_sdk()
    if javac:
        compile_dex(cached_dex, log_path=log_path)
        cached_key.write_text(fp + '\n', encoding='utf-8')
        return cached_dex

    if PREBUILT_DEX.is_file():
        return PREBUILT_DEX
    raise RuntimeError('Bootstrap DEX is missing and Android SDK/javac was not found.')


def update_prebuilt_dex():
    """Rebuild nxnative/dm/android/apk/bootstrap.dex + .sha256 marker from committed Java sources."""
    fp = source_fingerprint()
    compile_dex(PREBUILT_DEX)
    PREBUILT_DEX.with_suffix('.dex.sha256').write_text(fp + '\n', encoding='utf-8')
    return PREBUILT_DEX, fp

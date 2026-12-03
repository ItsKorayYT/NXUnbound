# SPDX-License-Identifier: GPL-3.0-only
# Copyright (c) 2026 NXUnbound contributors
"""NXPack (.nxpack) streaming archive builder, inspector, verifier, and standalone APK preflight.

Format v1 layout (ZIP / ZIP64 container, ZIP_STORED everywhere for bounded-RAM streaming,
zero recompression overhead on multi-GB game assets, and zero decompression-bomb risk):
  0. header.json    — Instant preview metadata (format, package, title, version, signer SHA-256,
                      APK SHA-256/size, data totals, install_id). Read in <5 ms over content:// URIs.
  1. artwork.png    — Optional 256x256 PNG game icon for the Android Installer UI.
  2. app.apk        — Signed game APK (streamed directly to Android PackageInstaller).
  3..N-1. data/...  — Complete generated game data (mods/, RomFS/, aoc/, sysdata/, shaders.dmsv,
                      env.txt, settings.txt, nx2a-data.json, fonts/fpslock). Single-pass streamed.
  N. manifest.json  — Complete per-file integrity manifest (path, size, sha256) bound to header_sha256.
"""
import hashlib
import json
import os
import posixpath
import re
import struct
import sys
import time
import zipfile
from pathlib import Path

from porter import __version__, datapack
from porter.paths import DM

FORMAT_NAME = 'nxunbound-nxpack'
FORMAT_VERSION = 1
MIN_RUNTIME_VERSION = '0.6.0'
EXT = '.nxpack'
STREAM_CHUNK = 1 << 20   # 1 MiB bounded streaming buffer

PACKAGE_FORMATS = ('nxpack', 'standalone', 'standard')

# Empirical Android APK safety limit (verified against apksigner + Android PackageManager;
# standard 32-bit ZIP EOCD ceiling is 4 GiB, while signed 32-bit offsets in Android
# AssetManager / PackageInstaller paths cap safe universal standalone APKs below 2 GiB).
STANDALONE_APK_MAX_BYTES = 1_900_000_000   # ~1.77 GiB safe universal ceiling
STANDALONE_APK_MAX_ENTRIES = 60_000
STANDALONE_ZIP_OVERHEAD_PER_FILE = 128
STANDALONE_BASE_APK_OVERHEAD = 16 << 20    # host .so + dex + overlay + signing block

ALLOWED_DATA_FILES = frozenset({
    datapack.MANIFEST,
    'env.txt',
    'settings.txt',
    'shaders.dmsv',
    'fpslock.tsv',
    'nintendo_ext.ttf',
    'standard.ttf',
})
ALLOWED_DATA_DIRS = frozenset(datapack.OWNED)   # mods, RomFS, aoc, sysdata
ALLOWED_TOP_ENTRIES = frozenset({'header.json', 'artwork.png', 'app.apk', 'manifest.json'})

FORBIDDEN_EXTS = ('.nsp', '.nsz', '.xci', '.xcz', '.nca', '.keys', '.keystore', '.jks', '.p12', '.pem')
FORBIDDEN_NAMES = frozenset({'prod.keys', 'title.keys', 'signing-key.json', 'probe-signing-key.json'})
MAX_REL_PATH_BYTES = 512
MAX_HEADER_BYTES = 64 * 1024
MAX_ARTWORK_BYTES = 8 * 1024 * 1024
MAX_MANIFEST_BYTES = 64 * 1024 * 1024
MAX_APK_BYTES = 256 * 1024 * 1024
MAX_DATA_FILES = 250_000
MAX_TOTAL_DATA_BYTES = 128 * (1 << 30)   # 128 GiB hard sanity cap


class NxPackError(ValueError):
    """Raised when an NXPack or standalone package fails validation or preflight."""


def _sha256_file(path, chunk_size=STREAM_CHUNK):
    h = hashlib.sha256()
    size = 0
    with open(path, 'rb') as f:
        while chunk := f.read(chunk_size):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def read_apk_signer_sha256(apk_path):
    """Return the lowercase hex SHA-256 of the APK Signature Scheme v2 signing certificate."""
    apk_dir = str(DM / 'android/apk')
    if apk_dir not in sys.path:
        sys.path.insert(0, apk_dir)
    import apksign
    return apksign.extract_v2_cert_sha256(apk_path)


def validate_rel_path(rel):
    """Validate a forward-slash relative archive path against traversal, absolute paths, and secrets."""
    if not isinstance(rel, str) or not rel:
        raise NxPackError('Empty archive path')
    if '\x00' in rel or '\\' in rel or rel.startswith('/') or rel.endswith('/'):
        raise NxPackError(f'Unsafe archive path: {rel!r}')
    if len(rel.encode('utf-8')) > MAX_REL_PATH_BYTES:
        raise NxPackError(f'Archive path exceeds {MAX_REL_PATH_BYTES} bytes: {rel!r}')
    if any(ord(c) < 32 for c in rel):
        raise NxPackError(f'Control character in archive path: {rel!r}')
    parts = rel.split('/')
    for part in parts:
        if part in ('', '.', '..'):
            raise NxPackError(f'Path traversal segment in archive path: {rel!r}')
    norm = posixpath.normpath(rel)
    if norm != rel:
        raise NxPackError(f'Non-canonical archive path: {rel!r}')
    low_name = parts[-1].lower()
    if low_name in FORBIDDEN_NAMES or low_name.endswith('-signing-key.json'):
        raise NxPackError(f'Forbidden key/credential file in archive: {rel!r}')
    if any(low_name.endswith(ext) for ext in FORBIDDEN_EXTS):
        raise NxPackError(f'Forbidden dump/key file in archive: {rel!r}')
    if parts[0].lower() in ('save', 'saves'):
        raise NxPackError(f'Personal save data is forbidden in archive: {rel!r}')
    return rel


def validate_data_rel_path(rel):
    """Validate a relative path inside the data/ tree of an NXPack or standalone bundle."""
    rel = validate_rel_path(rel)
    parts = rel.split('/')
    top = parts[0]
    if len(parts) == 1:
        if top not in ALLOWED_DATA_FILES:
            raise NxPackError(f'Disallowed top-level data file: {rel!r}')
    else:
        if top not in ALLOWED_DATA_DIRS:
            raise NxPackError(f'Disallowed top-level data directory: {rel!r}')
        if any(p.lower() in ('save', 'saves') for p in parts[:2]):
            raise NxPackError(f'Personal save directory is forbidden in data pack: {rel!r}')
    return rel


def _is_zip_symlink(info):
    # Unix external file attributes occupy the upper 16 bits; S_IFLNK = 0o120000
    mode = (info.external_attr >> 16) & 0o170000
    return mode == 0o120000


def _scan_data_dir(data_dir):
    """Walk a generated data pack directory, validate every entry, and return (manifest, entries, total_bytes)."""
    data_dir = Path(data_dir)
    if not data_dir.is_dir():
        raise NxPackError(f'Data pack folder does not exist: {data_dir}')
    man = datapack.read_manifest(data_dir)
    if not man:
        raise NxPackError(f'Not a valid data pack (missing {datapack.MANIFEST}): {data_dir}')
    env_path = data_dir / 'env.txt'
    if not env_path.is_file():
        raise NxPackError(f'Data pack is missing env.txt: {data_dir}')
    env_text = env_path.read_text(encoding='utf-8')
    if re.search(r'^\s*DM_SAVE\s*=', env_text, re.M):
        raise NxPackError('Save protection blocks DM_SAVE overrides in generated packages.')
    entries = []
    total_bytes = 0
    for root, dirs, files in os.walk(data_dir):
        dirs.sort()
        for dname in list(dirs):
            dp = Path(root) / dname
            if dp.is_symlink():
                raise NxPackError(f'Symlink directory is forbidden in data pack: {dp}')
        for fname in sorted(files):
            fp = Path(root) / fname
            if fp.is_symlink():
                raise NxPackError(f'Symlink file is forbidden in data pack: {fp}')
            rel = fp.relative_to(data_dir).as_posix()
            validate_data_rel_path(rel)
            sz = fp.stat().st_size
            entries.append((rel, fp, sz))
            total_bytes += sz
    if not any(rel == 'mods/main' or (rel.startswith('mods/') and rel.endswith('.patched.bin')) for rel, _, _ in entries):
        raise NxPackError(f'Data pack is missing required rewritten module in mods/ (*.patched.bin): {data_dir}')
    if len(entries) > MAX_DATA_FILES:
        raise NxPackError(f'Data pack file count ({len(entries):,}) exceeds maximum ({MAX_DATA_FILES:,})')
    if total_bytes > MAX_TOTAL_DATA_BYTES:
        raise NxPackError(f'Data pack size ({total_bytes:,} bytes) exceeds safety limit')
    return man, entries, total_bytes


def estimate_packaging(data_bytes, file_count=0, apk_bytes=0):
    """Return size estimates, Android storage requirements, and standalone APK eligibility for all 3 modes."""
    base_apk = apk_bytes or STANDALONE_BASE_APK_OVERHEAD
    data_bytes = max(0, int(data_bytes))
    file_count = max(0, int(file_count))
    zip_overhead = file_count * STANDALONE_ZIP_OVERHEAD_PER_FILE + (2 << 20)

    nxpack_size = base_apk + data_bytes + zip_overhead
    standalone_size = base_apk + data_bytes + zip_overhead

    standalone_reasons = []
    if standalone_size > STANDALONE_APK_MAX_BYTES:
        standalone_reasons.append(
            f'Estimated standalone APK ({standalone_size / 2**30:.2f} GB) exceeds the safe Android APK limit '
            f'({STANDALONE_APK_MAX_BYTES / 2**30:.2f} GB). Use NXPack (.nxpack) instead.'
        )
    if file_count + 64 > STANDALONE_APK_MAX_ENTRIES:
        standalone_reasons.append(
            f'Estimated APK entry count ({file_count + 64:,}) exceeds the safe ZIP32 APK limit '
            f'({STANDALONE_APK_MAX_ENTRIES:,}). Use NXPack (.nxpack) instead.'
        )

    # Android device free space needed during installation (transfer + staged extraction + headroom)
    headroom = max(256 << 20, data_bytes // 20)
    return {
        'nxpack': {
            'format': 'nxpack',
            'label': 'NXPack (.nxpack)',
            'supported': True,
            'estimated_output_bytes': nxpack_size,
            'device_temp_bytes': nxpack_size + data_bytes + headroom,
            'device_final_bytes': base_apk + data_bytes,
            'adb_required': False,
            'installer_required': True,
            'warning': '',
        },
        'standalone': {
            'format': 'standalone',
            'label': 'Standalone APK (.apk)',
            'supported': not standalone_reasons,
            'max_bytes': STANDALONE_APK_MAX_BYTES,
            'max_entries': STANDALONE_APK_MAX_ENTRIES,
            'estimated_output_bytes': standalone_size,
            'device_temp_bytes': standalone_size + data_bytes + headroom,
            'device_final_bytes': standalone_size + data_bytes,
            'adb_required': False,
            'installer_required': False,
            'warning': ' '.join(standalone_reasons),
        },
        'standard': {
            'format': 'standard',
            'label': 'Standard (APK + Data)',
            'supported': True,
            'estimated_output_bytes': base_apk + data_bytes,
            'device_temp_bytes': base_apk + data_bytes + headroom,
            'device_final_bytes': base_apk + data_bytes,
            'adb_required': True,
            'installer_required': False,
            'warning': '',
        },
    }


def preflight_standalone_apk(data_dir, apk_base_bytes=STANDALONE_BASE_APK_OVERHEAD, *, max_bytes=STANDALONE_APK_MAX_BYTES):
    """Validate that a data pack fits safely inside a Standalone APK before building."""
    man, entries, total_bytes = _scan_data_dir(data_dir)
    est = apk_base_bytes + total_bytes + len(entries) * STANDALONE_ZIP_OVERHEAD_PER_FILE + (2 << 20)
    if est > max_bytes:
        raise NxPackError(
            f'Standalone APK is unsupported for {man.get("name", man.get("package", "this game"))}: '
            f'estimated APK size is {est / 2**30:.2f} GB ({est:,} bytes), which exceeds the verified Android '
            f'standalone APK limit of {max_bytes / 2**30:.2f} GB ({max_bytes:,} bytes). '
            f'Use --package-format nxpack (NXPack) for games this size.'
        )
    if len(entries) + 64 > STANDALONE_APK_MAX_ENTRIES:
        raise NxPackError(
            f'Standalone APK is unsupported: {len(entries):,} data files exceed the safe ZIP32 APK entry limit '
            f'({STANDALONE_APK_MAX_ENTRIES:,}). Use --package-format nxpack (NXPack) instead.'
        )
    return man, entries, total_bytes, est


def build_embedded_manifest(data_dir, *, package, title_id, name, game_version, display_version,
                            version_code, signer_sha256, out_manifest_path, progress=None):
    """Compute streaming SHA-256 manifest for Standalone APK embedded assets without copying game data."""
    man, entries, total_bytes = _scan_data_dir(data_dir)
    if man.get('package') != package:
        raise NxPackError(f'Data pack package {man.get("package")!r} does not match APK package {package!r}')
    file_records = []
    done = 0
    for rel, fp, sz in entries:
        digest, real_sz = _sha256_file(fp)
        if real_sz != sz:
            raise NxPackError(f'File size changed during packaging: {rel}')
        file_records.append({'path': rel, 'size': sz, 'sha256': digest})
        done += sz
        if progress:
            progress(done, total_bytes)
    id_hash = hashlib.sha256()
    id_hash.update(f'{package}|{title_id}|{version_code}|{signer_sha256}|{total_bytes}|{len(file_records)}\n'.encode('utf-8'))
    for rec in file_records:
        id_hash.update(f'{rec["path"]}\t{rec["size"]}\t{rec["sha256"]}\n'.encode('utf-8'))
    install_id = id_hash.hexdigest()[:32]
    payload = {
        'format': 'nxunbound-standalone-embedded',
        'format_version': FORMAT_VERSION,
        'min_runtime_version': MIN_RUNTIME_VERSION,
        'builder_version': __version__,
        'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'install_id': install_id,
        'package': package,
        'title_id': title_id,
        'name': name,
        'game_version': game_version,
        'display_version': display_version,
        'version_code': int(version_code),
        'signer_sha256': signer_sha256,
        'total_files': len(file_records),
        'total_bytes': total_bytes,
        'files': file_records,
    }
    Path(out_manifest_path).write_text(json.dumps(payload, indent=2), encoding='utf-8', newline='\n')
    return payload


def _stream_file_into_zip(zf, arcname, src_path, force_zip64=False, progress_cb=None):
    """Stream src_path into an open ZipFile as ZIP_STORED in 1 MiB chunks, returning (sha256, size)."""
    h = hashlib.sha256()
    size = 0
    zi = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_STORED
    zi.external_attr = 0o100644 << 16
    with open(src_path, 'rb') as sf, zf.open(zi, 'w', force_zip64=force_zip64) as df:
        while chunk := sf.read(STREAM_CHUNK):
            df.write(chunk)
            h.update(chunk)
            size += len(chunk)
            if progress_cb:
                progress_cb(len(chunk))
    return h.hexdigest(), size


def create_nxpack(out_path, *, apk_path, data_dir, version_code, artwork_path=None, progress=None):
    """Build a single-pass streaming, ZIP64-capable .nxpack archive.

    Streams all data files directly from data_dir into out_path (using 1 MiB bounded memory)
    and computes per-file SHA-256 digests on the fly for the trailing manifest.json.
    """
    out_path = Path(out_path)
    apk_path = Path(apk_path)
    data_dir = Path(data_dir)
    if not apk_path.is_file():
        raise NxPackError(f'APK does not exist: {apk_path}')
    man, entries, total_data_bytes = _scan_data_dir(data_dir)
    signer_sha256 = read_apk_signer_sha256(apk_path)
    apk_sha256, apk_size = _sha256_file(apk_path)
    if apk_size > MAX_APK_BYTES:
        raise NxPackError(f'APK size ({apk_size:,} bytes) exceeds NXPack embedded APK limit ({MAX_APK_BYTES:,} bytes)')

    artwork_bytes = None
    artwork_sha256 = ''
    if artwork_path and Path(artwork_path).is_file():
        artwork_bytes = Path(artwork_path).read_bytes()
        if len(artwork_bytes) > MAX_ARTWORK_BYTES:
            raise NxPackError(f'Artwork exceeds {MAX_ARTWORK_BYTES:,} bytes')
        artwork_sha256 = hashlib.sha256(artwork_bytes).hexdigest()

    # Deterministic install_id from package + version + APK + data inventory
    inv_hash = hashlib.sha256()
    inv_hash.update(f'{man["package"]}|{man["title_id"]}|{man["version"]}|{version_code}|{signer_sha256}|{apk_sha256}\n'.encode('utf-8'))
    for rel, _, sz in entries:
        inv_hash.update(f'{rel}\t{sz}\n'.encode('utf-8'))
    install_id = inv_hash.hexdigest()[:32]

    env_text = (data_dir / 'env.txt').read_text(encoding='utf-8')
    compressed_romfs = 'DM_ROMFS_ZSTD=1' in env_text.split()

    header = {
        'format': FORMAT_NAME,
        'format_version': FORMAT_VERSION,
        'min_runtime_version': MIN_RUNTIME_VERSION,
        'builder_version': __version__,
        'created_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'install_id': install_id,
        'package': man['package'],
        'title_id': man['title_id'],
        'name': man['name'],
        'game_version': man['version'],
        'display_version': man.get('display') or man['version'],
        'version_code': int(version_code),
        'signer_sha256': signer_sha256,
        'apk_size': apk_size,
        'apk_sha256': apk_sha256,
        'has_artwork': artwork_bytes is not None,
        'artwork_size': len(artwork_bytes) if artwork_bytes is not None else 0,
        'artwork_sha256': artwork_sha256,
        'total_files': len(entries),
        'total_bytes': total_data_bytes,
        'dlc': man.get('dlc', []),
        'sysdata': man.get('sysdata', []),
        'requires': man.get('requires', []),
        'preset': man.get('preset', ''),
        'compressed_romfs': compressed_romfs,
    }
    header_bytes = (json.dumps(header, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
    header_sha256 = hashlib.sha256(header_bytes).hexdigest()

    total_stream_bytes = apk_size + total_data_bytes
    done_bytes = 0

    def bump(n):
        nonlocal done_bytes
        done_bytes += n
        if progress:
            progress(done_bytes, total_stream_bytes)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_name(out_path.name + '.partial')
    tmp_path.unlink(missing_ok=True)

    # Enable ZIP64 per-entry whenever the archive or an entry can cross 4 GiB
    archive_needs_zip64 = (total_stream_bytes + len(entries) * 256 + (32 << 20)) >= 0xFFFFFFFF

    file_records = []
    try:
        with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
            def write_bytes(name, payload):
                zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
                zi.compress_type = zipfile.ZIP_STORED
                zi.external_attr = 0o100644 << 16
                zf.writestr(zi, payload)

            # Entry 0: header.json (instant preview)
            write_bytes('header.json', header_bytes)
            # Entry 1: artwork.png (optional instant preview)
            if artwork_bytes is not None:
                write_bytes('artwork.png', artwork_bytes)
            # Entry 2: app.apk (streamed directly to PackageInstaller)
            got_apk_sha, got_apk_sz = _stream_file_into_zip(
                zf, 'app.apk', apk_path, force_zip64=archive_needs_zip64, progress_cb=bump
            )
            if got_apk_sha != apk_sha256 or got_apk_sz != apk_size:
                raise NxPackError('APK changed while writing NXPack')
            # Entries 3..N-1: data/... (single-pass streamed with on-the-fly SHA-256)
            for rel, fp, sz in entries:
                force64 = archive_needs_zip64 or sz >= 0xFFFFFFFF
                digest, real_sz = _stream_file_into_zip(
                    zf, f'data/{rel}', fp, force_zip64=force64, progress_cb=bump
                )
                if real_sz != sz:
                    raise NxPackError(f'Data file changed while writing NXPack: {rel}')
                file_records.append({'path': rel, 'size': sz, 'sha256': digest})
            # Entry N: manifest.json (complete per-file integrity table bound to header_sha256)
            manifest = {
                'format': FORMAT_NAME,
                'format_version': FORMAT_VERSION,
                'install_id': install_id,
                'package': man['package'],
                'title_id': man['title_id'],
                'version_code': int(version_code),
                'signer_sha256': signer_sha256,
                'header_sha256': header_sha256,
                'apk_size': apk_size,
                'apk_sha256': apk_sha256,
                'total_files': len(file_records),
                'total_bytes': total_data_bytes,
                'files': file_records,
            }
            manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
            write_bytes('manifest.json', manifest_bytes)
        tmp_path.replace(out_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    return {
        'path': str(out_path),
        'size': out_path.stat().st_size,
        'header': header,
        'header_sha256': header_sha256,
        'zip64': archive_needs_zip64,
    }


def _validate_header_dict(header):
    if not isinstance(header, dict):
        raise NxPackError('header.json must be a JSON object')
    if header.get('format') != FORMAT_NAME:
        raise NxPackError(f'Unsupported NXPack format identifier: {header.get("format")!r}')
    if header.get('format_version') != FORMAT_VERSION:
        raise NxPackError(f'Unsupported NXPack format_version: {header.get("format_version")!r}')
    for key in ('install_id', 'package', 'title_id', 'name', 'game_version', 'signer_sha256', 'apk_sha256'):
        if not isinstance(header.get(key), str) or not header[key].strip():
            raise NxPackError(f'Missing or invalid header field: {key}')
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+', header['package']):
        raise NxPackError(f'Invalid Android package name in header: {header["package"]!r}')
    if not re.fullmatch(r'[0-9A-Fa-f]{16}', header['title_id']):
        raise NxPackError(f'Invalid Switch title_id in header: {header["title_id"]!r}')
    for hkey in ('signer_sha256', 'apk_sha256'):
        if not re.fullmatch(r'[0-9a-f]{64}', header[hkey]):
            raise NxPackError(f'Invalid SHA-256 hex in header.{hkey}')
    if header.get('has_artwork'):
        if not re.fullmatch(r'[0-9a-f]{64}', header.get('artwork_sha256', '')):
            raise NxPackError('Invalid artwork_sha256 in header')
    for ikey in ('version_code', 'apk_size', 'total_files', 'total_bytes'):
        val = header.get(ikey)
        if not isinstance(val, int) or val < 0:
            raise NxPackError(f'Invalid integer in header.{ikey}: {val!r}')
    if header['apk_size'] == 0 or header['apk_size'] > MAX_APK_BYTES:
        raise NxPackError(f'Invalid header.apk_size: {header["apk_size"]}')
    if header['total_files'] == 0 or header['total_files'] > MAX_DATA_FILES:
        raise NxPackError(f'Invalid header.total_files: {header["total_files"]}')
    if header['total_bytes'] > MAX_TOTAL_DATA_BYTES:
        raise NxPackError(f'header.total_bytes exceeds safety limit: {header["total_bytes"]}')
    return header


def inspect_nxpack(path):
    """Fast header inspection of an .nxpack archive without scanning multi-GB payloads."""
    path = Path(path)
    if not path.is_file():
        raise NxPackError(f'NXPack file not found: {path}')
    try:
        with zipfile.ZipFile(path, 'r') as zf:
            infos = zf.infolist()
            if not infos or infos[0].filename != 'header.json':
                raise NxPackError('NXPack must begin with header.json as entry 0')
            hinfo = infos[0]
            if hinfo.compress_type != zipfile.ZIP_STORED:
                raise NxPackError('header.json must be stored uncompressed')
            if hinfo.file_size > MAX_HEADER_BYTES:
                raise NxPackError('header.json exceeds maximum allowed size')
            header_bytes = zf.read(hinfo)
            header = _validate_header_dict(json.loads(header_bytes.decode('utf-8')))
            return {
                'path': str(path),
                'archive_size': path.stat().st_size,
                'entry_count': len(infos),
                'header': header,
                'header_sha256': hashlib.sha256(header_bytes).hexdigest(),
            }
    except (zipfile.BadZipFile, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NxPackError(f'Invalid NXPack archive ({path.name}): {exc}') from exc


def verify_nxpack(path, *, expected_package=None, expected_signer_sha256=None, progress=None):
    """Strictly validate structure, security rules, and full SHA-256 integrity of an .nxpack archive."""
    path = Path(path)
    if not path.is_file():
        raise NxPackError(f'NXPack file not found: {path}')
    try:
        zf = zipfile.ZipFile(path, 'r')
    except (zipfile.BadZipFile, OSError) as exc:
        raise NxPackError(f'Cannot open NXPack archive: {exc}') from exc

    with zf:
        infos = zf.infolist()
        if not infos:
            raise NxPackError('Empty NXPack archive')
        seen = set()
        for info in infos:
            name = info.filename
            if name in seen:
                raise NxPackError(f'Duplicate archive entry: {name!r}')
            seen.add(name)
            if _is_zip_symlink(info):
                raise NxPackError(f'Symlink entry forbidden in NXPack: {name!r}')
            if info.compress_type != zipfile.ZIP_STORED:
                raise NxPackError(f'Compressed entry forbidden in NXPack (prevents decompression bombs): {name!r}')
            if info.compress_size != info.file_size:
                raise NxPackError(f'Size mismatch in ZIP header for {name!r}')
            validate_rel_path(name)
            if name in ALLOWED_TOP_ENTRIES:
                continue
            if name.startswith('data/'):
                validate_data_rel_path(name[5:])
                continue
            raise NxPackError(f'Unexpected entry in NXPack: {name!r}')

        if infos[0].filename != 'header.json':
            raise NxPackError('header.json must be the first archive entry')
        if infos[-1].filename != 'manifest.json':
            raise NxPackError('manifest.json must be the final archive entry')
        if 'app.apk' not in seen:
            raise NxPackError('NXPack is missing app.apk')

        hinfo = infos[0]
        if hinfo.file_size > MAX_HEADER_BYTES:
            raise NxPackError('header.json exceeds maximum allowed size')
        header_bytes = zf.read(hinfo)
        header = _validate_header_dict(json.loads(header_bytes.decode('utf-8')))
        header_sha256 = hashlib.sha256(header_bytes).hexdigest()

        if expected_package and header['package'] != expected_package:
            raise NxPackError(f'Package mismatch: NXPack is for {header["package"]!r}, expected {expected_package!r}')
        if expected_signer_sha256 and header['signer_sha256'] != expected_signer_sha256.lower():
            raise NxPackError('Signing certificate mismatch: refusing package from a different signer.')

        minfo = infos[-1]
        if minfo.file_size > MAX_MANIFEST_BYTES:
            raise NxPackError('manifest.json exceeds maximum allowed size')
        manifest = json.loads(zf.read(minfo).decode('utf-8'))
        if not isinstance(manifest, dict):
            raise NxPackError('manifest.json must be a JSON object')
        for k in ('format', 'format_version', 'install_id', 'package', 'title_id', 'version_code',
                  'signer_sha256', 'apk_size', 'apk_sha256', 'total_files', 'total_bytes'):
            if manifest.get(k) != header.get(k):
                raise NxPackError(f'manifest.json mismatch with header.json on field {k!r}')
        if manifest.get('header_sha256') != header_sha256:
            raise NxPackError('manifest.json header_sha256 does not match header.json')
        mfiles = manifest.get('files')
        if not isinstance(mfiles, list) or len(mfiles) != header['total_files']:
            raise NxPackError('manifest.json file count does not match header.total_files')

        expected_files = {}
        manifest_total_bytes = 0
        for rec in mfiles:
            if not isinstance(rec, dict):
                raise NxPackError('Invalid file entry in manifest.json')
            rel = validate_data_rel_path(rec.get('path', ''))
            if rel in expected_files:
                raise NxPackError(f'Duplicate file path in manifest.json: {rel!r}')
            sz = rec.get('size')
            sha = rec.get('sha256', '')
            if not isinstance(sz, int) or sz < 0 or not re.fullmatch(r'[0-9a-f]{64}', sha):
                raise NxPackError(f'Invalid size or sha256 in manifest.json for {rel!r}')
            expected_files[rel] = (sz, sha)
            manifest_total_bytes += sz
        if manifest_total_bytes != header['total_bytes']:
            raise NxPackError('manifest.json sum of file sizes does not match header.total_bytes')

        # Stream-verify artwork, app.apk, and every data/ file
        total_work = header['apk_size'] + header['total_bytes']
        done = 0

        if header.get('has_artwork'):
            if 'artwork.png' not in seen:
                raise NxPackError('header declares artwork.png but entry is missing')
            art_info = zf.getinfo('artwork.png')
            if art_info.file_size > MAX_ARTWORK_BYTES:
                raise NxPackError('artwork.png exceeds maximum allowed size')
            art_bytes = zf.read(art_info)
            if hashlib.sha256(art_bytes).hexdigest() != header['artwork_sha256']:
                raise NxPackError('artwork.png SHA-256 mismatch')

        apk_info = zf.getinfo('app.apk')
        if apk_info.file_size != header['apk_size']:
            raise NxPackError(f'app.apk size mismatch ({apk_info.file_size} != {header["apk_size"]})')
        h_apk = hashlib.sha256()
        apk_read = 0
        try:
            with zf.open(apk_info, 'r') as f:
                while chunk := f.read(STREAM_CHUNK):
                    h_apk.update(chunk)
                    apk_read += len(chunk)
                    done += len(chunk)
                    if apk_read > header['apk_size']:
                        raise NxPackError('app.apk stream exceeded declared size')
                    if progress:
                        progress(done, total_work)
        except zipfile.BadZipFile as exc:
            raise NxPackError(f'Corrupted app.apk in NXPack: {exc}') from exc
        if apk_read != header['apk_size'] or h_apk.hexdigest() != header['apk_sha256']:
            raise NxPackError('app.apk SHA-256 verification failed')

        verified_data = set()
        running_bytes = 0
        for info in infos:
            if not info.filename.startswith('data/'):
                continue
            rel = info.filename[5:]
            if rel not in expected_files:
                raise NxPackError(f'Unexpected data entry not listed in manifest.json: {rel!r}')
            exp_sz, exp_sha = expected_files[rel]
            if info.file_size != exp_sz:
                raise NxPackError(f'Data entry size mismatch for {rel!r}')
            h = hashlib.sha256()
            read_sz = 0
            env_buf = bytearray() if rel == 'env.txt' else None
            try:
                with zf.open(info, 'r') as f:
                    while chunk := f.read(STREAM_CHUNK):
                        h.update(chunk)
                        read_sz += len(chunk)
                        running_bytes += len(chunk)
                        done += len(chunk)
                        if read_sz > exp_sz or running_bytes > header['total_bytes']:
                            raise NxPackError(f'Stream exceeded declared byte budget on {rel!r}')
                        if env_buf is not None and len(env_buf) < 65536:
                            env_buf.extend(chunk)
                        if progress:
                            progress(done, total_work)
            except zipfile.BadZipFile as exc:
                raise NxPackError(f'Corrupted data/{rel} in NXPack: {exc}') from exc
            if read_sz != exp_sz or h.hexdigest() != exp_sha:
                raise NxPackError(f'SHA-256 mismatch for data/{rel}')
            if env_buf is not None:
                if re.search(r'^\s*DM_SAVE\s*=', env_buf.decode('utf-8', errors='replace'), re.M):
                    raise NxPackError('Save protection rejected DM_SAVE override inside NXPack env.txt')
            verified_data.add(rel)

        missing = set(expected_files) - verified_data
        if missing:
            raise NxPackError(f'NXPack is missing {len(missing)} file(s) declared in manifest.json (e.g. {sorted(missing)[0]!r})')

    return {
        'ok': True,
        'path': str(path),
        'archive_size': path.stat().st_size,
        'header': header,
        'verified_files': len(verified_data),
        'verified_bytes': running_bytes,
    }

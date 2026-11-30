# SPDX-License-Identifier: GPL-3.0-only
# NXUnbound compatibility database: merges inherited upstream game profiles (nxnative/dm/games/*)
# with separate, schema-versioned NXUnbound verification metadata (data/nxunbound_compat.json
# or a verified user-updated copy under <user_dir>/compat/nxunbound_compat.json).
# Never represents an upstream Adreno test as verified Mali compatibility.
import hashlib, json, re, time
from pathlib import Path

from porter import __version__, paths
from porter import profiles
from porter.upstream import android_profile

SCHEMA_VERSION = 1
ALLOWED_TOP_KEYS = {'schema_version', 'min_runtime_version', 'max_runtime_version', 'database_version', 'updated_at', 'source', 'entries'}
ALLOWED_ENTRY_KEYS = {
    'nxunbound_status', 'mali_status', 'adreno_status', 'tested_device', 'tested_gpu', 'gpu_tier',
    'driver_version', 'game_version', 'runtime_version', 'tested_resolution_fps',
    'recommended_config', 'known_issues', 'verification_notes', 'verification_match',
}
STATUSES = {'untested', 'verified_playable', 'verified_partial', 'verified_unplayable'}
CONFIG_VALUES = {'mode': ('auto', 'docked', 'handheld'), 'fps_pin': (0, 30, 40, 60),
                 'super_res': ('auto', 'on', 'off'), 'mt_replay': (False,), 'vulkan_driver': ('system',),
                 'fps60': (False,)}

BUNDLED_DB = paths.REPO / 'data/nxunbound_compat.json'


def user_compat_path():
    d = paths.user_dir() / 'compat'
    d.mkdir(parents=True, exist_ok=True)
    return d / 'nxunbound_compat.json'


def parse_version_tuple(ver):
    """Order release tags and prereleases, including NXUnbound's compact rc numbering."""
    match = re.fullmatch(r'[vV]?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?'
                         r'(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?', (ver or '').strip())
    if not match:
        raise ValueError(f'Invalid version: {ver!r}')
    major, minor, patch, pre = match.groups()
    parts = re.sub(r'^(alpha|beta|rc)(\d+)(?=\.|$)', r'\1.\2', pre or '')
    identifiers = tuple((0, int(part)) if part.isdigit() else (1, part)
                        for part in parts.split('.')) if parts else ()
    return (int(major), int(minor), int(patch)), not pre, identifiers


def version_at_least(current, minimum):
    if not minimum:
        return True
    return parse_version_tuple(current) >= parse_version_tuple(minimum)


def validate_compat_payload(data, current_runtime=__version__):
    """Validate pure-data compatibility metadata schema and runtime compatibility (never executes code)."""
    if not isinstance(data, dict):
        raise ValueError('Compatibility metadata must be a JSON object.')
    unknown_top = set(data.keys()) - ALLOWED_TOP_KEYS
    if unknown_top:
        raise ValueError(f'Unexpected top-level metadata keys: {", ".join(sorted(unknown_top))}')
    if type(data.get('schema_version')) is not int or data['schema_version'] != SCHEMA_VERSION:
        raise ValueError(f'Unsupported compatibility schema_version {data.get("schema_version")!r} (expected {SCHEMA_VERSION}).')
    min_rt = data.get('min_runtime_version')
    if not isinstance(min_rt, str) or not min_rt:
        raise ValueError('Compatibility metadata requires a minimum runtime version.')
    if not version_at_least(current_runtime, min_rt):
        raise ValueError(f'Compatibility metadata requires NXUnbound >= {min_rt} (current: {current_runtime}).')
    if 'max_runtime_version' in data:
        maximum = data['max_runtime_version']
        if not isinstance(maximum, str) or not version_at_least(maximum, min_rt):
            raise ValueError('Invalid maximum runtime version.')
        if not version_at_least(maximum, current_runtime):
            raise ValueError(f'Compatibility metadata requires NXUnbound <= {maximum} (current: {current_runtime}).')
    if not re.fullmatch(r'\d{4}\.\d{2}\.\d{2}-[1-9]\d*', str(data.get('database_version', ''))):
        raise ValueError('Compatibility database version must use YYYY.MM.DD-N.')
    entries = data.get('entries')
    if not isinstance(entries, dict):
        raise ValueError('Compatibility metadata "entries" must be an object keyed by 16-hex Title ID.')
    for tid, row in entries.items():
        if not re.fullmatch(r'0100[0-9A-F]{12}', tid):
            raise ValueError(f'Invalid Title ID key in compatibility metadata: {tid!r}')
        if not isinstance(row, dict):
            raise ValueError(f'Entry for {tid} must be an object.')
        bad = set(row.keys()) - ALLOWED_ENTRY_KEYS
        if bad:
            raise ValueError(f'Entry for {tid} has unexpected keys: {", ".join(sorted(bad))}')
        for key, value in row.items():
            if key.endswith('_status'):
                if not isinstance(value, str) or value not in STATUSES:
                    raise ValueError(f'Invalid {key} for {tid}.')
            elif key == 'recommended_config':
                if not isinstance(value, dict) or any(
                    key not in CONFIG_VALUES or not any(type(v) is type(x) and v == x for x in CONFIG_VALUES[key])
                    for key, v in value.items()
                ):
                    raise ValueError(f'Invalid recommendation options for {tid}.')
            elif key == 'verification_match':
                _validate_match(tid, value)
            elif key == 'known_issues':
                if not isinstance(value, list) or not all(isinstance(issue, str) for issue in value):
                    raise ValueError(f'Invalid known issues for {tid}.')
            elif not isinstance(value, str):
                raise ValueError(f'Invalid {key} for {tid}.')
        if row.get('verification_match') and (
            row.get('nxunbound_status') != 'verified_playable'
            or row.get(row['verification_match']['vendor'] + '_status') != 'verified_playable'
            or not row.get('tested_gpu')
        ):
            raise ValueError(f'Invalid verification status for {tid}.')
    return data


def _validate_match(tid, match):
    if (not isinstance(match, dict) or set(match) != {
        'vendor', 'gpu', 'soc_models', 'driver_version_packed', 'android_sdk', 'game_build', 'min_runtime_version'
    } or match['vendor'] not in ('mali', 'adreno')
        or not isinstance(match['gpu'], str) or not match['gpu']
        or not isinstance(match['soc_models'], list) or not match['soc_models']
        or not all(isinstance(s, str) and s for s in match['soc_models'])
        or type(match['driver_version_packed']) is not int or not 0 < match['driver_version_packed'] <= 0xFFFFFFFF
        or type(match['android_sdk']) is not int or match['android_sdk'] < 29
        or not isinstance(match['game_build'], str) or not re.fullmatch(r'v\d+', match['game_build'])
        or not isinstance(match['min_runtime_version'], str)):
        raise ValueError(f'Invalid verification match for {tid}.')
    parse_version_tuple(match['min_runtime_version'])


def database_version_key(version):
    return tuple(map(int, re.split(r'[.\-]', version)))


def load_nxunbound_db(current_runtime=__version__):
    """Load the newest valid NXUnbound verification database (user-updated if newer & valid, else bundled)."""
    candidates = []
    for label, p in (('bundled', BUNDLED_DB), ('user_override', user_compat_path())):
        if not p.is_file():
            continue
        try:
            raw = p.read_bytes()
            if label == 'user_override':
                cached = json.loads(raw)
                raw = cached['payload'].encode('utf-8')
                if hashlib.sha256(raw).hexdigest() != cached['sha256']:
                    continue
            data = validate_compat_payload(json.loads(raw), current_runtime=current_runtime)
            candidates.append((database_version_key(data['database_version']), label, p, hashlib.sha256(raw).hexdigest(), data))
        except (OSError, KeyError, TypeError, AttributeError, ValueError):
            continue
    if not candidates:
        return {'schema_version': SCHEMA_VERSION, 'database_version': 'empty', 'source': 'none', 'sha256': '', 'entries': {}}
    candidates.sort(key=lambda c: c[0], reverse=True)
    _, label, p, digest, data = candidates[0]
    return {**data, 'loaded_from': label, 'path': str(p), 'sha256': digest}


def _infer_upstream_gpu(tested_str, driver_str=''):
    t = (tested_str or '').lower()
    if any(k in t for k in ('adreno', 'snapdragon', 'turnip')):
        return 'adreno'
    if any(k in t for k in ('xclipse', 'exynos')):
        return 'xclipse'
    if any(k in t for k in ('mali', 'dimensity', 'immortalis')):
        return 'mali'
    if t and driver_str == 'turnip':
        return 'adreno'
    return 'unknown'


def _parse_game_readme(readme_path):
    """Extract structured sections from nxnative/dm/games/<id>/README.md without duplicating upstream docs."""
    out = {'game_version': '', 'frame_rate': '', 'tested_devices': '', 'tests': [], 'options': '', 'quirks': ''}
    if not readme_path.is_file():
        return out
    text = readme_path.read_text(encoding='utf-8', errors='replace')
    sections = re.split(r'^##\s+(.+?)\s*$', text, flags=re.M)
    for i in range(1, len(sections) - 1, 2):
        h = sections[i].strip().lower()
        body = sections[i + 1].strip()
        if h == 'game version':
            out['game_version'] = body
        elif h == 'frame rate':
            out['frame_rate'] = body
        elif h == 'tested devices':
            out['tested_devices'] = body
            keys = ('device', 'gpu', 'driver', 'game_version', 'runtime_version', 'result')
            for line in body.splitlines():
                if not line.startswith('|') or not line.endswith('|'):
                    continue
                cells = [cell.strip(' `') for cell in line.strip('|').split('|')]
                if len(cells) == len(keys) and cells[0] != 'Device' and not cells[0].startswith('---'):
                    out['tests'].append(dict(zip(keys, cells)))
        elif h == 'options':
            out['options'] = body
        elif 'quirk' in h or 'known issue' in h:
            out['quirks'] = body
    return out


def merge_entry(g, p, db_entries, include_readme=False):
    """Build a merged compatibility record with strict upstream vs NXUnbound/Mali/Adreno separation."""
    tid = g.id
    nx = db_entries.get(tid) or {}
    up_status = p.status if p else 'ios only'
    up_tested = p.tested if p else ''
    up_tag = p.get('readme_tag', '') if p else ''
    up_driver = p.vulkan_driver if p else 'system'
    up_requires = list(p.requires) if p else []
    up_gpu = _infer_upstream_gpu(up_tested, up_driver)

    # Strict rule: never represent an upstream Adreno test as verified Mali compatibility.
    nx_status = nx.get('nxunbound_status', 'untested')
    mali_status = nx.get('mali_status', 'untested')
    adreno_status = nx.get('adreno_status', 'untested')

    row = {
        'id': tid,
        'name': (p.get('readme_name') if p else '') or g.get('name', tid),
        'package': p.package if p else f'org.nx2a.t{tid.lower()}',
        'android': bool(p),
        'upstream_status': up_status,
        'upstream_tested': up_tested,
        'upstream_tag': up_tag,
        'upstream_driver_preference': up_driver,
        'upstream_requires': up_requires,
        'upstream_gpu_family': up_gpu,
        'nxunbound_status': nx_status,
        'mali_status': mali_status,
        'adreno_status': adreno_status,
        'upstream_adreno_status': up_status if up_gpu == 'adreno' else 'unrecorded',
        'tested_device': nx.get('tested_device', ''),
        'tested_gpu': nx.get('tested_gpu', ''),
        'driver_version': nx.get('driver_version', ''),
        'game_version': nx.get('game_version', ''),
        'runtime_version': nx.get('runtime_version', ''),
        'tested_resolution_fps': nx.get('tested_resolution_fps') or '',
        'recommended_config': nx.get('recommended_config') or {},
        'known_issues': list(nx.get('known_issues') or []),
        'verification_notes': nx.get('verification_notes') or '',
        'has_nxunbound_verification': bool(nx),
        # Keep backwards-compatible keys for simple callers
        'status': up_status,
        'tested': up_tested,
    }
    if include_readme:
        readme = _parse_game_readme(g.dir / 'README.md') if p else {}
        row['upstream_readme'] = readme
        if any(_infer_upstream_gpu(t['gpu']) == 'adreno' for t in readme.get('tests', [])):
            row['upstream_adreno_status'] = up_status
    return row


def list_all(android_only=True):
    db = load_nxunbound_db()
    entries = db.get('entries', {})
    rows = []
    for g, p in android_profile.all_profiles():
        if android_only and not p:
            continue
        rows.append(merge_entry(g, p, entries, include_readme=False))
    rows.sort(key=lambda r: (not r['has_nxunbound_verification'], r['name'].lower()))
    return {
        'schema_version': db.get('schema_version', SCHEMA_VERSION),
        'database_version': db.get('database_version', ''),
        'loaded_from': db.get('loaded_from', 'bundled'),
        'sha256': db.get('sha256', ''),
        'games': rows,
    }


def detail(title_id):
    game, profile = profiles.by_title(title_id)
    return merge_entry(game, profile, {game.id: nxunbound_record(game.id)}, include_readme=True) if game else None


def nxunbound_record(title_id):
    return load_nxunbound_db()['entries'].get(title_id, {})


def _scrub_private(text):
    """Redact path, address and credential patterns in published compatibility notes."""
    s = str(text or '')
    s = re.sub(r'(?:[A-Za-z]:[\\/]|\\\\)[^\s"\'<>|]+', '<LOCAL_PATH>', s)
    s = re.sub(r'(?<![\w:/])/(?:Users|home|data|storage|sdcard|mnt|var|tmp)/[^\s"\'<>|]+', '<LOCAL_PATH>', s)
    s = re.sub(r'\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b', '<IP>', s)
    s = re.sub(r'(?<![\w:])(?:[\da-fA-F]{0,4}:){2,7}[\da-fA-F]{0,4}(?=\s|\]|$)', '<IP>', s)
    s = re.sub(r'\b(?:gh[pousr]_[A-Za-z0-9]+|github_pat_[A-Za-z0-9_]+|[a-fA-F0-9]{32,})\b', '<REDACTED>', s)
    s = re.sub(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', '<REDACTED_EMAIL>', s)
    return s


def export_report(title_id, device_caps=None, fmt='markdown'):
    """Build a privacy-sanitized compatibility report for GitHub Issues / community submissions."""
    info = detail(title_id)
    if not info:
        raise ValueError(f'Unknown Title ID: {title_id}')
    # Free-form ADB strings can carry identifiers. A connected device snapshot has its
    # own allowlist and never replaces the hardware attached to a published result.
    dev = device_caps.as_dict() if hasattr(device_caps, 'as_dict') else {}
    connected = {}
    if dev.get('connected'):
        if dev.get('gpu_vendor') in ('mali', 'adreno', 'xclipse', 'powervr', 'nvidia', 'unknown'):
            connected['gpu_vendor'] = dev['gpu_vendor']
        if type(dev.get('sdk')) is int and 0 < dev['sdk'] < 100:
            connected['android_sdk'] = dev['sdk']
        if type(dev.get('bc_native')) is bool:
            connected['native_bc_textures'] = dev['bc_native']

    payload = {
        'report_schema': 1,
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'runtime_version': __version__,
        'title_id': info['id'],
        'game_name': _scrub_private(info['name']),
        'upstream_status': info['upstream_status'],
        'nxunbound_status': info['nxunbound_status'],
        'mali_status': info['mali_status'],
        'adreno_status': info['adreno_status'],
        'upstream_adreno_status': info['upstream_adreno_status'],
        'upstream_tested': _scrub_private(info['upstream_tested']),
        'upstream_runtime_version': _scrub_private(info['upstream_tag']),
        'tested_device': _scrub_private(info['tested_device']),
        'tested_gpu': _scrub_private(info['tested_gpu']),
        'driver_version': _scrub_private(info['driver_version']),
        'game_version': _scrub_private(info['game_version']),
        'tested_runtime_version': _scrub_private(info['runtime_version']),
        'tested_resolution_fps': _scrub_private(info['tested_resolution_fps']),
        'recommended_config': info['recommended_config'],
        'known_issues': [_scrub_private(x) for x in info['known_issues']],
        'connected_device': connected or None,
    }
    if fmt == 'json':
        return json.dumps(payload, indent=2, ensure_ascii=False)

    lines = [
        f'# NXUnbound Compatibility Report — {payload["game_name"]}',
        '',
        '| Field | Value |',
        '|---|---|',
        f'| **Title ID** | `{payload["title_id"]}` |',
        f'| **NXUnbound Runtime** | `{payload["runtime_version"]}` |',
        f'| **Upstream Status** | `{payload["upstream_status"]}` |',
        f'| **NXUnbound Status** | `{payload["nxunbound_status"]}` |',
        f'| **ARM Mali Status** | `{payload["mali_status"]}` |',
        f'| **NXUnbound Adreno Status** | `{payload["adreno_status"]}` |',
        f'| **Upstream Adreno Status** | `{payload["upstream_adreno_status"]}` |',
        f'| **Upstream Tested Hardware** | {payload["upstream_tested"] or "N/A"} |',
        f'| **Upstream Runtime** | {payload["upstream_runtime_version"] or "N/A"} |',
        f'| **Device** | {payload["tested_device"] or "N/A"} |',
        f'| **GPU** | {payload["tested_gpu"] or "N/A"} |',
        f'| **Vulkan Driver** | {payload["driver_version"] or "N/A"} |',
        f'| **Game Version** | {payload["game_version"] or "N/A"} |',
        f'| **NXUnbound Tested Runtime** | {payload["tested_runtime_version"] or "N/A"} |',
        f'| **Resolution & FPS** | {payload["tested_resolution_fps"] or "N/A"} |',
    ]
    if payload['recommended_config']:
        lines += ['', '## Recommended Configuration', '```json', json.dumps(payload['recommended_config'], indent=2), '```']
    if payload['known_issues']:
        lines += ['', '## Known Issues'] + [f'- {x}' for x in payload['known_issues']]
    if connected:
        lines += ['', '## Connected Device Capabilities', '```json', json.dumps(connected, indent=2), '```']
    return '\n'.join(lines) + '\n'

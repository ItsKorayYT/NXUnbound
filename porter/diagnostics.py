# SPDX-License-Identifier: GPL-3.0-only
# Performance flight recorder activation (DM_VK_RECORDER=1) and diagnostic export over ADB.
from datetime import datetime, timezone
import json
import re
import shlex
import shutil
import tempfile
from pathlib import Path

from porter import __version__, datapack, hardware
from porter.adb import AdbError
from porter.upstream import BuildError, say

RECORDER_KEY = 'DM_VK_RECORDER'
DIAGNOSTIC_FILES = (
    'perf_recorder_summary.txt',
    'perf_recorder.tsv',
    'log.txt',
    'env.txt',
)


def recorder_enabled(env_text: str) -> bool:
    """Return True if env.txt enables DM_VK_RECORDER (non-zero integer value)."""
    val = ''
    for ln in (env_text or '').splitlines():
        m = re.match(rf'^\s*{RECORDER_KEY}\s*=\s*(\S+)', ln)
        if m:
            val = m.group(1).strip()
    if not val:
        return False
    try:
        return int(val) != 0
    except ValueError:
        return val.lower() in ('true', 'on', 'yes')


def env_with_recorder(env_text: str, enabled: bool) -> str:
    """Return env.txt with DM_VK_RECORDER=1 added/updated, or removed when disabled."""
    lines = (env_text or '').splitlines()
    out, done = [], False
    for ln in lines:
        if re.match(rf'^\s*{RECORDER_KEY}\s*=', ln):
            if enabled and not done:
                out.append(f'{RECORDER_KEY}=1')
                done = True
            continue
        out.append(ln)
    if enabled and not done:
        out.append(f'{RECORDER_KEY}=1')
    return ('\n'.join(out) + '\n') if out else ''


def _remote_file_sizes(adb, remote_dir: str, names=DIAGNOSTIC_FILES) -> dict:
    """Return {name: size_bytes} for existing files in remote_dir."""
    found = {}
    quoted = ' '.join(shlex.quote(f'{remote_dir}/{n}') for n in names)
    out = adb.shell(
        f'for f in {quoted}; do if [ -f "$f" ]; then printf "%s\\t%s\\n" "$(basename "$f")" "$(wc -c < "$f")"; fi; done',
        check=False,
        timeout=10,
    )
    for ln in (out or '').splitlines():
        parts = ln.split('\t')
        if len(parts) == 2 and parts[0] in names and parts[1].strip().isdigit():
            found[parts[0]] = int(parts[1].strip())
    return found


def get_status(adb, package: str) -> dict:
    """Inspect DM_VK_RECORDER state and available diagnostic files for an installed port."""
    root = datapack.files_folder(package)
    env_text = adb.read_text(f'{root}/env.txt')
    files = _remote_file_sizes(adb, root)
    return {
        'package': package,
        'files_dir': root,
        'recorder_enabled': recorder_enabled(env_text),
        'files': files,
        'has_recorder_data': 'perf_recorder_summary.txt' in files or 'perf_recorder.tsv' in files,
    }


def set_recorder(adb, package: str, enabled: bool) -> dict:
    """Toggle DM_VK_RECORDER=1 in Android/data/<package>/files/env.txt without rebuilding."""
    root = datapack.files_folder(package)
    env_remote = f'{root}/env.txt'
    cur = adb.read_text(env_remote)
    updated = env_with_recorder(cur, enabled)
    try:
        adb.shell(f'mkdir -p {shlex.quote(root)}', check=True, timeout=10)
        with tempfile.TemporaryDirectory(prefix='nxunbound_diag_') as td:
            local = Path(td) / 'env.txt'
            local.write_text(updated, encoding='utf-8', newline='\n')
            adb.run('push', local, env_remote, timeout=30)
    except AdbError as e:
        raise BuildError(f'Could not update {env_remote}: {e}') from e
    state = 'enabled (DM_VK_RECORDER=1)' if enabled else 'disabled'
    say(f'{package}: performance flight recorder {state} — restart the game for it to take effect')
    return {
        'package': package,
        'recorder_enabled': bool(enabled),
        'env_path': env_remote,
    }


def export_bundle(adb, package: str, dest: Path, *, as_zip: bool = True) -> dict:
    """Pull sanitized device info, perf_recorder logs, log.txt, and env.txt into a shareable bundle.

    Never touches or includes saves, game assets, keys, firmware, or device serial numbers.
    """
    dest = Path(dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')
    safe_pkg = re.sub(r'[^A-Za-z0-9._-]', '_', package)
    bundle_dir = dest / f'nxunbound-diag-{safe_pkg}-{stamp}'
    bundle_dir.mkdir(parents=True, exist_ok=True)

    caps = hardware.probe_device(adb)
    sanitized = caps.sanitized_dict()
    (bundle_dir / 'device_capabilities.json').write_text(
        json.dumps(sanitized, indent=2, ensure_ascii=False) + '\n',
        encoding='utf-8',
    )

    root = datapack.files_folder(package)
    available = _remote_file_sizes(adb, root)
    pulled = []
    for name in DIAGNOSTIC_FILES:
        if name not in available:
            continue
        dst_file = bundle_dir / name
        try:
            adb.run('pull', f'{root}/{name}', dst_file, timeout=120)
            if dst_file.is_file():
                pulled.append(name)
        except AdbError as e:
            say(f'[RED] Could not pull {name}: {e}')

    env_text = (bundle_dir / 'env.txt').read_text(encoding='utf-8', errors='replace') if (bundle_dir / 'env.txt').is_file() else ''
    rec_on = recorder_enabled(env_text)
    summary_lines = [
        'NXUnbound Diagnostic Export',
        '===========================',
        f'Timestamp (UTC):  {datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")}',
        f'NXUnbound:        v{__version__}',
        f'Package:          {package}',
        f'Device:           {caps.summary_line()}',
        f'SoC:              {caps.soc_display or "unknown"}',
        f'CPU:              {caps.cpu_cores} cores ({caps.cpu_topology or "unknown"}, max {caps.cpu_max_ghz} GHz)',
        f'GPU:              {caps.gpu_renderer or "unknown"} (vendor={caps.gpu_vendor}, tier={caps.gpu_tier}, driver={caps.driver_version or "unknown"})',
        f'Vulkan API:       {caps.vulkan_api or "unknown"} (native BC={caps.bc_native})',
        f'RAM:              {caps.ram_total_gb} GB total / {caps.ram_avail_gb} GB available',
        f'Display:          {caps.display_resolution or "unknown"} @ {caps.display_refresh_hz} Hz',
        f'Flight Recorder:  {"ENABLED (DM_VK_RECORDER=1)" if rec_on else "disabled"}',
        f'Pulled Files:     {", ".join(pulled) if pulled else "none"}',
        '',
        'Privacy Notice: Device serial numbers, game saves, ROMs, keys, and firmware are excluded.',
        '',
    ]
    rec_summary = bundle_dir / 'perf_recorder_summary.txt'
    if rec_summary.is_file():
        summary_lines.append('--- perf_recorder_summary.txt ---')
        summary_lines.append(rec_summary.read_text(encoding='utf-8', errors='replace').rstrip())
        summary_lines.append('')
    elif not rec_on:
        summary_lines.append('Tip: Enable the flight recorder with `porter diagnostics recorder --on` (or the Diagnostics tab) before playing to capture perf_recorder_summary.txt and perf_recorder.tsv.')
        summary_lines.append('')

    (bundle_dir / 'diagnostics_summary.txt').write_text('\n'.join(summary_lines), encoding='utf-8')

    zip_path = ''
    if as_zip:
        archive = shutil.make_archive(str(bundle_dir), 'zip', root_dir=bundle_dir.parent, base_dir=bundle_dir.name)
        zip_path = str(Path(archive))

    say(f'{package}: exported diagnostics ({len(pulled)} device files) -> {zip_path or bundle_dir}')
    return {
        'package': package,
        'folder': str(bundle_dir),
        'zip': zip_path,
        'recorder_enabled': rec_on,
        'pulled_files': pulled,
        'device_summary': caps.summary_line(),
    }

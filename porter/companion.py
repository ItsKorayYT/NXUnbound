# SPDX-License-Identifier: GPL-3.0-only
"""Locate, download/build, install over ADB, or serve over local Wi-Fi the NXUnbound Installer APK."""
import hashlib
import html
import ipaddress
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from porter import __version__, config, paths, toolchain, updater
from porter.adb import Adb, AdbError

PACKAGE_NAME = 'org.nxunbound.installer'
APK_NAME = f'NXUnboundInstaller-v{__version__}.apk'


def valid_apk(path):
    """Return True if `path` is a readable ZIP archive containing an Android manifest and DEX."""
    p = Path(path)
    if not p.is_file() or p.stat().st_size < 1024:
        return False
    try:
        with zipfile.ZipFile(p, 'r') as zf:
            names = set(zf.namelist())
            return 'AndroidManifest.xml' in names and 'classes.dex' in names
    except (OSError, zipfile.BadZipFile):
        return False


def _apk_meta(path, source):
    p = Path(path).resolve()
    data = p.read_bytes()
    return {
        'path': str(p),
        'name': p.name,
        'download_name': APK_NAME,
        'size': len(data),
        'sha256': hashlib.sha256(data).hexdigest(),
        'source': source,
        'version': __version__,
    }


def cache_dir():
    d = paths.user_dir() / 'installer'
    d.mkdir(parents=True, exist_ok=True)
    return d


def locate_apk():
    """Find an existing verified NXUnbound Installer APK (bundled, local build, or user cache)."""
    candidates = [
        (paths.REPO / APK_NAME, 'bundled'),
        (paths.REPO / 'NXUnboundInstaller.apk', 'bundled'),
        (paths.REPO / 'android/installer' / APK_NAME, 'bundled'),
        (paths.REPO / 'android/installer/NXUnboundInstaller.apk', 'bundled'),
        (paths.REPO / 'dist' / APK_NAME, 'local'),
        (paths.REPO / 'dist/NXUnboundInstaller.apk', 'local'),
        (cache_dir() / APK_NAME, 'cached'),
    ]
    for p, source in candidates:
        if valid_apk(p):
            return _apk_meta(p, source)
    # Also accept any cached NXUnboundInstaller*.apk if exact version file is absent
    cached = sorted(cache_dir().glob('NXUnboundInstaller*.apk'), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in cached:
        if valid_apk(p):
            return _apk_meta(p, 'cached')
    return None


def _try_build_local():
    """Build the installer APK from source when running in a checkout with Android SDK + JDK."""
    script = paths.REPO / 'android/installer/build_installer.py'
    if not script.is_file():
        return None
    out_apk = cache_dir() / APK_NAME
    key_path = paths.user_dir() / 'installer-signing-key.json'
    v_parts = [int(x) for x in __version__.split('.')[:3] if x.isdigit()]
    while len(v_parts) < 3:
        v_parts.append(0)
    vcode = v_parts[0] * 10000 + v_parts[1] * 100 + v_parts[2]
    res = subprocess.run(
        [sys.executable, str(script), '--out', str(out_apk), '--key', str(key_path),
         '--version-name', __version__, '--version-code', str(max(vcode, 600))],
        capture_output=True, text=True, encoding='utf-8', errors='replace',
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if res.returncode == 0 and valid_apk(out_apk):
        return _apk_meta(out_apk, 'built')
    return None


def _try_download_release():
    """Fetch the verified NXUnboundInstaller APK from configured GitHub Releases."""
    cfg = config.load()
    repo = cfg.get('update_repo') or os.environ.get('NXUNBOUND_UPDATE_REPO') or updater.OFFICIAL_REPO
    channels = []
    pref = (cfg.get('update_channel') or 'stable').strip().lower()
    for ch in (pref, 'prerelease', 'stable'):
        if ch in updater.CHANNELS and ch not in channels:
            channels.append(ch)
    for ch in channels:
        rel = updater.check_updates(repo=repo, channel=ch)
        asset = rel.get('installer_asset') if isinstance(rel, dict) else None
        if asset and asset.get('url') and asset.get('sha256'):
            dl = updater.download_verified_apk(asset['url'], cache_dir(), asset['sha256'], overwrite=True)
            if valid_apk(dl['file']):
                return _apk_meta(dl['file'], 'downloaded')
    return None


def ensure_apk(*, allow_download=True, allow_build=True):
    """Locate or obtain a verified NXUnbound Installer APK."""
    found = locate_apk()
    if found:
        return found
    if allow_download:
        try:
            dl = _try_download_release()
            if dl:
                return dl
        except (OSError, ValueError):
            pass
    if allow_build:
        built = _try_build_local()
        if built:
            return built
    cfg = config.load()
    repo = cfg.get('update_repo') or updater.OFFICIAL_REPO
    raise RuntimeError(
        f'NXUnbound Installer APK was not found locally and could not be downloaded from '
        f'https://github.com/{repo}/releases.'
    )


def save_apk(dest_dir, apk_path=None):
    """Copy the verified NXUnbound Installer APK into `dest_dir`."""
    meta = _apk_meta(apk_path, 'explicit') if apk_path and valid_apk(apk_path) else ensure_apk()
    dest = Path(dest_dir).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / APK_NAME
    if Path(meta['path']).resolve() != target.resolve():
        shutil.copy2(meta['path'], target)
    return _apk_meta(target, 'saved')


def lan_ipv4_addresses():
    """Return likely local LAN IPv4 addresses (default-route interface first)."""
    ips = []
    def add(addr):
        try:
            ip = ipaddress.IPv4Address(addr)
        except ValueError:
            return
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return
        s = str(ip)
        if s not in ips:
            ips.append(s)

    # Primary interface via UDP route probe (no packets transmitted)
    for target in (('1.1.1.1', 80), ('8.8.8.8', 80), ('192.168.1.1', 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            sock.close()

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except OSError:
        pass
    return ips


def _connected_devices(cfg):
    exe = toolchain.find_adb(cfg)
    if not exe:
        return None, []
    try:
        rows = Adb(exe).devices()
    except AdbError:
        return exe, []
    ready = []
    for serial, state, info in rows:
        if state != 'device':
            continue
        model = next((tok[6:].replace('_', ' ') for tok in info.split() if tok.startswith('model:')), serial)
        ready.append({'serial': serial, 'model': model})
    return exe, ready


def _is_installed_on_device(exe, serial):
    try:
        out = Adb(exe, serial).shell(f'pm path {PACKAGE_NAME}', timeout=10)
        return 'package:' in out
    except AdbError:
        return False


def status(device=''):
    """Return current availability of the companion APK, ADB devices, and LAN addresses."""
    cfg = config.load()
    apk = locate_apk()
    exe, devices = _connected_devices(cfg)
    chosen = None
    want = device or cfg.get('device') or ''
    if want:
        chosen = next((d for d in devices if d['serial'] == want), None)
    if not chosen and devices:
        chosen = devices[0]
    installed = _is_installed_on_device(exe, chosen['serial']) if (exe and chosen) else False
    repo = cfg.get('update_repo') or updater.OFFICIAL_REPO
    return {
        'apk': apk,
        'adb_available': bool(exe),
        'devices': devices,
        'device_connected': bool(chosen),
        'device_serial': chosen['serial'] if chosen else '',
        'device_model': chosen['model'] if chosen else '',
        'installed_on_device': installed,
        'lan_ips': lan_ipv4_addresses(),
        'release_url': f'https://github.com/{repo}/releases',
    }


def install_via_adb(device='', apk_path=None):
    """Install NXUnbound Installer APK directly onto a connected Android phone via ADB."""
    meta = _apk_meta(apk_path, 'explicit') if apk_path and valid_apk(apk_path) else ensure_apk()
    cfg = config.load()
    exe = toolchain.find_adb(cfg)
    if not exe:
        raise RuntimeError('adb (Android platform-tools) is not installed. Download tools in Setup and tools or use Wi-Fi QR transfer.')
    try:
        adb = Adb(exe, device or cfg.get('device'))
        adb.pick()
        out = adb.run('install', '-r', meta['path'], timeout=120)
    except AdbError as exc:
        raise RuntimeError(str(exc)) from exc
    return {
        'installed': True,
        'package': PACKAGE_NAME,
        'device': adb.serial,
        'apk': meta,
        'output': out.strip(),
    }


def _landing_html(apk_name, size_bytes, sha256_hex, download_path):
    size_kb = size_bytes / 1024.0
    size_str = f'{size_bytes / (1 << 20):.2f} MB' if size_bytes >= (1 << 20) else f'{size_kb:.0f} KB'
    esc_name = html.escape(apk_name)
    esc_dl = html.escape(download_path, quote=True)
    esc_sha = html.escape(sha256_hex[:16])
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NXUnbound Installer</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; min-height: 100vh; display: flex; align-items: center; justify-content: center;
    padding: 20px; background: #0D0E14; color: #F2F3F8;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }}
  .card {{
    width: 100%; max-width: 420px; background: #161822; border: 1px solid #2A2E40;
    border-radius: 16px; padding: 24px;
  }}
  .brand {{ display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }}
  .logo {{
    width: 44px; height: 44px; border-radius: 11px; background: #161822;
    border: 1.5px solid rgba(139,92,246,0.48); display: flex; align-items: center; justify-content: center;
    flex-shrink: 0;
  }}
  h1 {{ margin: 0; font-size: 20px; }}
  .sub {{ color: #A0A5BA; font-size: 13px; margin-top: 2px; }}
  .meta {{
    background: #1D202D; border: 1px solid #2A2E40; border-radius: 10px;
    padding: 12px 14px; font-size: 13px; color: #A0A5BA; margin: 14px 0 18px;
  }}
  .meta b {{ color: #F2F3F8; }}
  .btn {{
    display: block; width: 100%; text-align: center; text-decoration: none;
    background: #7C3AED; color: #FFFFFF; font-weight: 700; font-size: 16px;
    padding: 14px 18px; border-radius: 10px;
  }}
  ol {{ color: #A0A5BA; font-size: 13.5px; line-height: 1.55; padding-left: 20px; margin: 18px 0 0; }}
  ol li b {{ color: #F2F3F8; }}
</style>
</head>
<body>
  <main class="card">
    <div class="brand">
      <div class="logo">
        <svg width="28" height="28" viewBox="0 0 72 72" aria-hidden="true">
          <g transform="translate(0 4)"><path fill="#A78BFA" d="M17 49 24 15h8l10 19 4-19h9l-7 34h-8L30 30l-4 19z"/></g>
        </svg>
      </div>
      <div>
        <h1>NXUnbound Installer</h1>
        <div class="sub">Local transfer from your PC</div>
      </div>
    </div>
    <div class="meta">
      <div>File: <b>{esc_name}</b></div>
      <div>Size: <b>{size_str}</b> &middot; SHA-256: <b>{esc_sha}&hellip;</b></div>
    </div>
    <a class="btn" href="{esc_dl}">Download APK</a>
    <ol>
      <li>Tap <b>Download APK</b> above.</li>
      <li>Open the downloaded file and tap <b>Install</b> (allow installing apps if Android asks).</li>
      <li>Open any <b>.nxpack</b> game file with NXUnbound Installer.</li>
    </ol>
  </main>
</body>
</html>
""".encode('utf-8')


class ApkShareServer:
    """Scoped local HTTP server that serves only the NXUnbound Installer APK over LAN."""

    def __init__(self, apk_path, *, bind_host='0.0.0.0', port=0, on_download=None):
        self.meta = _apk_meta(apk_path, 'served')
        self.apk_bytes = Path(self.meta['path']).read_bytes()
        self.token = secrets.token_urlsafe(9).replace('-', '').replace('_', '')[:10]
        self.page_path = f'/dl/{self.token}/'
        self.apk_url_path = f'/dl/{self.token}/{APK_NAME}'
        self.page_bytes = _landing_html(APK_NAME, len(self.apk_bytes), self.meta['sha256'], self.apk_url_path)
        self.downloads = 0
        self._lock = threading.Lock()
        self._on_download = on_download
        self._server = None
        self._thread = None
        self.port = port
        self._bind_host = bind_host

    def start(self):
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt, *args):
                return

            def do_HEAD(self):
                self._serve(send_body=False)

            def do_GET(self):
                self._serve(send_body=True)

            def _serve(self, send_body):
                path = self.path.split('?', 1)[0]
                if path in (parent.page_path, parent.page_path.rstrip('/')):
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Content-Length', str(len(parent.page_bytes)))
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    if send_body:
                        self.wfile.write(parent.page_bytes)
                    return
                if path == parent.apk_url_path:
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/vnd.android.package-archive')
                    self.send_header('Content-Disposition', f'attachment; filename="{APK_NAME}"')
                    self.send_header('Content-Length', str(len(parent.apk_bytes)))
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    if send_body:
                        self.wfile.write(parent.apk_bytes)
                        with parent._lock:
                            parent.downloads += 1
                            count = parent.downloads
                        if parent._on_download:
                            try:
                                parent._on_download(count)
                            except Exception:
                                pass
                    return
                self.send_error(404, 'Not found')

        self._server = ThreadingHTTPServer((self._bind_host, self.port), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def url_for(self, ip):
        return f'http://{ip}:{self.port}{self.page_path}'

    def apk_url_for(self, ip):
        return f'http://{ip}:{self.port}{self.apk_url_path}'

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None

    def __enter__(self):
        return self.start()

    def __exit__(self, *_):
        self.stop()

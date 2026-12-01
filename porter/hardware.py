# SPDX-License-Identifier: GPL-3.0-only
# Android device hardware & Vulkan capability detection over ADB (non-root, read-only).
from dataclasses import asdict, dataclass, field
import json
import re


@dataclass
class DeviceCapabilities:
    connected: bool = False
    serial: str = ''
    brand: str = ''
    model: str = ''
    android_version: str = ''
    sdk: int = 0
    soc_manufacturer: str = ''
    soc_model: str = ''
    soc_display: str = ''
    cpu_cores: int = 0
    cpu_topology: str = ''
    cpu_max_ghz: float = 0.0
    ram_total_gb: float = 0.0
    ram_avail_gb: float = 0.0
    gpu_renderer: str = ''
    gpu_vendor: str = 'unknown'       # mali | adreno | xclipse | powervr | nvidia | unknown
    gpu_family: str = ''
    gpu_tier: str = 'unknown'         # mali_flagship | mali_mid | mali_legacy | adreno_flagship | adreno_mid | xclipse | powervr | unknown
    vulkan_api: str = ''
    vulkan_extensions: list[str] = field(default_factory=list)
    driver_version: str = ''
    driver_version_packed: int | None = None
    bc_native: bool | None = None
    display_resolution: str = ''
    display_refresh_hz: float = 0.0
    notes: list = field(default_factory=list)

    def as_dict(self):
        return asdict(self)

    def sanitized_dict(self):
        """Return device metadata safe for public compatibility reports (no serials or personal identifiers)."""
        d = self.as_dict()
        d.pop('serial', None)
        return d

    def summary_line(self):
        if not self.connected:
            return 'No Android device connected'
        parts = []
        if self.model:
            parts.append(f'{self.brand} {self.model}'.strip() if self.brand and self.brand.lower() not in self.model.lower() else self.model)
        if self.gpu_family or self.gpu_renderer:
            parts.append(self.gpu_family or self.gpu_renderer)
        if self.driver_version:
            parts.append(f'Driver {self.driver_version}')
        elif self.vulkan_api:
            parts.append(f'Vulkan {self.vulkan_api}')
        if self.android_version:
            parts.append(f'Android {self.android_version}')
        if self.ram_total_gb:
            parts.append(f'{self.ram_total_gb:.0f} GB RAM')
        return ' · '.join(parts) or 'Connected Android device'


def classify_gpu(renderer, soc=''):
    """Classify GPU vendor, family name, tier, driver hint, and native BC texture support.

    Never assumes all Mali GPUs perform identically or share the same hardware generation.
    """
    r = (renderer or '').strip()
    rl = r.lower()
    sl = (soc or '').lower()
    driver = ''
    m_drv = re.search(r'(?:r\d+p\d+|v@[\d.]+|\b5[0-9]\.\d+\.\d+|\b4[0-9]\.\d+\.\d+|\b\d+\.\d+\.\d+)', r)
    if m_drv:
        driver = m_drv.group(0)

    if 'mali' in rl or 'immortalis' in rl:
        m = re.search(r'((?:Immortalis|Mali)[-\s][A-Za-z0-9\-]+(?:\s+MC\d+)?)', r, re.I)
        family = m.group(1) if m else 'ARM Mali'
        fl = family.lower()
        if any(k in fl for k in ('g1-ultra', 'g925', 'g920', 'g720', 'immortalis-g715')):
            tier = 'mali_flagship'
        elif any(k in fl for k in ('g715', 'g710', 'g615', 'g610', 'g510', 'g78', 'g77', 'g68')):
            tier = 'mali_mid'
        elif any(k in fl for k in ('g57', 'g52', 'g51', 'g31', 'g76', 'g72', 'g71', 'g310', 't8', 't7')):
            tier = 'mali_legacy'
        else:
            tier = 'unknown'
        return 'mali', family, tier, driver, False

    if 'adreno' in rl:
        m = re.search(r'(Adreno\s*(?:\(TM\)\s*)?\d+\w*)', r, re.I)
        family = re.sub(r'\s+', ' ', m.group(1)).replace('(TM) ', '') if m else 'Qualcomm Adreno'
        num_m = re.search(r'(\d{3})', family)
        num = int(num_m.group(1)) if num_m else 0
        tier = 'adreno_flagship' if num >= 730 else 'adreno_mid'
        return 'adreno', family, tier, driver, True

    if 'xclipse' in rl or 'samsung' in rl and 'rdna' in rl:
        m = re.search(r'(Xclipse\s*\d+)', r, re.I)
        family = m.group(1) if m else 'Samsung Xclipse'
        return 'xclipse', family, 'xclipse', driver, True

    if 'powervr' in rl or 'imagination' in rl:
        m = re.search(r'(PowerVR\s*[A-Za-z0-9\-]+)', r, re.I)
        family = m.group(1) if m else 'PowerVR'
        return 'powervr', family, 'powervr', driver, False

    if 'nvidia' in rl or 'tegra' in rl or 'tegra' in sl:
        return 'nvidia', r or 'NVIDIA Tegra', 'unknown', driver, True

    return 'unknown', r or 'Unknown GPU', 'unknown', driver, None


def parse_cpu_topology(freq_lines):
    """Parse per-CPU max kHz lines into (total_cores, topology_str, max_ghz)."""
    khz = []
    for ln in (freq_lines or '').splitlines():
        s = ln.strip()
        if s.isdigit():
            khz.append(int(s))
    if not khz:
        return 0, '', 0.0
    counts = {}
    for f in khz:
        counts[f] = counts.get(f, 0) + 1
    clusters = [str(counts[f]) for f in sorted(counts, reverse=True)]
    max_ghz = round(max(khz) / 1_000_000.0, 2)
    return len(khz), '+'.join(clusters), max_ghz


def parse_meminfo(meminfo_text):
    """Parse /proc/meminfo into (total_gb, avail_gb)."""
    tot = avail = 0
    for ln in (meminfo_text or '').splitlines():
        if ln.startswith('MemTotal:'):
            m = re.search(r'(\d+)', ln)
            if m:
                tot = int(m.group(1))
        elif ln.startswith('MemAvailable:'):
            m = re.search(r'(\d+)', ln)
            if m:
                avail = int(m.group(1))
    return round(tot / (1024 * 1024), 1) if tot else 0.0, round(avail / (1024 * 1024), 1) if avail else 0.0


def parse_vulkan_version(features_text):
    """Extract Vulkan API version (e.g. '1.3.0') from `pm list features` output."""
    m = re.search(r'android\.hardware\.vulkan\.version=(\d+)', features_text or '')
    if not m:
        return ''
    return _vk_version(int(m.group(1)))


def _vk_version(v):
    v = _vk_uint(v)
    return f'{(v >> 22) & 0x7F}.{(v >> 12) & 0x3FF}.{v & 0xFFF}' if v else ''


def _vk_uint(value):
    # AOSP vkjson can serialize Vulkan's uint32 fields as JSON doubles.
    if type(value) in (int, float) and 0 <= value <= 0xFFFFFFFF and int(value) == value:
        return int(value)
    return None


def parse_vkjson(raw, renderer=''):
    """Select the Android Vulkan GPU, preferring the renderer's vendor when several exist."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    devices = data.get('devices', []) if isinstance(data, dict) else data
    if not isinstance(devices, list):
        return {}
    candidates = []
    for d in devices:
        p = d.get('properties') if isinstance(d, dict) else None
        if not isinstance(p, dict) or not p.get('deviceName') or p.get('deviceType') in (0, 4):
            continue
        candidates.append(d)
    if not candidates:
        return {}
    vendor = classify_gpu(renderer)[0]
    matches = [d for d in candidates if classify_gpu(d['properties']['deviceName'])[0] == vendor]
    return matches[0] if len(matches) == 1 else candidates[0] if len(candidates) == 1 else {}


def parse_display_info(wm_size_text, display_dump_text=''):
    res = ''
    m = re.search(r'Override\s+size:\s*(\d+x\d+)', wm_size_text or '') or re.search(r'Physical\s+size:\s*(\d+x\d+)', wm_size_text or '')
    if m:
        res = m.group(1)
    hz = 0.0
    m_hz = re.search(r'(?:refreshRate|fps)=([\d.]+)', display_dump_text or '')
    if m_hz:
        try:
            hz = round(float(m_hz.group(1)), 1)
        except ValueError:
            hz = 0.0
    return res, hz


def probe_device(adb):
    """Inspect a connected Android device via Adb. Returns DeviceCapabilities."""
    caps = DeviceCapabilities(connected=True, serial=adb.serial or '')
    from porter.adb import AdbError

    def shell(command):
        try:
            return adb.shell(command, check=False, timeout=5, retries=1)
        except AdbError:
            return ''

    names = ('ro.product.brand', 'ro.product.model', 'ro.build.version.release', 'ro.build.version.sdk',
             'ro.soc.manufacturer', 'ro.soc.model', 'ro.hardware', 'ro.board.platform')
    values = dict(re.findall(r'^([\w.]+)=(.*)$', shell('for p in ' + ' '.join(names)
                             + '; do printf "%s=%s\\n" "$p" "$(getprop "$p")"; done'), re.M))
    caps.brand, caps.model, caps.android_version, sdk = (values.get(k, '').strip() for k in names[:4])
    caps.sdk = int(sdk) if sdk.isdigit() else 0
    caps.soc_manufacturer = values.get('ro.soc.manufacturer') or values.get('ro.hardware', '')
    caps.soc_model = values.get('ro.soc.model') or values.get('ro.board.platform', '')
    caps.soc_display = ' '.join(p for p in (caps.soc_manufacturer, caps.soc_model) if p).strip()

    # CPU topology (non-root readable on Android)
    freqs = shell('cat /sys/devices/system/cpu/cpu[0-9]*/cpufreq/cpuinfo_max_freq 2>/dev/null')
    cores, topo, max_ghz = parse_cpu_topology(freqs)
    if not cores:
        nc = shell('nproc 2>/dev/null').strip()
        if nc.isdigit():
            cores = int(nc)
    caps.cpu_cores, caps.cpu_topology, caps.cpu_max_ghz = cores, topo, max_ghz

    # RAM
    mem = shell('grep -E "^(MemTotal|MemAvailable):" /proc/meminfo 2>/dev/null')
    caps.ram_total_gb, caps.ram_avail_gb = parse_meminfo(mem)

    # GPU & Vulkan
    gles = shell('dumpsys SurfaceFlinger 2>/dev/null | grep -m1 "^GLES:"').strip().removeprefix('GLES:').strip()
    vk = parse_vkjson(shell('cmd gpu vkjson 2>/dev/null'), gles)
    props = vk.get('properties', {})
    caps.gpu_renderer = props.get('deviceName') or gles
    vendor, family, tier, _, _ = classify_gpu(caps.gpu_renderer, caps.soc_display)
    caps.gpu_vendor, caps.gpu_family, caps.gpu_tier = vendor, family, tier
    features = vk.get('features') or {}
    if features.get('textureCompressionBC') in (0, 1):
        caps.bc_native = bool(features['textureCompressionBC'])
    caps.vulkan_extensions = sorted({e['extensionName'] for e in vk.get('extensions', [])
                                     if isinstance(e, dict) and isinstance(e.get('extensionName'), str)})
    packed = _vk_uint(props.get('driverVersion'))
    if packed:
        caps.driver_version_packed = packed
        caps.driver_version = _vk_version(packed) if vendor == 'mali' else f'0x{packed:08x}'
    caps.vulkan_api = _vk_version(props.get('apiVersion')) or parse_vulkan_version(
        shell('pm list features 2>/dev/null | grep vulkan'))

    # Display
    wm = shell('wm size 2>/dev/null')
    disp = shell('dumpsys display 2>/dev/null | grep -m1 -E "refreshRate=|fps="')
    caps.display_resolution, caps.display_refresh_hz = parse_display_info(wm, disp)

    if not vk:
        caps.notes.append('The Android Vulkan probe did not expose a unique GPU. Some capabilities may be unavailable.')
    return caps


def detect_connected(adb_exe, serial=''):
    """Connect via adb_exe (or return disconnected DeviceCapabilities without raising on missing device)."""
    from porter.adb import Adb, AdbError
    if not adb_exe:
        return DeviceCapabilities(connected=False, notes=['Android platform-tools (adb) not configured yet.'])
    try:
        adb = Adb(adb_exe, serial=serial or None, log=lambda _: None)
        adb.pick()
        return probe_device(adb)
    except AdbError as e:
        return DeviceCapabilities(connected=False, notes=[str(e)])

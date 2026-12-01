# SPDX-License-Identifier: GPL-3.0-only
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from porter import diagnostics, hardware, recommend


class FakeAdb:
    def __init__(self, remote_files=None, props=None):
        self.serial = 'FAKE-SERIAL-12345'
        self.remote_files = dict(remote_files or {})
        self.pushed = {}
        self.props = props or {
            'ro.product.brand': 'Redmi',
            'ro.product.model': 'Note 14 Pro',
            'ro.build.version.release': '15',
            'ro.build.version.sdk': '35',
            'ro.soc.manufacturer': 'Mediatek',
            'ro.soc.model': 'MT6878T',
        }

    def read_text(self, remote):
        return self.remote_files.get(remote, '')

    def shell(self, cmd, check=True, timeout=10, retries=1):
        if 'wc -c' in cmd:
            lines = []
            for path, content in self.remote_files.items():
                name = path.rsplit('/', 1)[-1]
                if path in cmd or name in cmd:
                    lines.append(f'{name}\t{len(content.encode("utf-8"))}')
            return '\n'.join(lines)
        if 'getprop' in cmd:
            return '\n'.join(f'{k}={v}' for k, v in self.props.items())
        if 'cpuinfo_max_freq' in cmd:
            return '\n'.join(['2000000'] * 4 + ['2600000'] * 4)
        if '/proc/meminfo' in cmd:
            return 'MemTotal:       8388608 kB\nMemAvailable:   4194304 kB\n'
        if 'vkjson' in cmd:
            return json.dumps({
                'devices': [{
                    'properties': {
                        'deviceName': 'Mali-G615 MC2',
                        'deviceType': 1,
                        'apiVersion': (1 << 22) | (3 << 12),
                        'driverVersion': (47 << 22) | (0 << 12),
                    },
                    'features': {'textureCompressionBC': 0},
                    'extensions': [{'extensionName': 'VK_KHR_timeline_semaphore'}],
                }]
            })
        if 'wm size' in cmd:
            return 'Physical size: 1220x2712'
        if 'dumpsys display' in cmd:
            return 'refreshRate=120.0'
        return ''

    def run(self, *args, timeout=60):
        if args[0] == 'push':
            src, dst = Path(args[1]), args[2]
            text = src.read_text(encoding='utf-8')
            self.remote_files[dst] = text
            self.pushed[dst] = text
        elif args[0] == 'pull':
            src, dst = args[1], Path(args[2])
            if src in self.remote_files:
                dst.write_text(self.remote_files[src], encoding='utf-8')


class DiagnosticsTests(unittest.TestCase):
    def test_env_with_recorder_toggle(self):
        base = 'DM_FPS_PIN=60\nDM_VK_MT_REPLAY=0\n'
        on = diagnostics.env_with_recorder(base, True)
        self.assertTrue(diagnostics.recorder_enabled(on))
        self.assertIn('DM_VK_RECORDER=1', on)
        self.assertIn('DM_FPS_PIN=60', on)

        # Idempotent when enabled twice
        on2 = diagnostics.env_with_recorder(on, True)
        self.assertEqual(on2.count('DM_VK_RECORDER='), 1)

        # Clean removal when disabled
        off = diagnostics.env_with_recorder(on2, False)
        self.assertFalse(diagnostics.recorder_enabled(off))
        self.assertNotIn('DM_VK_RECORDER', off)
        self.assertIn('DM_FPS_PIN=60', off)

    def test_set_recorder_and_status(self):
        pkg = 'org.nx2a.testgame'
        root = f'/sdcard/Android/data/{pkg}/files'
        adb = FakeAdb({f'{root}/env.txt': 'DM_FPS_PIN=30\n'})
        res = diagnostics.set_recorder(adb, pkg, True)
        self.assertTrue(res['recorder_enabled'])
        st = diagnostics.get_status(adb, pkg)
        self.assertTrue(st['recorder_enabled'])
        self.assertIn('env.txt', st['files'])

        res_off = diagnostics.set_recorder(adb, pkg, False)
        self.assertFalse(res_off['recorder_enabled'])
        self.assertFalse(diagnostics.get_status(adb, pkg)['recorder_enabled'])

    def test_export_bundle_sanitizes_serial_and_pulls_recorder_logs(self):
        pkg = 'org.nx2a.testgame'
        root = f'/sdcard/Android/data/{pkg}/files'
        adb = FakeAdb({
            f'{root}/env.txt': 'DM_VK_RECORDER=1\n',
            f'{root}/perf_recorder_summary.txt': 'frames=1200 drops=2\n',
            f'{root}/perf_recorder.tsv': 'frame\tms\n1\t16.6\n',
            f'{root}/log.txt': 'boot ok\n',
        })
        with tempfile.TemporaryDirectory() as td:
            out = diagnostics.export_bundle(adb, pkg, Path(td), as_zip=True)
            folder = Path(out['folder'])
            self.assertTrue(folder.is_dir())
            self.assertTrue(Path(out['zip']).is_file())
            self.assertTrue(out['recorder_enabled'])
            self.assertEqual(sorted(out['pulled_files']), ['env.txt', 'log.txt', 'perf_recorder.tsv', 'perf_recorder_summary.txt'])

            caps_json = json.loads((folder / 'device_capabilities.json').read_text(encoding='utf-8'))
            self.assertNotIn('serial', caps_json)
            self.assertEqual(caps_json['gpu_family'], 'Mali-G615 MC2')
            self.assertEqual(caps_json['gpu_tier'], 'mali_mid')
            self.assertEqual(caps_json['cpu_topology'], '4+4')

            summary = (folder / 'diagnostics_summary.txt').read_text(encoding='utf-8')
            self.assertIn('Mali-G615 MC2', summary)
            self.assertIn('frames=1200 drops=2', summary)
            self.assertNotIn('FAKE-SERIAL-12345', summary)

    def test_dimensity_7400_ultra_and_legacy_mali_recommendations(self):
        # Dimensity 7400 Ultra + Mali-G615 MC2
        v, fam, tier, _, bc = hardware.classify_gpu('Mali-G615 MC2', 'Mediatek MT6878T')
        self.assertEqual((v, fam, tier, bc), ('mali', 'Mali-G615 MC2', 'mali_mid', False))

        # Older Mali GPUs get safe mali_legacy fallbacks
        for older in ('Mali-G57 MC2', 'Mali-G52', 'Mali-G51', 'Mali-G31', 'Mali-G76', 'Mali-G72', 'Mali-G71', 'Mali-G310'):
            v2, _, tier2, _, bc2 = hardware.classify_gpu(older)
            self.assertEqual((v2, tier2, bc2), ('mali', 'mali_legacy', False), msg=older)


if __name__ == '__main__':
    unittest.main()

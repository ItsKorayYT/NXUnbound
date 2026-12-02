# SPDX-License-Identifier: GPL-3.0-only
# Unit and integration tests for NXUnbound pre-release features:
#   - Hardware capability detection & GPU architecture classification (porter.hardware)
#   - Hardware-aware recommendations, presets, and Phase 4 Mali override warnings (porter.recommend)
#   - End-to-end configuration propagation into env.txt, settings.txt, and nx2a-data.json (porter.datapack)
#   - Compatibility database separation (Upstream/Adreno vs NXUnbound/Mali) & sanitized report export (porter.compat)
#   - Update checker, version comparison, and pure-JSON compat metadata verification (porter.updater)
#   - Offline upstream synchronization analyzer (devtools.upstream_sync)
import hashlib, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from porter import compat, hardware, pipeline, recommend, updater
from devtools import upstream_sync


class TestHardwareClassification(unittest.TestCase):
    def test_gpu_tiers_do_not_treat_all_mali_identically(self):
        # classify_gpu returns (vendor, family, tier, note, bc_native)
        self.assertEqual(hardware.classify_gpu('Mali-G1-Ultra MC12')[0:3:2], ('mali', 'mali_flagship'))
        self.assertEqual(hardware.classify_gpu('Immortalis-G925 MC12')[0:3:2], ('mali', 'mali_flagship'))
        self.assertEqual(hardware.classify_gpu('Mali-G715 MC7')[0:3:2], ('mali', 'mali_mid'))
        self.assertEqual(hardware.classify_gpu('Mali-G610 MC6')[0:3:2], ('mali', 'mali_mid'))
        self.assertEqual(hardware.classify_gpu('Mali-G57 MC2')[0:3:2], ('mali', 'mali_legacy'))
        self.assertEqual(hardware.classify_gpu('Adreno (TM) 830')[0:3:2], ('adreno', 'adreno_flagship'))
        self.assertEqual(hardware.classify_gpu('Adreno (TM) 660')[0:3:2], ('adreno', 'adreno_mid'))
        self.assertEqual(hardware.classify_gpu('Samsung Xclipse 940')[0:3:2], ('xclipse', 'xclipse'))
        self.assertEqual(hardware.classify_gpu('PowerVR Rogue GE8320')[0:3:2], ('powervr', 'powervr'))

    def test_cpu_mem_vulkan_parsers(self):
        cores, topo_str, max_ghz = hardware.parse_cpu_topology(
            '2000000\n2000000\n2000000\n2000000\n3300000\n3300000\n3300000\n4210000\n'
        )
        self.assertEqual(cores, 8)
        self.assertAlmostEqual(max_ghz, 4.21, places=2)
        self.assertEqual(topo_str, '1+3+4')

        total_gb, avail_gb = hardware.parse_meminfo('MemTotal:       16777216 kB\nMemAvailable:    8388608 kB\n')
        self.assertAlmostEqual(total_gb, 16.0, places=1)
        self.assertAlmostEqual(avail_gb, 8.0, places=1)

        self.assertEqual(hardware.parse_vulkan_version('feature:android.hardware.vulkan.version=4198400'), '1.1.0')
        res, hz = hardware.parse_display_info('Physical size: 1260x2800', 'refreshRate=120.00')
        self.assertEqual(res, '1260x2800')
        self.assertEqual(hz, 120.0)

    def test_sanitized_dict_strips_serial(self):
        caps = hardware.DeviceCapabilities(
            connected=True,
            serial='SECRET-DEVICE-SERIAL-1234',
            model='X300 Pro',
            gpu_renderer='Mali-G1-Ultra MC12',
            gpu_vendor='mali',
            gpu_tier='mali_flagship',
        )
        san = caps.sanitized_dict()
        self.assertNotIn('serial', san)
        self.assertNotIn('SECRET-DEVICE-SERIAL-1234', json.dumps(san))

    def test_vulkan_json_uses_hardware_device_properties(self):
        hardware_gpu = dict(properties=dict(deviceName='Mali-G1-Ultra MC12', deviceType=1.0,
                                             apiVersion=4206897.0, driverVersion=226496512.0),
                            features=dict(textureCompressionBC=0.0),
                            extensions=[dict(extensionName='VK_KHR_driver_properties')])
        software_gpu = dict(properties=dict(deviceName='SwiftShader', deviceType=4.0))
        adb = mock.Mock(serial='test-device')
        adb.shell.side_effect = lambda command, **kw: {
            'cmd gpu vkjson 2>/dev/null': json.dumps({'devices': [software_gpu, hardware_gpu]}),
            'grep -E "^(MemTotal|MemAvailable):" /proc/meminfo 2>/dev/null': 'MemTotal: 16777216 kB\nMemAvailable: 8388608 kB',
        }.get(command, '')
        caps = hardware.probe_device(adb)
        self.assertEqual(caps.gpu_family, 'Mali-G1-Ultra MC12')
        self.assertEqual(caps.vulkan_api, '1.3.305')
        self.assertEqual(caps.driver_version, '54.1.0')
        self.assertEqual(caps.driver_version_packed, 0xd801000)
        self.assertIs(caps.bc_native, False)
        self.assertEqual(caps.vulkan_extensions, ['VK_KHR_driver_properties'])
        self.assertEqual(caps.ram_avail_gb, 8)


class TestRecommendationsAndPresets(unittest.TestCase):
    def _mali_flagship(self):
        return hardware.DeviceCapabilities(
            connected=True,
            model='Test Mali Flagship',
            soc_display='MT6993',
            soc_model='MT6993',
            gpu_renderer='Mali-G1-Ultra MC12',
            gpu_vendor='mali',
            gpu_tier='mali_flagship',
            android_version='16',
            sdk=36,
            vulkan_api='1.3.0',
            driver_version_packed=0xd801000,
            ram_total_gb=16.0,
            display_refresh_hz=120.0,
        )

    def _mali_legacy(self):
        return hardware.DeviceCapabilities(
            connected=True,
            model='Budget Mali',
            gpu_renderer='Mali-G57 MC2',
            gpu_vendor='mali',
            gpu_tier='mali_legacy',
            android_version='13',
            vulkan_api='1.1.0',
            ram_total_gb=6.0,
        )

    def _adreno_flagship(self):
        return hardware.DeviceCapabilities(
            connected=True,
            model='Snapdragon Flagship',
            gpu_renderer='Adreno (TM) 830',
            gpu_vendor='adreno',
            gpu_tier='adreno_flagship',
            android_version='15',
            vulkan_api='1.3.0',
            ram_total_gb=16.0,
        )

    def test_mali_flagship_verified_kirby_presets(self):
        rec = recommend.recommend(self._mali_flagship(), title_id='01006B601380E000', preset='recommended', game_version='v0')
        self.assertTrue(any(d['eligible'] for d in rec['runtime_defaults']))
        self.assertTrue(rec['matches_verified_run'])
        self.assertEqual(rec['settings']['mode'], 'docked')
        self.assertFalse(rec['settings']['mt_replay'])

        perf = recommend.recommend(self._mali_flagship(), title_id='01006B601380E000', preset='performance', game_version='v0')
        self.assertEqual(perf['settings']['mode'], 'docked')
        self.assertFalse(perf['settings']['fps60'])
        self.assertEqual(perf['settings']['fps_pin'], 60)

        batt = recommend.recommend(self._mali_flagship(), title_id='01006B601380E000', preset='battery')
        self.assertEqual(batt['settings']['mode'], 'handheld')
        self.assertEqual(batt['settings']['fps_pin'], 30)
        self.assertFalse(batt['settings']['fps60'])

    def test_mali_legacy_does_not_force_flagship_or_experimental_settings(self):
        rec = recommend.recommend(self._mali_legacy(), title_id='01006B601380E000', preset='recommended')
        self.assertEqual(rec['settings']['mode'], 'handheld')
        self.assertEqual(rec['settings']['fps_pin'], 0)
        self.assertFalse(rec['settings']['mt_replay'])
        self.assertEqual(rec['settings']['super_res'], 'off')

    def test_phase4_mali_override_warnings(self):
        rec = recommend.recommend(
            self._mali_flagship(),
            title_id='01006B601380E000',
            preset='custom',
            current_gui={'mt_replay': True, 'driver': '/tmp/libvulkan_freedreno.so'},
        )
        self.assertTrue(any('mt_replay' in w.lower() or 'multithread' in w.lower() for w in rec['warnings']))
        self.assertTrue(any('driver' in w.lower() or 'turnip' in w.lower() or 'adreno' in w.lower() for w in rec['warnings']))

    def test_adreno_and_disconnected_defaults(self):
        adreno = recommend.recommend(self._adreno_flagship(), title_id='0100000000010000', preset='recommended')
        self.assertFalse(any(d['eligible'] for d in adreno['runtime_defaults']))
        self.assertEqual(adreno['settings']['mode'], 'auto')

        offline = recommend.recommend(hardware.DeviceCapabilities(connected=False), title_id='0100000000010000', preset='recommended')
        self.assertFalse(offline['device']['connected'])
        self.assertFalse(offline['settings']['mt_replay'])
        self.assertEqual(offline['settings']['vulkan_driver'], 'system')

    def test_other_flagship_driver_or_game_build_cannot_inherit_verified_run(self):
        for changes, version in (({'gpu_renderer': 'Immortalis-G925 MC12'}, 'v0'),
                                 ({'driver_version_packed': 0xd801001}, 'v0'),
                                 ({}, 'v65536')):
            with self.subTest(changes=changes, version=version):
                caps = self._mali_flagship()
                for key, value in changes.items():
                    setattr(caps, key, value)
                rec = recommend.recommend(caps, '01006B601380E000', 'performance', game_version=version)
                self.assertFalse(rec['matches_verified_run'])
                self.assertEqual(rec['settings']['fps_pin'], 0)
                self.assertFalse(rec['settings']['fps60'])


class TestConfigPropagation(unittest.TestCase):
    def test_port_resolves_preset_and_writes_runtime_configuration(self):
        from porter.cli import _parser

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            # Digimon's inherited Android profile opts in to threaded replay and Turnip.
            tid = '010062E01FE0C000'
            base = td / f'Fixture [{tid}][v0].nsp'
            base.touch()
            update = td / 'Fixture [v262144].nsp'
            update.touch()
            args = _parser().parse_args(['port', str(td), '--preset', 'battery', '--device', 'fixture'])
            port = pipeline.Port(pipeline.Options.from_args(args, out=td))
            port.driver_system = False
            port.env = {}
            caps = hardware.DeviceCapabilities(connected=True, serial='fixture', gpu_vendor='mali',
                                               gpu_tier='mali_mid', vulkan_api='1.3.0')
            with mock.patch.object(hardware, 'detect_connected', return_value=caps) as detect, \
                 mock.patch.object(pipeline.nsp, 'scan_nsps', return_value=(int(tid, 16), dict(base=base, updates=[(262144, update)], dlc=[]))), \
                 mock.patch.object(port, 'check_space'):
                port.inputs()
            self.assertEqual(detect.call_args.args[1], 'fixture')
            self.assertTrue(port.driver_system)
            port.game, port.app_name, port.display, port.lang, port.languages = td, 'Fixture', 'Fixture', 'en-US', ()
            port.patched = port.dmsv = port.aoc = port.sysdata = None
            port.fps_unlock()
            with mock.patch.object(port, 'button_font', return_value=([], {})):
                port.data()
            env_txt = (port.data_path / 'env.txt').read_text(encoding='utf-8')
            set_txt = (port.data_path / 'settings.txt').read_text(encoding='utf-8')
            manifest = json.loads((port.data_path / 'nx2a-data.json').read_text(encoding='utf-8'))
            self.assertIn('DM_FPS_PIN=30', env_txt)
            self.assertIn('docked=0', set_txt)
            self.assertIn('sr=0', set_txt)
            self.assertEqual([line for line in env_txt.splitlines() if line.startswith('DM_VK_MT_REPLAY=')],
                             ['DM_VK_MT_REPLAY=1', 'DM_VK_MT_REPLAY=0'])
            self.assertNotIn('DM_VK_EARLY_KICK=', env_txt)
            self.assertNotIn('DM_VK_BC_GPU=', env_txt)
            self.assertEqual(manifest['preset'], 'battery')


class TestCompatibilityDatabase(unittest.TestCase):
    def test_upstream_adreno_never_marked_verified_mali(self):
        kirby = compat.detail('01006B601380E000')
        self.assertIsNotNone(kirby)
        self.assertTrue(kirby['has_nxunbound_verification'])
        self.assertEqual(kirby['mali_status'], 'verified_playable')
        self.assertEqual(kirby['adreno_status'], 'untested')
        self.assertEqual(kirby['upstream_adreno_status'], 'playable')
        self.assertEqual(kirby['upstream_readme']['tests'][0]['gpu'], 'Adreno 740')
        self.assertIn('Mali-G1-Ultra', kirby['tested_gpu'])

        odyssey = compat.detail('0100000000010000')
        self.assertIsNotNone(odyssey)
        self.assertEqual(odyssey['upstream_status'], 'playable')
        self.assertFalse(odyssey['has_nxunbound_verification'])
        self.assertEqual(odyssey['mali_status'], 'untested')
        self.assertEqual(odyssey['tested_device'], '')
        self.assertEqual(odyssey['tested_resolution_fps'], '')

    def test_sanitized_report_scrubs_private_info(self):
        caps = hardware.DeviceCapabilities(
            connected=True,
            serial='SECRET-SERIAL-999',
            model='SECRET-SERIAL-999',
            gpu_renderer='Mali-G1-Ultra MC12',
            gpu_vendor='mali',
            gpu_tier='mali_flagship',
            notes=['Synthetic fixture: C:\\Users\\example-tester\\Games\\fixture.nsp on 192.168.1.42 by user@example.com'],
        )
        md = compat.export_report('01006B601380E000', device_caps=caps, fmt='markdown')
        self.assertNotIn('SECRET-SERIAL-999', md)
        self.assertNotIn('example-tester', md)
        self.assertNotIn('192.168.1.42', md)
        self.assertNotIn('user@example.com', md)

        js = compat.export_report('01006B601380E000', device_caps=caps, fmt='json')
        parsed = json.loads(js)
        self.assertEqual(parsed['title_id'], '01006B601380E000')
        self.assertIn('Dimensity 9500', parsed['tested_device'])
        self.assertEqual(parsed['connected_device'], {'gpu_vendor': 'mali'})
        self.assertNotIn('SECRET-SERIAL-999', json.dumps(parsed))
        self.assertNotIn('example-tester', json.dumps(parsed))


class TestUpdaterAndCompatMetadata(unittest.TestCase):
    def test_version_compare_and_release_channel_selection(self):
        self.assertLess(compat.parse_version_tuple('0.5.0-rc1'), compat.parse_version_tuple('0.5.0'))
        self.assertLess(compat.parse_version_tuple('0.5.0'), compat.parse_version_tuple('0.5.1'))
        self.assertLess(compat.parse_version_tuple('0.5.0-rc2'), compat.parse_version_tuple('0.5.0-rc10'))
        self.assertLess(compat.parse_version_tuple('0.5.0-2'), compat.parse_version_tuple('0.5.0-alpha'))
        releases = [
            {'tag_name': 'v0.6.0-rc1', 'prerelease': True, 'draft': False, 'body': 'RC', 'assets': []},
            {'tag_name': 'v0.5.0', 'prerelease': False, 'draft': False, 'body': 'Stable', 'assets': []},
            {'tag_name': 'v0.7.0', 'prerelease': False, 'draft': True, 'body': 'Draft', 'assets': []},
        ]
        stable = updater.select_release(releases, current_version='0.5.0-rc1', channel='stable')
        self.assertEqual(stable['latest_version'], '0.5.0')
        self.assertTrue(stable['update_available'])
        pre = updater.select_release(releases, current_version='0.5.0-rc1', channel='prerelease')
        self.assertEqual(pre['latest_version'], '0.6.0-rc1')
        self.assertTrue(pre['update_available'])

    def test_compat_metadata_validation_and_sha256(self):
        bundled_payload = {
            'schema_version': 1,
            'updated_at': '2026-01-01',
            'database_version': '2026.01.01-1',
            'min_runtime_version': '0.5.0-rc1',
            'entries': {
                '01006B601380E000': {
                    'mali_status': 'verified_playable',
                    'tested_gpu': 'Mali-G1-Ultra MC12',
                }
            },
        }
        payload = {
            'schema_version': 1,
            'updated_at': '2026-01-01',
            'database_version': '2026.01.01-2',
            'min_runtime_version': '0.5.0-rc1',
            'entries': {
                '01006B601380E000': {
                    'mali_status': 'verified_playable',
                    'tested_gpu': 'Mali-G1-Ultra MC12',
                }
            },
        }
        raw = json.dumps(payload).encode('utf-8')
        good_sha = hashlib.sha256(raw).hexdigest()

        with tempfile.TemporaryDirectory() as tmp:
            bundled = Path(tmp) / 'bundled_compat.json'
            bundled.write_text(json.dumps(bundled_payload), encoding='utf-8')
            dest = Path(tmp) / 'nxunbound_compat.json'
            with mock.patch.object(compat, 'BUNDLED_DB', bundled), mock.patch.object(compat, 'user_compat_path', return_value=dest):
                res = updater.apply_compat_metadata_bytes(raw, expected_sha256=good_sha, current_runtime='0.5.0-rc1')
                self.assertEqual(res['sha256'], good_sha)
                self.assertTrue(dest.is_file())
                self.assertEqual(compat.load_nxunbound_db()['loaded_from'], 'user_override')
                with self.assertRaises(ValueError):
                    updater.apply_compat_metadata_bytes(raw, good_sha)

                # Bad SHA-256 must be rejected
                with self.assertRaises(ValueError):
                    updater.apply_compat_metadata_bytes(raw, expected_sha256='0' * 64, current_runtime='0.5.0-rc1')

                # Newer min_runtime_version must be rejected
                future = dict(payload, min_runtime_version='9.9.0')
                future_raw = json.dumps(future).encode('utf-8')
                with self.assertRaises(ValueError):
                    updater.apply_compat_metadata_bytes(
                        future_raw,
                        expected_sha256=hashlib.sha256(future_raw).hexdigest(),
                        current_runtime='0.5.0-rc1',
                    )
                unsafe = dict(payload, entries={'01006B601380E000': {'recommended_config': {'fps60': True}}})
                with self.assertRaises(ValueError):
                    compat.validate_compat_payload(unsafe)
                dest.write_text(json.dumps({'sha256': good_sha, 'payload': raw.decode() + ' '}), encoding='utf-8')
                self.assertEqual(compat.load_nxunbound_db()['loaded_from'], 'bundled')

                # Unexpected top-level key must be rejected (strict pure-JSON schema)
                bad_schema = dict(payload, script='evil()')
                bad_raw = json.dumps(bad_schema).encode('utf-8')
                with self.assertRaises(ValueError):
                    updater.apply_compat_metadata_bytes(
                        bad_raw,
                        expected_sha256=hashlib.sha256(bad_raw).hexdigest(),
                        current_runtime='0.5.0-rc1',
                    )

    def test_verified_release_assets_and_independent_metadata(self):
        repo = 'example/NXUnbound'
        archive = 'nxunbound-v0.5.0-windows-x64.zip'
        sha = hashlib.sha256(b'fixture').hexdigest()
        def asset(tag, name, digest):
            return {'name': name, 'browser_download_url': f'https://github.com/{repo}/releases/download/{tag}/{name}',
                    'digest': digest}
        releases = [
            {'tag_name': 'compat-2026.11.29-10', 'assets': [asset('compat-2026.11.29-10', updater.METADATA_NAME, f'sha256:{sha}')]},
            {'tag_name': 'v0.5.0', 'assets': [asset('v0.5.0', archive, f'sha256:{sha}')], 'body': 'Release notes'},
            {'tag_name': 'nightly', 'assets': []},
        ]
        res = updater.select_release(releases, repo=repo, platform_tag='windows-x64')
        self.assertEqual(res['asset']['sha256'], sha)
        self.assertEqual(res['compat_asset']['database_version'], '2026.11.29-10')
        self.assertEqual(res['changelog'], 'Release notes')
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                updater.download_verified_release(res['asset']['url'], tmp)
            with mock.patch.object(updater, '_open', side_effect=lambda *args: io.BytesIO(b'fixture')):
                with self.assertRaises(ValueError):
                    updater.download_verified_release(res['asset']['url'], tmp, '0' * 64)
                self.assertFalse(list(Path(tmp).iterdir()))
                download = updater.download_verified_release(res['asset']['url'], tmp, sha)
                self.assertTrue(download['verified'])
                with self.assertRaises(FileExistsError):
                    updater.download_verified_release(res['asset']['url'], tmp, sha)
                self.assertEqual((Path(tmp) / archive).read_bytes(), b'fixture')


class TestUpstreamSyncAnalyzer(unittest.TestCase):
    def test_clean_profile_candidate_and_conflicted_vulkan_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                return subprocess.run(['git', '-C', tmp, *args], text=True, capture_output=True, check=True).stdout.strip()

            def write(path, content):
                file = root / path
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(content, encoding='utf-8')
                git('add', '--', path)

            git('init', '-b', 'nxunbound')
            git('config', 'user.email', 'fixture@example.invalid')
            git('config', 'user.name', 'Fixture')
            runtime = 'nxnative/dm/android/gfx_vk_exec.c'
            write(runtime, 'baseline\n')
            existing = 'nxnative/dm/games/0100000000010000/android.tsv'
            write(existing, 'status\tplayable\n')
            git('commit', '-m', 'baseline')
            baseline = git('rev-parse', 'HEAD')
            public = git('commit-tree', 'HEAD^{tree}', '-m', 'Public snapshot')
            git('switch', '-c', 'upstream')
            write(existing, 'status\twip\n')
            write('nxnative/dm/games/01006B601380E000/android.tsv', 'status\tplayable\n')
            git('commit', '-m', 'feat(profile): add game')
            clean = upstream_sync.analyze(root, 'nxunbound', 'upstream')
            self.assertTrue(clean['auto_pr_safe'])
            self.assertEqual(clean['new_game_profiles'], ['01006B601380E000'])
            self.assertEqual(clean['updated_game_profiles'], ['0100000000010000'])
            self.assertEqual(len(clean['new_features']), 1)
            public_clean = upstream_sync.analyze(root, public, 'upstream', baseline=baseline)
            self.assertTrue(public_clean['auto_pr_safe'])
            self.assertEqual(public_clean['merge_base'], baseline)
            self.assertEqual(public_clean['merge_tree'], clean['merge_tree'])
            self.assertIn('NXUnbound Upstream Synchronization Report', upstream_sync.render_markdown(public_clean))
            write(runtime, 'upstream renderer\n')
            write('LICENSE', 'upstream license\n')
            git('commit', '-m', 'fix: renderer changes')
            protected = upstream_sync.analyze(root, 'nxunbound', 'upstream')
            self.assertTrue(protected['clean_merge'])
            self.assertFalse(protected['auto_pr_safe'])
            self.assertEqual(protected['dependency_or_license_changes'], ['A LICENSE'])
            git('switch', 'nxunbound')
            write(runtime, 'NXUnbound renderer\n')
            git('commit', '-m', 'preserve Mali pipeline')
            conflict = upstream_sync.analyze(root, 'nxunbound', 'upstream')
            self.assertFalse(conflict['auto_pr_safe'])
            self.assertEqual(conflict['vulkan_conflicts'], [runtime])
            self.assertEqual((root / runtime).read_text(encoding='utf-8'), 'NXUnbound renderer\n')


if __name__ == '__main__':
    unittest.main()

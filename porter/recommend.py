# SPDX-License-Identifier: GPL-3.0-only
"""Resolve desktop presets against Android capabilities and the game's existing profile."""
import re

from porter import __version__, compat, config, fontcheck, profiles
from porter.hardware import DeviceCapabilities
from porter.upstream import settings_registry

PRESETS = ('recommended', 'performance', 'battery', 'custom')
PHASE4_KEYS = ('DM_VK_BC_GPU', 'DM_VK_EARLY_KICK', 'DM_VK_ORDER_KEEP',
               'DM_VK_PRESENT_QUEUE', 'DM_VK_RO_DEPTH', 'DM_ADPF_GPU_HEADROOM_PCT')


def _runtime_defaults(device):
    registry = settings_registry.load()
    return [{'key': key, 'eligible': device.connected and device.gpu_vendor == 'mali',
             'summary': registry[key].doc} for key in PHASE4_KEYS]


def _matches_verified_run(device, row, game_version):
    run = (row or {}).get('verification_match') or {}
    gpu = re.sub(r'^arm\s+', '', device.gpu_family or device.gpu_renderer, flags=re.I).casefold()
    expected = run.get('gpu', '').casefold()
    return bool(run and device.connected and device.gpu_vendor == run['vendor']
                and gpu in (expected, re.sub(r'\s+mc\d+$', '', expected))
                and device.soc_model.casefold() in {s.casefold() for s in run['soc_models']}
                and device.driver_version_packed == run['driver_version_packed']
                and device.sdk == run['android_sdk'] and game_version == run['game_build']
                and compat.version_at_least(__version__, run['min_runtime_version']))


def recommend(device: DeviceCapabilities, title_id='', preset='recommended', current_gui=None, *, game_version=''):
    """Compute preset overrides. Auto values defer to the game's profile and runtime."""
    device = device or DeviceCapabilities()
    preset = preset if preset in PRESETS else 'recommended'
    tid = title_id.strip().upper()
    game, profile = profiles.by_title(tid) if tid else (None, None)
    evidence = compat.nxunbound_record(tid) if profile else {}
    verified = _matches_verified_run(device, evidence, game_version)
    vendor = device.gpu_vendor if device.connected else 'unknown'
    tier = device.gpu_tier if device.connected else 'unknown'
    low_ram = bool(device.ram_total_gb and device.ram_total_gb < 6)
    profile_handheld = bool(profile and (profile.settings.get('docked') == '0'
                                         or game.get('op_mode', '') == 'handheld'))
    supported = profile and profile.status in ('playable', 'wip')
    settings = dict(mode='auto', fps60=False, fps_pin=0, super_res='auto', mt_replay=False,
                    touch=False, vulkan_driver='profile')
    explanations, warnings = [], []

    def explain(setting, value, reason):
        explanations.append(dict(setting=setting, value=value, reason=reason))

    if preset == 'custom':
        explain('Preset', 'Custom', 'Use the options selected on this page.')
    else:
        settings['vulkan_driver'] = 'profile' if vendor == 'adreno' else 'system'
        if vendor == 'mali':
            explain('Vulkan', 'System driver', 'The runtime checks Vulkan features at launch before selecting eligible Phase 4 paths.')
        if preset == 'battery' and supported:
            settings.update(mode='handheld', fps_pin=30, super_res='off')
            explain('Battery Saver', 'Handheld · 30 FPS target', 'Reduce rendering and presentation load. The game may run at a lower rate.')
        elif supported and verified:
            public = evidence.get('recommended_config', {})
            settings.update({k: public[k] for k in ('mode', 'fps_pin', 'super_res') if k in public})
            explain('Verified configuration', evidence['tested_gpu'],
                    'The detected GPU, SoC, Vulkan driver, Android SDK and game build match the recorded run.')
        elif supported and not profile_handheld and device.vulkan_api:
            if tier in ('mali_legacy', 'mali_mid', 'adreno_mid') or low_ram or preset == 'performance':
                settings['mode'] = 'handheld'
                explain('Render mode', 'Handheld', 'Reduce GPU work at the profile’s native frame-rate target.')
                if tier == 'mali_legacy' or low_ram:
                    settings['super_res'] = 'off'
                    explain('Super resolution', 'Off', 'Skip the upscaling pass on older GPUs or devices with limited memory.')
        if supported and profile_handheld and settings['mode'] == 'auto':
            explain('Render mode', 'Game profile', 'This title uses a handheld default in its profile.')
        if not explanations:
            explain('Render settings', 'Game profile', 'Use the game’s defaults while NXUnbound checks the device at launch.')

    if profile:
        cfg = config.load()
        if profile.sysdata and not cfg.get('firmware'):
            if any(t not in fontcheck.FONT_SYSDATA for t in profile.sysdata):   # system data other than the shared fonts (Mii models, the CJK fonts): only firmware has it
                warnings.append('This game uses console system data. Configure firmware in Setup & Tools to give it the real data; without it the app uses stand-ins.')
            font = fontcheck.resolve(profile.sysdata, None, None, cfg.get('shared_font'))
            if font.blocked:
                warnings.append(font.message)
        if 'bcn' in profile.requires and device.bc_native is False:
            warnings.append('The upstream profile requires native BC texture support. Check the title’s NXUnbound results for this GPU.')
        if vendor == 'mali' and 'DM_VK_MT_REPLAY=1' in profile.env and preset != 'custom':
            explain('Vulkan replay', 'Synchronous', 'This preset overrides the upstream multithread replay setting on Mali.')
        if profile.vulkan_driver == 'turnip' and vendor == 'mali':
            warnings.append('The upstream profile specifies Turnip for Adreno. Use the system driver on Mali.')

    current_gui = current_gui or {}
    if vendor == 'mali' and current_gui.get('mt_replay'):
        warnings.append('Multithread replay is enabled. The Phase 4 baseline uses synchronous replay with adaptive early submission.')
    if vendor == 'mali' and current_gui.get('driver') not in (None, '', 'system'):
        warnings.append('A custom Vulkan driver is selected. Stock Mali was verified with the system driver.')
    if current_gui.get('debug'):
        warnings.append('A development build is selected. Release builds use the normal runtime optimization settings.')

    return dict(preset=preset, title_id=tid, game_name=game.get('name', '') if game else '',
                device=device.as_dict(), device_summary=device.summary_line(),
                matches_verified_run=verified, settings=settings, runtime_defaults=_runtime_defaults(device),
                explanations=explanations, warnings=warnings)

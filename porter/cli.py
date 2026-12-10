# The command line (python -m porter …). Every command the GUI uses is here, so a port runs the same headless. Exit codes: 0 done, 1 error, 130 interrupted.
import argparse, json, os, sys
from pathlib import Path


def _parser():
    ap = argparse.ArgumentParser(prog='porter', description='Port your own Switch game files to an Android app (docs/ARCHITECTURE.md).')
    sub = ap.add_subparsers(dest='cmd', required=True)
    d = sub.add_parser('doctor', help='check the tools a port needs'); d.add_argument('--json', action='store_true'); d.add_argument('-k', '--keys')
    p = sub.add_parser('profiles', help='list the games the tool can port'); p.add_argument('--all', action='store_true', help='also the iOS profiles not ported to Android'); p.add_argument('--json', action='store_true')
    i = sub.add_parser('inspect', help='what a game folder holds and whether it can be ported'); i.add_argument('folder', help="the game's folder, or one dump file (a merged NSP / XCI carries the base game, update and DLC)"); i.add_argument('--json', action='store_true')
    i.add_argument('-k', '--keys', help='prod.keys (default: the configured one): reads the title ID of a dump with no [title ID] in its name')
    po = sub.add_parser('port', help='make the APK and the data pack (and install them)')
    po.add_argument('folder', help='the game\'s folder, or one dump file: its base game NSP / XCI / NSZ / XCZ, updates and DLC (a merged NSP / XCI carries them all)')
    po.add_argument('-k', '--keys', help='prod.keys (default: the configured one)')
    po.add_argument('-o', '--out', help='folder for the APK and the data pack (default: the game folder)')
    po.add_argument('-p', '--version', default='', help='version to pack, v<N> (default: the newest in the folder)')
    po.add_argument('-l', '--language', default='', help='game language, a code, a name or system (default: English)')
    po.add_argument('--app-name', default='', help='the app\'s name on the device (default: the game\'s name)')
    po.add_argument('--install', action='store_true', help='install on the connected device afterwards')
    po.add_argument('--device', default='', help='adb serial of the device to configure the preset for or install on')
    po.add_argument('--replace-signer', action='store_true', help=argparse.SUPPRESS)
    po.add_argument('--debug', action='store_true', help='a development build: debug information, debuggable, DM_CTL key presses')
    po.add_argument('--experimental', action='store_true', help='try a game not ported to Android yet (a profile guessed from a survey of its files; it may not start)')
    po.add_argument('--package', default='', help="the app's package instead of the profile's (a test install beside another build of the game)")
    po.add_argument('--native-keyboard', action='store_true', help='use the Android Unicode keyboard (requires JDK and Android SDK platform/build-tools)')
    po.add_argument('--external-display', action='store_true', help='build the external-screen gamepad activity (requires Android SDK platform and build-tools)')
    po.add_argument('--fps60', action='store_true', help='60 fps: the profile\'s own frame-rate cap, else the community\'s FPSLocker-Warehouse config of the game\'s build, fetched from GitHub')
    po.add_argument('--touch', action='store_true',
                    help='a game played by touch: the on-screen gamepad starts hidden, so every touch but the menu button\'s goes to the game (the pause menu shows it again; '
                         'the first launch\'s default: the app keeps the player\'s own settings)')
    po.add_argument('--no-menu-button', action='store_true',
                    help='no on-screen menu button (DM_MENU_BUTTON=0 in env.txt): the Back gesture or key, or a controller\'s Home/Menu key, opens the pause menu; '
                         'it needs a port again (or env.txt edited) to show the button again')
    po.add_argument('--mt-replay', action='store_true',
                    help='multithread replay: the game\'s Vulkan commands are recorded on a thread of their own (DM_VK_MT_REPLAY=1 in env.txt), for a game whose replay '
                         'thread holds its frame rate back; it needs a port again (or env.txt edited) to turn off')
    po.add_argument('--perf-recorder', action='store_true',
                    help='enable the low-overhead rolling performance flight recorder (DM_VK_RECORDER=1 in env.txt) to capture frame-drop context for diagnostics')
    po.add_argument('--vulkan-driver', default=None, metavar='FILE',
                    help='an arm64 Vulkan driver library (.so, such as Mesa\'s Turnip for Adreno) to pack in the APK and use instead of the device\'s own driver '
                         '(DM_VK_DRIVER in env.txt); the app falls back to the device\'s driver when the library does not load. A library not named lib*.so '
                         '(vulkan.purple.so) is packed as lib<name>, the only names Android extracts. A profile with vulkan_driver turnip gets Turnip without it (porter config turnip); '
                         '"system" keeps the device\'s driver')
    po.add_argument('--shared-font', default=None, metavar='FILE',
                    help='a TrueType font (.ttf, one font, not a collection) to pack as the system font the game asks for, instead of the device\'s Roboto: one with CJK '
                         'characters shows the Chinese and Korean text of a game that draws it with the system font (DM_SHARED_FONT in env.txt); never shipped with the tool')
    po.add_argument('--firmware', default=None, metavar='DIR',
                    help="a folder of your console's system content files (.nca: its firmware dump, NAND SYSTEM Contents/registered) for a game that reads system data "
                         "(android.tsv sysdata: Mario Kart 8 Deluxe's Mii heads come from MiiModel); never shipped with the tool (default: the configured one)")
    po.add_argument('--vercode-offset', type=int, default=None, metavar='N',
                    help='add N (0-65535) to the APK\'s versionCode, so a rebuild of the same game version installs over a build with a higher one and keeps its saves '
                         '(default: $NX2A_VERCODE_OFFSET, else 0)')
    po.add_argument('--alias-headroom', type=int, default=None, metavar='GB',
                    help='GB (0-48) of extra guest address space (the alias region) for a game with virtual address memory, for a game whose log shows '
                         '"AllocateAddressRegion refused (0x1803)" before it crashes; it uses no memory (default: 8 for a game version the profile was not '
                         'brought up on, none for one it was)')
    _romfs_at(po, 'with --install: ')
    po.add_argument('--preset', default='', choices=('', 'recommended', 'performance', 'battery', 'custom'), help='NXUnbound hardware-aware recommendation preset')
    po.add_argument('--mode', default='auto', choices=('auto', 'docked', 'handheld'), help='render mode default in settings.txt (auto = profile default)')
    po.add_argument('--fps-pin', type=int, default=0, choices=(0, 30, 40, 60), help='optional frame-rate governor pin in env.txt (DM_FPS_PIN; 0 = adaptive)')
    po.add_argument('--super-res', default='auto', choices=('auto', 'on', 'off'), help='SGSR 1.0 super resolution default in settings.txt')
    po.add_argument('--package-format', default='standard', choices=('nxpack', 'standalone', 'standard'),
                    help='output format: nxpack (single .nxpack for ADB-free NXUnbound Installer, >4 GB), '
                         'standalone (single self-contained .apk with first-launch setup, up to ~1.77 GB), '
                         'or standard (separate .apk + -data folder, default)')
    po.add_argument('--clean-build', action='store_true',
                    help='remove the intermediate <title ID>_build/ work folder after a successful port to save disk space')
    po.add_argument('--jobs', type=int, default=os.cpu_count() or 8)
    po.add_argument('--progress', default='auto', choices=('auto', 'bar', 'lines', 'json', 'off'), help='json: one JSON event per line, for the GUI')
    ins = sub.add_parser('install', help='install a port made earlier'); ins.add_argument('data', help='the data pack folder (<App>-data)'); ins.add_argument('--apk', help='the APK (default: <App>.apk beside the pack)')
    ins.add_argument('--device', default=''); ins.add_argument('--replace-signer', action='store_true', help=argparse.SUPPRESS); ins.add_argument('--progress', default='auto', choices=('auto', 'bar', 'lines', 'json', 'off'))
    _romfs_at(ins)
    dv = sub.add_parser('devices', help='the devices adb sees'); dv.add_argument('--json', action='store_true')
    t = sub.add_parser('tools', help='list, or download, the missing tools (Android NDK, .NET SDK, platform-tools) from Google and Microsoft')
    t.add_argument('--download', action='store_true', help='download and unpack them into the nx2android folder (you accept their licenses)')
    t.add_argument('--only', default='', help='these instead of the missing ones: ndk, dotnet, adb (comma-separated)'); t.add_argument('--json', action='store_true')
    t.add_argument('--progress', default='auto', choices=('auto', 'bar', 'lines', 'json', 'off'))
    c = sub.add_parser('config', help='show or change the saved settings'); c.add_argument('key', nargs='?'); c.add_argument('value', nargs='?')
    sv = sub.add_parser('saves', help="a game's save between the device and this PC: list, export, import (a console's save too)")
    svs = sv.add_subparsers(dest='saves_cmd', required=True)
    sa = svs.add_parser('apps', help='the ported games installed on the device')
    sl = svs.add_parser('list', help="the save folders in the app's files folder (saves/), newest first")
    se = svs.add_parser('export', help="the game's save to a folder here: a fresh export (the app is stopped, started to export, and ends), or --name one already there")
    se.add_argument('dest', nargs='?', default='.', help='the folder to put it in (default: here)'); se.add_argument('--name', default='', help='a save folder on the device instead of a fresh export')
    si = svs.add_parser('import', help="a save folder or .zip as the game's save (a console's, as its save tools copy it, or an export); the save it replaces is exported first on the device")
    si.add_argument('src', help='the save folder (its files at the top, as the game keeps them) or a .zip of it; <folder>.device beside it is the device save')
    si.add_argument('--name', default='', help="its folder name on the device (default: the folder's or the .zip's)")
    for x in (sa, sl, se, si):
        x.add_argument('--device', default='', help='adb serial (default: the configured device, else the only one)'); x.add_argument('--json', action='store_true')
        if x is not sa: x.add_argument('--package', default='', help='the app (default: the only ported game installed)')
    dr = sub.add_parser('driver', help='another Vulkan driver for a port on the device, without the game files: its APK is rebuilt with the library and signed again (the saves stay)')
    drg = dr.add_mutually_exclusive_group(required=True)
    drg.add_argument('library', nargs='?', help='the driver library (.so, such as Mesa\'s Turnip); the app must have been ported with --vulkan-driver once')
    drg.add_argument('--system', action='store_true', help='no driver library: the device\'s own driver')
    dr.add_argument('--package', default='', help='the app (default: the only ported game installed)')
    dr.add_argument('--device', default='', help='adb serial (default: the configured device, else the only one)'); dr.add_argument('--json', action='store_true')
    hs = sub.add_parser('host', help="a port on the device brought to this version's host, without the game files: its libdmhost.so is built again from the profile (the saves and the game's data stay)")
    hs.add_argument('--package', default='', help='the app (default: the only ported game installed)')
    hs.add_argument('--device', default='', help='adb serial (default: the configured device, else the only one)')
    hs.add_argument('--jobs', type=int, default=os.cpu_count() or 8); hs.add_argument('--json', action='store_true')

    di = sub.add_parser('deviceinfo', help='detect connected Android device SoC, CPU, GPU, Vulkan, and RAM capabilities')
    di.add_argument('--device', default='', help='adb serial (default: configured or only connected device)')
    di.add_argument('--json', action='store_true')

    rc = sub.add_parser('recommend', help='compute hardware- and game-aware recommended build settings')
    rc.add_argument('--title-id', default='', help='16-hex Switch Title ID')
    rc.add_argument('--preset', default='recommended', choices=('recommended', 'performance', 'battery', 'custom'))
    rc.add_argument('--device', default='', help='adb serial')
    rc.add_argument('--mt-replay', action='store_true', help='evaluate override warning when Multithread replay is enabled')
    rc.add_argument('--driver', '--vulkan-driver', default='', help='evaluate override warning when a custom Vulkan driver is set')
    rc.add_argument('--version', default='', help='Switch game build to pack, v<N>')
    rc.add_argument('--debug', action='store_true', help='evaluate override warning when debug build is enabled')
    rc.add_argument('--json', action='store_true')

    cm = sub.add_parser('compat', help='query NXUnbound compatibility database or export sanitized reports')
    cms = cm.add_subparsers(dest='compat_cmd', required=True)
    cml = cms.add_parser('list', help='list games with separated upstream and NXUnbound/Mali/Adreno status')
    cml.add_argument('--all', action='store_true'); cml.add_argument('--json', action='store_true')
    cmd_d = cms.add_parser('detail', help='show full compatibility details for a Title ID')
    cmd_d.add_argument('title_id'); cmd_d.add_argument('--json', action='store_true')
    cme = cms.add_parser('export', help='export a privacy-sanitized compatibility report for a Title ID')
    cme.add_argument('title_id'); cme.add_argument('--format', default='markdown', choices=('markdown', 'json'))
    cme.add_argument('--device', default='', help='optionally add device capability categories for an ADB serial')
    cme.add_argument('--out', default=''); cme.add_argument('--json', action='store_true')
    cmu = cms.add_parser('update', help='download and verify updated compatibility metadata JSON')
    cmu.add_argument('--url', required=True); cmu.add_argument('--sha256', required=True); cmu.add_argument('--version', default='')
    cmu.add_argument('--json', action='store_true')

    up = sub.add_parser('update', help='check for NXUnbound releases or download a verified release archive')
    ups = up.add_subparsers(dest='update_cmd', required=True)
    upc = ups.add_parser('check', help='check GitHub Releases for a newer NXUnbound version')
    upc.add_argument('--repo', default=''); upc.add_argument('--channel', default=''); upc.add_argument('--json', action='store_true')
    upd = ups.add_parser('download', help='download a verified release archive to a destination folder')
    upd.add_argument('url'); upd.add_argument('dest'); upd.add_argument('--sha256', required=True); upd.add_argument('--json', action='store_true')

    dg = sub.add_parser('diagnostics', help='toggle the rolling performance flight recorder (DM_VK_RECORDER=1) and export sanitized diagnostic bundles over ADB')
    dgs = dg.add_subparsers(dest='diag_cmd', required=True)
    d_st = dgs.add_parser('status', help='check whether DM_VK_RECORDER=1 is enabled and list available diagnostic logs on the device')
    d_rec = dgs.add_parser('recorder', help='enable or disable DM_VK_RECORDER=1 in the installed game\'s env.txt without rebuilding')
    d_rg = d_rec.add_mutually_exclusive_group(required=True)
    d_rg.add_argument('--on', action='store_true', help='enable DM_VK_RECORDER=1')
    d_rg.add_argument('--off', action='store_true', help='disable DM_VK_RECORDER')
    d_ex = dgs.add_parser('export', help='pull sanitized device info, perf_recorder logs, log.txt, and env.txt into a shareable bundle (no saves or serials)')
    d_ex.add_argument('dest', nargs='?', default='.', help='destination folder for the diagnostic bundle (default: current directory)')
    d_ex.add_argument('--no-zip', action='store_true', help='skip creating a .zip archive alongside the bundle folder')
    for x in (d_st, d_rec, d_ex):
        x.add_argument('--package', default='', help='installed Android package name (default: the only ported game installed)')
        x.add_argument('--device', default='', help='adb serial (default: configured or only connected device)')
        x.add_argument('--json', action='store_true')

    nxp = sub.add_parser('nxpack', help='create, inspect, or verify ADB-free .nxpack game archives')
    nxps = nxp.add_subparsers(dest='nxpack_cmd', required=True)
    nxpi = nxps.add_parser('inspect', help='read header metadata from an .nxpack archive')
    nxpi.add_argument('file', help='path to .nxpack archive'); nxpi.add_argument('--json', action='store_true')
    nxpv = nxps.add_parser('verify', help='strictly validate structure and SHA-256 integrity of every entry in an .nxpack archive')
    nxpv.add_argument('file', help='path to .nxpack archive')
    nxpv.add_argument('--package', default='', help='require exact Android package name')
    nxpv.add_argument('--signer', default='', help='require exact signer certificate SHA-256 hex')
    nxpv.add_argument('--json', action='store_true')
    nxpc = nxps.add_parser('create', help='package an existing signed APK and data pack folder into an .nxpack archive')
    nxpc.add_argument('data', help='path to generated <App>-data folder')
    nxpc.add_argument('--apk', required=True, help='path to signed game APK')
    nxpc.add_argument('-o', '--out', required=True, help='destination .nxpack file path')
    nxpc.add_argument('--version-code', type=int, default=1, help='APK versionCode integer')
    nxpc.add_argument('--artwork', default='', help='optional PNG artwork path')
    nxpc.add_argument('--json', action='store_true')

    ci = sub.add_parser('installer', help='get NXUnbound Installer APK onto your Android phone (Wi-Fi QR, ADB USB, or save APK)')
    cis = ci.add_subparsers(dest='installer_cmd', required=True)
    ci_st = cis.add_parser('status', help='check local installer APK availability, connected ADB devices, and LAN addresses')
    ci_st.add_argument('--device', default=''); ci_st.add_argument('--json', action='store_true')
    ci_pr = cis.add_parser('prepare', help='locate, download (verified), or build the NXUnbound Installer APK')
    ci_pr.add_argument('--no-download', action='store_true'); ci_pr.add_argument('--no-build', action='store_true'); ci_pr.add_argument('--json', action='store_true')
    ci_sv = cis.add_parser('save', help='save NXUnbound Installer APK to a destination folder')
    ci_sv.add_argument('dest', nargs='?', default='.'); ci_sv.add_argument('--json', action='store_true')
    ci_in = cis.add_parser('install', help='install NXUnbound Installer APK onto a connected phone over ADB')
    ci_in.add_argument('--device', default=''); ci_in.add_argument('--apk', default=''); ci_in.add_argument('--json', action='store_true')
    ci_sr = cis.add_parser('serve', help='serve NXUnbound Installer APK over local Wi-Fi until interrupted')
    ci_sr.add_argument('--port', type=int, default=0); ci_sr.add_argument('--apk', default='')
    return ap


def _romfs_at(p, when=''):   # install's --romfs-at / --romfs-push (porter/install.py)
    p.add_argument('--romfs-at', default=None, metavar='FOLDER',
                   help=when + 'read the game\'s RomFS from this folder on the device (e.g. /sdcard/Games/<game>/romfs, a dump another app also reads, or a folder on the SD card) '
                        'instead of a copy in the app\'s files folder: the folder must hold exactly the pack\'s RomFS (names and sizes, and the content of a sample), the app is given All files access, '
                        'and a copy an earlier install left in the files folder is deleted. Later installs keep the folder; "app" moves the RomFS back into the files folder; "sd" pushes it into <the SD card>/Android/data/<package>/files/RomFS, the app\'s own folder there (Android removes it when the app is uninstalled; the APK stays in internal storage; later installs push what changed into it and remove files that are not the pack\'s; a USB drive only when no SD card is mounted); "no-sd" moves data an earlier "sd" install put on the card back into the app files folder, else changes nothing')
    p.add_argument('--romfs-push', action='store_true', help='with --romfs-at: push the pack\'s RomFS into that folder first (an empty folder, or one of this game; nothing there is deleted)')


def _print_json(obj): print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_doctor(a):
    from porter import toolchain
    rows = toolchain.checks(keys=a.keys)
    if a.json: _print_json([r.as_dict() for r in rows])
    else:
        for r in rows: print(f'{"ok " if r.ok else ("!! " if r.required else "-- ")} {r.name:15} {r.detail}' + (f'\n{"":19}→ {r.fix}' if r.fix and not r.ok else ''))
    return 0 if all(r.ok or not r.required for r in rows) else 1


def cmd_profiles(a):
    from porter import profiles
    rows = profiles.all_entries(android_only=not a.all)
    if a.json: _print_json([r.as_dict() for r in rows]); return 0
    for r in rows: print(f'{r.id}  {r.status:12} {r.name}' + (f'  ({r.tested})' if r.tested else ''))
    return 0


def cmd_inspect(a):
    import contextlib
    from porter import pipeline
    from porter.upstream import BuildError
    try:
        with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):
            info = pipeline.inspect(a.folder, a.keys)   # keep JSON stdout one document for the GUI
    except BuildError as e:
        if a.json: _print_json({'error': str(e)})
        else: print(e, file=sys.stderr)
        return 2
    if a.json: _print_json(info); return 0 if info['supported'] else 2
    print(f'{info["title_id"]}  {info.get("name", "")}\n  base: {info["base"]}')
    for u in info['updates']: print(f'  update {u["version"]}: {u["file"]}')
    for d in info['dlc']: print(f'  DLC {d["title_id"]}: {d["file"]}')
    if info.get('pack'): print(f'  packs {info["pack"]} (versions in the folder: {", ".join(info["versions"])})')
    if info['android']: print(f'  Android: {info["android"]["status"]}' + (f', tested on {info["android"]["tested"]}' if info['android']['tested'] else ''))
    if info['reason']: print(f'  {info["reason"]}')
    if info.get('experimental'): print('  porter port --experimental tries it')
    return 0 if info['supported'] else 2


def _with_progress(mode, fn):
    from porter.upstream import BuildError, PROG, nsp
    PROG.mode = nsp.progress_mode(mode)
    environ = dict(os.environ)
    try:
        fn(); return 0
    except BuildError as e:
        PROG.close(ok=False); PROG.say(f'[RED] {e}'); return 1
    except KeyboardInterrupt:
        PROG.close(ok=False); PROG.say('[RED] interrupted'); return 130
    except Exception as e:
        PROG.close(ok=False)
        if PROG.mode == 'json': PROG.say(f'[RED] {type(e).__name__}: {e}')
        raise
    finally:
        PROG.close(ok=False)
        for k in os.environ.keys() - environ.keys(): del os.environ[k]
        os.environ.update(environ)


def cmd_port(a):
    from porter import pipeline
    if a.replace_signer:
        print('Save protection blocks --replace-signer. Use the original signing key or a separate package ID.', file=sys.stderr)
        return 2
    offset = a.vercode_offset
    if offset is None:
        env = os.environ.get('NX2A_VERCODE_OFFSET', '').strip() or '0'
        try: offset = int(env)
        except ValueError: print(f'NX2A_VERCODE_OFFSET is not a number: {env}', file=sys.stderr); return 2
    if (a.romfs_at is not None or a.romfs_push) and not a.install: print('--romfs-at and --romfs-push are install options: add --install, or run porter install after the port', file=sys.stderr); return 2
    from porter import install
    from porter.upstream import BuildError
    try: install.romfs_target(a.romfs_at)   # a folder the app cannot read fails now, not after the shaders
    except BuildError as e: print(e, file=sys.stderr); return 2
    opts = pipeline.Options.from_args(a, vercode_offset=offset)   # every other field from the argument of its name
    return _with_progress(a.progress, lambda: pipeline.emit_result(pipeline.Port(opts).run()))


def cmd_install(a):
    from porter import config, datapack, install, toolchain
    from porter.upstream import BuildError, PROG
    def go():
        data = Path(a.data).resolve()
        apk = Path(a.apk) if a.apk else data.with_name(data.name.removesuffix('-data') + '.apk')
        PROG.plan(1)
        cfg = config.load()
        install.install(apk, data, toolchain.find_adb(cfg), a.device or cfg.get('device'), replace_signer=a.replace_signer, romfs_at=a.romfs_at, romfs_push=a.romfs_push)
    return _with_progress(a.progress, go)


def cmd_devices(a):
    from porter import config, toolchain
    from porter.adb import Adb, AdbError
    exe = toolchain.find_adb()
    if not exe: print('adb not found', file=sys.stderr); return 1
    try: rows = Adb(exe).devices()
    except AdbError as e: print(e, file=sys.stderr); return 1
    if a.json: _print_json([{'serial': s, 'state': st, 'info': d} for s, st, d in rows]); return 0
    for s, st, d in rows: print(f'{s}\t{st}\t{d}')
    if not rows: print('no device')
    return 0


def cmd_tools(a):
    from porter import fetch
    from porter.upstream import BuildError
    names = [{'ndk': 'Android NDK', 'dotnet': '.NET SDK', 'adb': 'adb'}[n.strip()] for n in a.only.split(',') if n.strip()] or None
    if a.download:
        def go():
            items = fetch.plan(names)
            if not items: fetch.PROG.say('nothing to download: every tool is there'); return
            for it in items: fetch.PROG.say(f'{it.name} {it.version} ({it.size / 2**20:,.0f} MB) from {it.url}, license: {it.license}')
            fetch.download(items)
        return _with_progress(a.progress, go)
    try: items = fetch.plan(names)
    except (BuildError, OSError) as e: print(f'cannot read the download lists: {e}', file=sys.stderr); return 1
    if a.json: _print_json([it.as_dict() for it in items]); return 0
    for it in items: print(f'{it.name:12} {it.version:16} {it.size / 2**20:8,.0f} MB  {it.url}\n{"":12} license: {it.license}')
    print('porter tools --download fetches them' if items else 'nothing to download: every tool is there')
    return 0


def cmd_config(a):
    from porter import config
    if a.key is None:
        for k, v in config.load().items(): print(f'{k:9} {v or "-":40}  {config.KEYS[k]}')
        print(f'({config.path()})'); return 0
    if a.value is None: print(config.load().get(a.key, '')); return 0
    try: config.set_value(a.key, a.value)
    except KeyError as e: print(e.args[0], file=sys.stderr); return 1
    return 0


def cmd_saves(a):
    import contextlib
    from porter import config, saves, toolchain
    from porter.upstream import BuildError
    try:
        with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):   # with --json, stdout is the one JSON document (the GUI parses it whole)
            cfg = config.load(); adb = saves.connect(toolchain.find_adb(cfg), a.device or cfg.get('device'))
            if a.saves_cmd == 'apps': out = saves.apps(adb)
            else:
                pkg = saves.pick_app(adb, a.package)
                if a.saves_cmd == 'list': out = saves.listing(adb, pkg)
                elif a.saves_cmd == 'export': out = {'package': pkg, 'folder': str(saves.export(adb, pkg, Path(a.dest), a.name))}
                else: out = dict(saves.import_(adb, pkg, Path(a.src), a.name), package=pkg)
    except BuildError as e:
        if a.json: _print_json({'error': str(e)})
        else: print(e, file=sys.stderr)
        return 1
    if a.json: _print_json(out)
    elif a.saves_cmd == 'apps': print('\n'.join(out) or 'no ported game is installed')
    elif a.saves_cmd == 'list':
        import time
        for r in out: print(f'{time.strftime("%Y-%m-%d %H:%M", time.localtime(r["time"]))}  {r["name"]:32} {r["files"]:5} files {r["bytes"] / 2**20:9.2f} MB' + ('  (+ device save)' if r['device'] else ''))
        if not out: print(f'no save folders on the device ({saves.saves_folder(pkg)})')
    return 0


def cmd_driver(a):   # porter driver and porter host: the installed APK rebuilt without the game files
    import contextlib
    from porter import config, driver, host, paths, saves, toolchain
    from porter.upstream import BuildError
    try:
        with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):   # with --json, stdout is the one JSON document
            cfg = config.load(); adb = saves.connect(toolchain.find_adb(cfg), a.device or cfg.get('device'))
            lock = adb.hold(paths.user_dir())   # they reinstall the APK: not while porter install runs on the device
            try:
                out = driver.swap(adb, saves.pick_app(adb, a.package), None if a.system else a.library) if a.cmd == 'driver' else \
                      host.update(adb, saves.pick_app(adb, a.package), a.jobs)
            finally:
                if lock: lock.close()
    except BuildError as e:
        if a.json: _print_json({'error': str(e)})
        else: print(e, file=sys.stderr)
        return 1
    if a.json: _print_json(out)
    return 0


def cmd_deviceinfo(a):
    from porter import config, hardware, toolchain
    cfg = config.load()
    caps = hardware.detect_connected(toolchain.find_adb(cfg), a.device or cfg.get('device', ''))
    if a.json:
        _print_json(caps.as_dict())
    else:
        print(caps.summary_line())
        for n in caps.notes:
            print('  -', n)
    return 0


def cmd_recommend(a):
    from porter import config, hardware, recommend, toolchain
    cfg = config.load()
    caps = hardware.detect_connected(toolchain.find_adb(cfg), a.device or cfg.get('device', ''))
    cur = {'mt_replay': a.mt_replay, 'driver': a.driver, 'debug': a.debug}
    out = recommend.recommend(caps, title_id=a.title_id, preset=a.preset, current_gui=cur, game_version=a.version)
    if a.json:
        _print_json(out)
    else:
        print(f'Preset: {out["preset"]} | Device: {out["device_summary"]}')
        for k, v in out['settings'].items():
            print(f'  {k}: {v}')
        for w in out['warnings']:
            print(f'  WARNING: {w}')
    return 0


def cmd_compat(a):
    from porter import compat, config, hardware, toolchain, updater
    if a.compat_cmd == 'list':
        out = compat.list_all(android_only=not a.all)
        if a.json:
            _print_json(out)
        else:
            for r in out['games']:
                print(f'{r["id"]}  up:{r["upstream_status"]:12} mali:{r["mali_status"]:17} {r["name"]}')
        return 0
    if a.compat_cmd == 'detail':
        out = compat.detail(a.title_id)
        if not out:
            if a.json: _print_json({'error': f'Unknown Title ID: {a.title_id}'})
            else: print(f'Unknown Title ID: {a.title_id}', file=sys.stderr)
            return 1
        if a.json: _print_json(out)
        else: print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    if a.compat_cmd == 'export':
        caps = hardware.detect_connected(toolchain.find_adb(config.load()), a.device) if a.device else None
        try:
            text = compat.export_report(a.title_id, device_caps=caps, fmt=a.format)
            if a.out:
                Path(a.out).write_text(text, encoding='utf-8')
        except (OSError, ValueError) as e:
            if a.json: _print_json({'error': str(e)})
            else: print(e, file=sys.stderr)
            return 1
        if a.json:
            _print_json({'title_id': a.title_id.upper(), 'format': a.format, 'out': a.out, 'report': text})
        else:
            print(text)
        return 0
    try:
        res = updater.update_compat_metadata(a.url, a.sha256, expected_version=a.version)
    except Exception as e:
        if a.json: _print_json({'error': str(e)})
        else: print(e, file=sys.stderr)
        return 1
    if a.json: _print_json(res)
    else: print(f'Updated compatibility metadata ({res["database_version"]}, {res["entries"]} entries)')
    return 0


def cmd_update(a):
    from porter import updater
    if a.update_cmd == 'check':
        res = updater.check_updates(repo=a.repo, channel=a.channel)
        if a.json:
            _print_json(res)
        else:
            print(res.get('message') or res.get('error') or f'Current {res["current_version"]} -> Latest {res.get("latest_version")} (update_available={res["update_available"]})')
        return 0
    try:
        res = updater.download_verified_release(a.url, a.dest, expected_sha256=a.sha256)
    except Exception as e:
        if a.json: _print_json({'error': str(e)})
        else: print(e, file=sys.stderr)
        return 1
    if a.json: _print_json(res)
    else: print(f'Downloaded {res["file"]} (sha256={res["sha256"]}, verified={res["verified"]})')
    return 0


def cmd_diagnostics(a):
    import contextlib
    from porter import config, diagnostics, saves, toolchain
    from porter.upstream import BuildError
    try:
        with contextlib.redirect_stdout(sys.stderr if a.json else sys.stdout):
            cfg = config.load()
            adb = saves.connect(toolchain.find_adb(cfg), a.device or cfg.get('device'))
            pkg = saves.pick_app(adb, a.package)
            if a.diag_cmd == 'status':
                out = diagnostics.get_status(adb, pkg)
            elif a.diag_cmd == 'recorder':
                out = diagnostics.set_recorder(adb, pkg, enabled=bool(a.on))
            else:
                out = diagnostics.export_bundle(adb, pkg, Path(a.dest), as_zip=not a.no_zip)
    except BuildError as e:
        if a.json:
            _print_json({'error': str(e)})
        else:
            print(e, file=sys.stderr)
        return 1
    if a.json:
        _print_json(out)
    elif a.diag_cmd == 'status':
        state = 'ENABLED (DM_VK_RECORDER=1)' if out['recorder_enabled'] else 'disabled'
        print(f'{out["package"]}: flight recorder {state}')
        if out['files']:
            for name, sz in sorted(out['files'].items()):
                print(f'  {name:28} {sz:,} bytes')
        else:
            print('  (no diagnostic files on device yet)')
    return 0


def cmd_nxpack(a):
    from porter import nxpack
    try:
        if a.nxpack_cmd == 'inspect':
            res = nxpack.inspect_nxpack(a.file)
        elif a.nxpack_cmd == 'verify':
            res = nxpack.verify_nxpack(a.file, expected_package=a.package or None, expected_signer_sha256=a.signer or None)
        else:
            res = nxpack.create_nxpack(a.out, apk_path=a.apk, data_dir=a.data, version_code=a.version_code, artwork_path=a.artwork or None)
    except (nxpack.NxPackError, OSError, ValueError) as e:
        if a.json: _print_json({'error': str(e)})
        else: print(e, file=sys.stderr)
        return 1
    if a.json:
        _print_json(res)
    elif a.nxpack_cmd == 'inspect':
        h = res['header']
        print(f'{h["name"]} ({h["package"]}, {h["title_id"]})')
        print(f'  version: {h.get("display_version") or h["game_version"]} (versionCode {h["version_code"]})')
        print(f'  APK: {h["apk_size"] / 2**20:.1f} MB  ·  Data: {h["total_bytes"] / 2**30:.2f} GB ({h["total_files"]:,} files)')
        print(f'  Signer SHA-256: {h["signer_sha256"][:16]}…')
    elif a.nxpack_cmd == 'verify':
        h = res['header']
        print(f'OK: {Path(res["path"]).name} — verified {res["verified_files"]:,} files ({res["verified_bytes"] / 2**20:.1f} MB) + app.apk for {h["package"]}')
    else:
        print(f'Created {res["path"]} ({res["size"] / 2**20:.1f} MB, zip64={res["zip64"]})')
    return 0


def cmd_installer(a):
    from porter import companion
    try:
        if a.installer_cmd == 'status':
            res = companion.status(device=a.device)
        elif a.installer_cmd == 'prepare':
            res = companion.ensure_apk(allow_download=not a.no_download, allow_build=not a.no_build)
        elif a.installer_cmd == 'save':
            res = companion.save_apk(a.dest)
        elif a.installer_cmd == 'install':
            res = companion.install_via_adb(device=a.device, apk_path=a.apk or None)
        else:
            meta = companion.ensure_apk() if not a.apk else {'path': a.apk}
            ips = companion.lan_ipv4_addresses() or ['127.0.0.1']
            with companion.ApkShareServer(meta['path'], port=a.port, on_download=lambda n: print(f'Downloaded to phone ({n})', flush=True)) as srv:
                print('Open on your phone (same Wi-Fi):')
                for ip in ips:
                    print(f'  {srv.url_for(ip)}')
                print('Press Ctrl+C to stop.', flush=True)
                try:
                    import time
                    while True:
                        time.sleep(0.5)
                except KeyboardInterrupt:
                    return 0
    except (RuntimeError, OSError, ValueError) as e:
        if getattr(a, 'json', False):
            _print_json({'error': str(e)})
        else:
            print(e, file=sys.stderr)
        return 1
    if getattr(a, 'json', False):
        _print_json(res)
    elif a.installer_cmd == 'status':
        apk = res.get('apk')
        print(f'APK: {apk["path"]} ({apk["size"]:,} bytes, {apk["source"]})' if apk else 'APK: not downloaded yet (run `porter installer prepare`)')
        if res.get('device_connected'):
            inst = 'installed' if res.get('installed_on_device') else 'not installed'
            print(f'USB device: {res["device_model"]} ({inst})')
        if res.get('lan_ips'):
            print(f'LAN IP: {", ".join(res["lan_ips"])}')
    elif a.installer_cmd in ('prepare', 'save'):
        print(f'{res["path"]} ({res["size"]:,} bytes, sha256={res["sha256"][:16]}…)')
    elif a.installer_cmd == 'install':
        print(f'Installed {res["package"]} on {res["device"]}')
    return 0


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'): sys.stdout.reconfigure(encoding='utf-8', errors='replace')   # game names and progress bars on a Windows console
    a = _parser().parse_args(argv)
    return {
        'doctor': cmd_doctor, 'profiles': cmd_profiles, 'inspect': cmd_inspect, 'port': cmd_port,
        'install': cmd_install, 'devices': cmd_devices, 'tools': cmd_tools, 'config': cmd_config,
        'saves': cmd_saves, 'driver': cmd_driver, 'host': cmd_driver,
        'deviceinfo': cmd_deviceinfo, 'recommend': cmd_recommend, 'compat': cmd_compat, 'update': cmd_update,
        'diagnostics': cmd_diagnostics, 'nxpack': cmd_nxpack, 'installer': cmd_installer,
    }[a.cmd](a)

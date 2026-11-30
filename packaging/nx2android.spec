# PyInstaller spec of the bundle: python packaging/build_bundle.py runs it (docs/ARCHITECTURE.md "Distribution").
# One folder, one executable (packaging/nx2android.py) that is both the app and the Python the pipeline runs the engine's tools with. The tools are not
# frozen (they run from nxnative/ beside the executable), so the bundle carries the whole standard library and the modules they import.
import re
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH).parent
NOT_STDLIB = {'tkinter', '_tkinter', 'turtle', 'turtledemo', 'idlelib', 'test', 'lib2to3', 'ensurepip', 'venv', 'pydoc_data', 'antigravity', 'this', '__phello__'}
hidden = collect_submodules('porter') + collect_submodules('gui')
for m in sorted(sys.stdlib_module_names - NOT_STDLIB):
    if m.startswith('_') and m not in ('__future__',): hidden.append(m); continue
    hidden += collect_submodules(m, filter=lambda n: not any(p in NOT_STDLIB or p in ('tests', 'test') for p in n.split('.'))) or [m]
datas, binaries = [], []
for pkg in ('capstone', 'lz4', 'PIL', 'yaml', 'fontTools', 'Crypto') + (('backports.zstd',) if sys.version_info < (3, 14) else ()):
    d, b, h = collect_all(pkg); datas += d; binaries += b; hidden += h
datas.append((str(ROOT / 'gui/icon.png'), 'gui'))   # the window icon

excluded = sorted(NOT_STDLIB - {'test'})
if sys.platform == 'win32':
    # The porter reads Switch launcher JPEGs and writes PNG layers.
    excluded += ['PIL._avif', 'PIL._imagingtk']
a = Analysis([str(ROOT / 'packaging/nx2android.py')], pathex=[str(ROOT)], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=excluded, noarchive=False)
if sys.platform == 'win32':
    # Resolve Microsoft's runtime through the supported system redistributable.
    system = re.compile(r'(?:msvcp140.*|vcruntime140.*|concrt140|vcomp140|ucrtbase|api-ms-win-.*)\.dll', re.I)
    def keep_binary(row):
        dll = Path(row[0]).name.lower()
        return not system.fullmatch(dll) and dll not in {'qpdf.dll', 'qtvirtualkeyboardplugin.dll', 'opengl32sw.dll',
                                                        'tcl86t.dll', 'tk86t.dll', '_tkinter.pyd'} and not dll.startswith(
            ('_avif.', '_imagingtk.', 'qt6pdf', 'qt6webengine', 'qt6virtualkeyboard', 'qt6quick', 'qt6qml'))
    a.binaries = [row for row in a.binaries if keep_binary(row)]
pyz = PYZ(a.pure)
# u: unbuffered, so the GUI gets each progress line as it is printed; X utf8: the engine's tools write their tables with open() and no encoding
exe = EXE(pyz, a.scripts, [('u', None, 'OPTION'), ('X utf8', None, 'OPTION')], exclude_binaries=True, name='nxunbound', console=True, upx=False,
          icon=str(ROOT / 'packaging/nxunbound.ico') if sys.platform == 'win32' else None)   # the Mac bundle is a folder, not an .app: no icon there
coll = COLLECT(exe, a.binaries, a.datas, name='nxunbound', upx=False)

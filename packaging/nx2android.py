# The bundle's one executable (packaging/build_bundle.py). With no arguments it is the desktop app; otherwise it is the Python the tool runs its parts with,
# since a bundle has no python.exe:
#   nxunbound -m porter …        the port process the GUI starts (gui/runner.py)
#   nxunbound <script.py> …      the engine's tools the pipeline runs (patch_nso.py, shader_split.py, dm/android/build.py …), as `python <script.py>`
import os, sys


def _attach_parent_console():
    """When a windowed Windows build is invoked from an interactive terminal without pipes, attach to it."""
    if os.name != 'nt' or (sys.stdout is not None and sys.stderr is not None):
        return
    import ctypes
    if ctypes.windll.kernel32.AttachConsole(-1):
        if sys.stdout is None:
            sys.stdout = open('CONOUT$', 'w', encoding='utf-8', errors='replace', buffering=1)
        if sys.stderr is None:
            sys.stderr = open('CONOUT$', 'w', encoding='utf-8', errors='replace', buffering=1)


def main():
    a = sys.argv[1:]
    if not a:
        # Fast path for normal desktop launches: skip multiprocessing/runpy imports.
        from gui.app import main as gui
        sys.exit(gui(sys.argv))
    import multiprocessing, multiprocessing.spawn, runpy
    multiprocessing.freeze_support()   # a tool's pool worker (shader_split.py) starts here and runs its work in there
    # A frozen Windows program does not send pool workers the main script's path (multiprocessing.spawn WINEXE), so a worker could not find the tool's
    # functions; with it, the worker loads the tool as __mp_main__ as an ordinary Python does
    multiprocessing.spawn.WINEXE = False
    if a[:1] == ['-m'] and len(a) > 1:
        _attach_parent_console()
        sys.argv = [a[1]] + a[2:]
        runpy.run_module(a[1], run_name='__main__', alter_sys=True)
    elif a and a[0].endswith('.py'):
        _attach_parent_console()
        sys.argv = a
        sys.path.insert(0, os.path.dirname(os.path.abspath(a[0])))   # as python does: the script's folder first (the tools import their neighbours)
        runpy.run_path(a[0], run_name='__main__')
    else:
        from gui.app import main as gui
        sys.exit(gui(sys.argv))


if __name__ == '__main__':
    main()

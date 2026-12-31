"""Runs inside the built exe, never imported: PythonHost.c evaluates it in __main__ with _boot and _home set.

It does what PyInstaller's bootloader does in C: sys attributes, bootstrap modules, runtime hooks, the game's script.
"""

import sys


def _ShowUnhandledError():
    import ctypes
    import traceback

    ctypes.windll.user32.MessageBoxW(None, traceback.format_exc(), "Unhandled exception in script", 0x10)


def _RunBoot(boot, home):
    _code, modules, scripts, pyzName = boot
    # nothing may be imported before the first script, which installs PyInstaller's importers
    sys._MEIPASS = home
    sys._pyinstaller_pyz = f"{home}\\{pyzName}"
    for name, code in modules:
        module = type(sys)(name)
        module.__file__ = f"{home}\\{name}.py"
        sys.modules[name] = module
        exec(code, module.__dict__)  # noqa: S102
    main = sys.modules["__main__"].__dict__
    for name in ("_boot", "_home", "_RunBoot", "_ShowUnhandledError"):
        del main[name]
    main["__doc__"] = None
    for name, code in scripts:
        main["__file__"] = f"{home}\\{name}.py"
        try:
            exec(code, main)  # noqa: S102
        except Exception:
            if sys.stderr is None:
                _ShowUnhandledError()
            raise


_RunBoot(_boot, _home)  # noqa: F821

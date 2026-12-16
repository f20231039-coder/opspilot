"""Keep the `platform` module away from WMI on Windows.

CPython's `_wmi` module can crash the whole process with an access violation (0xC0000005,
exit 139 in Git Bash) while the process exits, after all Python code has finished. Any
`platform.system()` / `platform.win32_ver()` / `platform.machine()` call runs a WMI query,
and libraries call them on import (Faker does, via docling -> polyfactory).

`platform` already has a WMI-free path for interpreters built without `_wmi`: its query
helper raises OSError and every caller falls back to the registry / GetVersionEx. We switch
to that path. Results stay correct (Windows version and build come from the fallback); only
the source changes.
"""

import sys


def _no_wmi(*_keys: str):
    raise OSError("WMI disabled by opspilot (CPython _wmi can crash at process exit)")


def avoid_wmi() -> None:
    if sys.platform != "win32":
        return
    import platform

    platform._wmi_query = _no_wmi  # the stdlib module's own no-WMI fallback path

"""Windows: no WMI queries, because CPython's _wmi can crash the process at exit (access violation).

Root cause found in this repo: a process that ran a WMI query (platform.system() and friends)
sometimes dies with 0xC0000005 while exiting, after all Python code has finished. Faker
(pulled in by docling -> polyfactory) queries WMI on import and auto-registers a pytest plugin.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="WMI exists only on Windows")

COUNT_WMI_CALLS = """
import _wmi
calls = []
real = _wmi.exec_query
_wmi.exec_query = lambda query: calls.append(query) or real(query)
import opspilot  # must switch WMI off before anything asks platform for system details
import platform
import faker  # noqa: F401  (queries platform.system() at import)
platform.system(); platform.release(); platform.win32_ver(); platform.machine()
print(len(calls))
"""


@windows_only
def test_importing_opspilot_stops_all_wmi_queries():
    out = subprocess.run([sys.executable, "-c", COUNT_WMI_CALLS], cwd=ROOT, capture_output=True,
                         text=True, check=False, timeout=120, env=dict(os.environ, PYTHONPATH=str(ROOT / "src")))
    assert out.stdout.strip() == "0", out.stdout + out.stderr


@windows_only
def test_platform_still_answers_without_wmi():
    import platform

    import opspilot  # noqa: F401

    assert platform.system() == "Windows"
    assert platform.release() and platform.win32_ver()[1]  # version from the registry fallback


def test_faker_pytest_plugin_is_not_loaded(request):
    assert request.config.pluginmanager.get_plugin("faker") is None

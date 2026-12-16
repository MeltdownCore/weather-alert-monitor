"""Start with Windows: a logon task with restart-on-failure, or the HKCU Run key.

The app first tries a Task Scheduler logon task. It restarts the app if it ends
unexpectedly. If the task cannot be created (for example, a restricted account),
the app falls back to one HKCU Run value, which needs no admin rights.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

VALUE_NAME = "WeatherAlertMonitor"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
TASK_NAME = "WeatherAlertMonitor"
_CREATE_NO_WINDOW = 0x08000000


def _xml_escape(value: str) -> str:
    """Escape XML text for the task file without pulling in the xml package."""
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def _command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else Path(sys.executable)
    main = Path(sys.argv[0]).resolve()
    return f'"{runner}" "{main}"'


def _exec_parts() -> tuple[str, str]:
    """Return (command, arguments) for Task Scheduler."""
    if getattr(sys, "frozen", False):
        return sys.executable, ""
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else Path(sys.executable)
    return str(runner), f'"{Path(sys.argv[0]).resolve()}"'


def _task_xml() -> str:
    command, arguments = _exec_parts()
    user = os.environ.get("USERNAME") or ""
    domain = os.environ.get("USERDOMAIN") or ""
    user_id = f"{domain}\\{user}" if domain and user else (user or "SYSTEM")
    args = f"<Arguments>{_xml_escape(arguments)}</Arguments>" if arguments else ""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Weather Alert Monitor - weather alerts at login</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{_xml_escape(user_id)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{_xml_escape(user_id)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure>
      <Interval>PT1M</Interval>
      <Count>3</Count>
    </RestartOnFailure>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{_xml_escape(command)}</Command>
      {args}
    </Exec>
  </Actions>
</Task>
"""


def run_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
        return bool(value)
    except (OSError, ImportError):
        return False


def task_enabled() -> bool:
    if os.name != "nt":
        return False
    try:
        proc = subprocess.run(
            ["schtasks.exe", "/Query", "/TN", TASK_NAME],
            capture_output=True, timeout=12, creationflags=_CREATE_NO_WINDOW)
        return proc.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def enabled() -> bool:
    return task_enabled() or run_enabled()


def _set_run(on: bool) -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
        return True
    except (OSError, ImportError):
        return False


def _set_task(on: bool) -> bool:
    if os.name != "nt":
        return False
    if not on:
        try:
            proc = subprocess.run(
                ["schtasks.exe", "/Delete", "/TN", TASK_NAME, "/F"],
                capture_output=True, timeout=12, creationflags=_CREATE_NO_WINDOW)
            return proc.returncode == 0 or not task_enabled()
        except (OSError, subprocess.SubprocessError):
            return False
    xml_path = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".xml", delete=False,
                                         encoding="utf-16") as fh:
            fh.write(_task_xml())
            xml_path = fh.name
        proc = subprocess.run(
            ["schtasks.exe", "/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"],
            capture_output=True, timeout=20, creationflags=_CREATE_NO_WINDOW)
        return proc.returncode == 0 and task_enabled()
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        if xml_path:
            try:
                Path(xml_path).unlink(missing_ok=True)
            except OSError:
                pass


def set_enabled(on: bool) -> bool:
    if os.name != "nt":
        return False
    if on:
        # Prefer the task. Fall back to the Run key only when Windows rejects it.
        if _set_task(True):
            _set_run(False)
            return True
        return _set_run(True)
    _set_task(False)
    _set_run(False)
    return not enabled()

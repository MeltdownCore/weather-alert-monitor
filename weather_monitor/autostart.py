"""Start with Windows as an administrator: a Task Scheduler logon task.

The logon task uses the highest available privileges, so Windows starts the
app elevated at sign-in for an administrator account, with the user's other
administrator apps. Creating or updating that task needs administrator
approval once. When the app is not elevated, it asks Windows for approval and
runs a small helper copy of itself to register the task. Old HKCU Run entries
are removed.
"""
from __future__ import annotations

import ctypes
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

VALUE_NAME = "WeatherAlertMonitor"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
TASK_NAME = "WeatherAlertMonitor"
_CREATE_NO_WINDOW = 0x08000000

OK = "ok"
CANCELLED = "cancelled"
FAILED = "failed"
NOT_ADMIN = "not_admin"

_SW_HIDE = 0
_SEE_MASK_NOCLOSEPROCESS = 0x00000040
_SEE_MASK_NOASYNC = 0x00000100
_WAIT_OBJECT_0 = 0
_ERROR_CANCELLED = 1223


def _xml_escape(value: str) -> str:
    """Escape XML text for the task file without pulling in the xml package."""
    return (str(value).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&apos;"))


def _runner() -> tuple[str, str | None]:
    """Return (program, script) for this app. Script is None in the frozen exe."""
    if getattr(sys, "frozen", False):
        return sys.executable, None
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else Path(sys.executable)
    return str(runner), str(Path(sys.argv[0]).resolve())


def _exec_parts() -> tuple[str, str]:
    """Return (command, arguments) for Task Scheduler."""
    runner, script = _runner()
    if script is None:
        return runner, ""
    return runner, f'"{script}"'


def _current_user() -> str:
    """Return DOMAIN\\user for the signed-in account."""
    user = os.environ.get("USERNAME") or ""
    domain = os.environ.get("USERDOMAIN") or ""
    if domain and user:
        return f"{domain}\\{user}"
    return user or "SYSTEM"


def _task_xml(user_id: str | None = None) -> str:
    command, arguments = _exec_parts()
    identity = str(user_id or "").strip() or _current_user()
    args = f"<Arguments>{_xml_escape(arguments)}</Arguments>" if arguments else ""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>Weather Alert Monitor - weather alerts at login with administrator permissions</Description>
  </RegistrationInfo>
  <Triggers>
    <LogonTrigger>
      <Enabled>true</Enabled>
      <UserId>{_xml_escape(identity)}</UserId>
    </LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{_xml_escape(identity)}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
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


def is_elevated() -> bool:
    """True when this process already has administrator permissions."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def is_admin_account() -> bool:
    """True when the signed-in account belongs to the Administrators group.

    This also works for a normal (filtered) administrator token. Windows still
    asks for approval once before the elevated task is created.
    """
    if os.name != "nt":
        return False
    try:
        from ctypes import wintypes

        advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        advapi32.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                              ctypes.POINTER(wintypes.HANDLE)]
        advapi32.OpenProcessToken.restype = wintypes.BOOL
        advapi32.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                                 ctypes.c_void_p, wintypes.DWORD,
                                                 ctypes.POINTER(wintypes.DWORD)]
        advapi32.GetTokenInformation.restype = wintypes.BOOL
        advapi32.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p,
                                                    ctypes.POINTER(wintypes.LPWSTR)]
        advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        token = wintypes.HANDLE()
        if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008,
                                         ctypes.byref(token)):
            return is_elevated()
        try:
            size = wintypes.DWORD()
            advapi32.GetTokenInformation(token, 2, None, 0, ctypes.byref(size))
            if not size.value:
                return is_elevated()
            buf = ctypes.create_string_buffer(size.value)
            if not advapi32.GetTokenInformation(token, 2, buf, size.value,
                                                ctypes.byref(size)):
                return is_elevated()
            count = ctypes.cast(buf, ctypes.POINTER(wintypes.DWORD)).contents.value

            class SID_AND_ATTRIBUTES(ctypes.Structure):
                _fields_ = [("Sid", ctypes.c_void_p), ("Attributes", wintypes.DWORD)]

            offset = ctypes.sizeof(ctypes.c_void_p)
            groups = ctypes.cast(ctypes.addressof(buf) + offset,
                                 ctypes.POINTER(SID_AND_ATTRIBUTES))
            for index in range(count):
                text = wintypes.LPWSTR()
                if advapi32.ConvertSidToStringSidW(groups[index].Sid, ctypes.byref(text)):
                    try:
                        if text.value == "S-1-5-32-544":
                            return True
                    finally:
                        kernel32.LocalFree(ctypes.cast(text, ctypes.c_void_p))
            return False
        finally:
            kernel32.CloseHandle(token)
    except Exception:
        return is_elevated()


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


def _query_task_xml() -> str:
    """Return the exported XML of the start task, or an empty string."""
    if os.name != "nt":
        return ""
    try:
        proc = subprocess.run(
            ["schtasks.exe", "/Query", "/TN", TASK_NAME, "/XML"],
            capture_output=True, timeout=12, creationflags=_CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    data = proc.stdout or b""
    if b"\x00" in data[:200]:
        return data.decode("utf-16", errors="ignore")
    return data.decode("mbcs", errors="ignore")


def task_is_elevated() -> bool:
    """True when the logon task exists and asks Windows for highest privileges."""
    text = _query_task_xml()
    return bool(re.search(r"<RunLevel>\s*HighestAvailable\s*</RunLevel>", text))


def admin_enabled() -> bool:
    """True when the start entry is the administrator logon task."""
    return task_is_elevated()


def enabled() -> bool:
    return task_enabled() or run_enabled()


def _clear_run() -> bool:
    """Remove an old HKCU Run entry from an earlier version."""
    if os.name != "nt":
        return False
    try:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                                winreg.KEY_SET_VALUE) as key:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
        except FileNotFoundError:
            pass
        return True
    except (OSError, ImportError):
        return False


def _set_task(on: bool, user_id: str | None = None) -> bool:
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
            fh.write(_task_xml(user_id))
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


def apply_task_helper(on: bool, user_id: str = "") -> bool:
    """Helper run with administrator permissions. Only changes the task."""
    if os.name != "nt":
        return False
    if on:
        target = str(user_id or "").strip() or _current_user()
        return bool(_set_task(True, target) and task_is_elevated())
    return bool(_set_task(False) or not task_enabled())


def _helper_command(mode: str, user_id: str) -> tuple[str, str, str]:
    """Return (program, arguments, folder) for the approved helper copy."""
    runner, script = _runner()
    if script is None:
        program = str(Path(runner).resolve())
        args = ["--autostart-task", mode, "--autostart-user", user_id]
        cwd = str(Path(program).parent)
    else:
        program = runner
        args = [script, "--autostart-task", mode, "--autostart-user", user_id]
        cwd = str(Path(script).parent)
    return program, subprocess.list2cmdline(args), cwd


def _launch_and_wait(verb: str, program: str, params: str = "", cwd: str = "",
                     timeout: float = 60.0) -> tuple[bool, int]:
    """Start a program with ShellExecuteExW and wait for it to exit.

    Returns (success, Windows error code). Success is true only for exit code
    zero. Error code 0 with success false means the helper ran but failed, or
    the wait timed out.
    """
    if os.name != "nt":
        return False, 0
    try:
        from ctypes import wintypes
    except ImportError:
        return False, 0

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("fMask", wintypes.ULONG),
            ("hwnd", wintypes.HWND),
            ("lpVerb", wintypes.LPCWSTR),
            ("lpFile", wintypes.LPCWSTR),
            ("lpParameters", wintypes.LPCWSTR),
            ("lpDirectory", wintypes.LPCWSTR),
            ("nShow", ctypes.c_int),
            ("hInstApp", wintypes.HANDLE),
            ("lpIDList", ctypes.c_void_p),
            ("lpClass", wintypes.LPCWSTR),
            ("hkeyClass", wintypes.HANDLE),
            ("dwHotKey", wintypes.DWORD),
            ("hIcon", wintypes.HANDLE),
            ("hProcess", wintypes.HANDLE),
        ]

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
    shell32.ShellExecuteExW.restype = wintypes.BOOL
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = _SEE_MASK_NOCLOSEPROCESS | _SEE_MASK_NOASYNC
    info.hwnd = None
    info.lpVerb = verb
    info.lpFile = program
    info.lpParameters = params or None
    info.lpDirectory = cwd or None
    info.nShow = _SW_HIDE
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        return False, ctypes.get_last_error()
    handle = info.hProcess
    if not handle:
        return False, ctypes.get_last_error()
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    try:
        wait = kernel32.WaitForSingleObject(handle, max(1, int(timeout * 1000)))
        if wait != _WAIT_OBJECT_0:
            return False, 0
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False, ctypes.get_last_error()
        return code.value == 0, 0
    finally:
        kernel32.CloseHandle(handle)


def _elevated_change(mode: str) -> str:
    """Ask Windows for administrator approval and run the helper copy."""
    user_id = _current_user()
    program, params, cwd = _helper_command(mode, user_id)
    ok, error = _launch_and_wait("runas", program, params, cwd, timeout=60.0)
    if ok:
        return OK
    if error == _ERROR_CANCELLED:
        return CANCELLED
    return FAILED


def apply_enabled(on: bool) -> str:
    """Turn the administrator start task on or off.

    Returns OK, CANCELLED (the Windows approval prompt was closed), NOT_ADMIN
    (the account is not in the Administrators group) or FAILED. Turning on
    asks for administrator approval when the app is not elevated.
    """
    if os.name != "nt":
        return FAILED
    want = bool(on)
    if want:
        if not is_admin_account():
            return NOT_ADMIN
        # Remove an old non-elevated Run entry first, so it cannot start the
        # app beside the elevated task at sign-in.
        if not _clear_run() or run_enabled():
            return FAILED
        if is_elevated():
            if not _set_task(True) or not task_is_elevated():
                return FAILED
        else:
            result = _elevated_change("on")
            if result != OK:
                return result
            if not task_enabled() or not task_is_elevated():
                return FAILED
        return OK
    # Turn off: remove the task first. The user who created it can usually
    # delete it without elevation; if Windows refuses, ask for approval.
    if task_enabled():
        if not _set_task(False):
            if is_elevated():
                _clear_run()
                return FAILED
            result = _elevated_change("off")
            if result != OK:
                _clear_run()
                return result
    _clear_run()
    return OK if not enabled() else FAILED


def set_enabled(on: bool) -> bool:
    return apply_enabled(on) == OK

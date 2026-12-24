"""Windows notifications.

Uses the built-in Windows toast system through PowerShell (no third-party
package) and falls back to a taskbar flash when toasts are disabled by policy.

The app registers its own AppUserModelID (AUMID) in HKEY_CURRENT_USER so the
notification header shows "Weather Alert Monitor" instead of "Windows PowerShell".
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

AUMID = "WeatherAlertMonitor.Desktop"
DISPLAY_NAME = "Weather Alert Monitor"
_PS_FALLBACK_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
_CREATE_NO_WINDOW = 0x08000000

_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
try {
  [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
  [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
  $template = @'
<toast activationType="protocol" launch="@LINK@" duration="@DURATION@">
  <visual>
    <binding template="ToastGeneric">
      <text>@TITLE@</text>
      <text>@BODY@</text>
      <text placement="attribution">@ATTRIBUTION@</text>
    </binding>
  </visual>
  @ACTIONS@
  <audio silent="true" />
</toast>
'@
  $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
  $xml.LoadXml($template)
  $toast = New-Object Windows.UI.Notifications.ToastNotification $xml
  $notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('@APPID@')
  $notifier.Show($toast)
  Write-Output 'WAM-TOAST-OK'
  exit 0
} catch {
  Write-Output ('WAM-TOAST-ERR ' + $_.Exception.Message)
  exit 3
}
"""


def _ps_escape(text: str) -> str:
    text = (text or "").replace("\r", " ").replace("\n", " ")
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&#39;"))


def _run_powershell(script: str, timeout: float = 12.0) -> tuple[bool, str]:
    if os.name != "nt":
        return False, "not windows"
    flags = _CREATE_NO_WINDOW
    try:
        # Plain command text in a process without a window. Do not use an
        # encoded command or an execution-policy bypass: antivirus heuristics
        # treat hidden encoded PowerShell as malicious.
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=timeout, creationflags=flags,
            text=True, encoding="utf-8", errors="replace",
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode == 0 and "WAM-TOAST-OK" in out, out.strip()


def _exe_path() -> Path | None:
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    return app_icon_path()


def protocol_command() -> str:
    """Command line that Windows runs for a wam:// link."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" "%1"'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    runner = pythonw if pythonw.exists() else Path(sys.executable)
    main = Path(sys.argv[0]).resolve()
    return f'"{runner}" "{main}" "%1"'


def register() -> bool:
    """Register the app id and the wam:// command so toasts work."""
    if os.name != "nt":
        return False
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\Classes\AppUserModelId\\" + AUMID) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, DISPLAY_NAME)
            winreg.SetValueEx(key, "ShowInSettings", 0, winreg.REG_DWORD, 1)
            icon = _exe_path()
            if icon is not None:
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(icon))
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\wam") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, "URL:Weather Alert Monitor")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                              r"Software\Classes\wam\shell\open\command") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, protocol_command())
        return True
    except OSError:
        return False


def set_process_aumid() -> None:
    """Group the taskbar button under our own app id."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(AUMID)
    except Exception:
        pass


def toast_supported() -> bool:
    return os.name == "nt"


_ACTIONS = r"""
  <actions>
    <action content="Open alerts" arguments="wam://alerts" activationType="protocol" />
    <action content="Open radar" arguments="wam://radar" activationType="protocol" />
    <action content="Snooze 1 hour" arguments="wam://snooze" activationType="protocol" />
  </actions>"""


def _actions_xml(ack_link: str = "") -> str:
    if not ack_link:
        return _ACTIONS
    extra = ('\n    <action content="Acknowledge" arguments="'
             + _ps_escape(ack_link) + '" activationType="protocol" />')
    return _ACTIONS.replace("<actions>", "<actions>" + extra, 1)


def _show(app_id: str, title: str, body: str, link: str, duration: str,
          actions: bool = False, ack_link: str = "") -> tuple[bool, str]:
    script = (_SCRIPT
              .replace("@TITLE@", _ps_escape(title))
              .replace("@BODY@", _ps_escape(body))
              .replace("@LINK@", _ps_escape(link))
              .replace("@DURATION@", duration)
              .replace("@ATTRIBUTION@", _ps_escape(DISPLAY_NAME))
              .replace("@ACTIONS@", _actions_xml(ack_link) if actions else "")
              .replace("@APPID@", app_id.replace("'", "''")))
    return _run_powershell(script)


def show_toast_result(title: str, body: str, link: str = "", severity: str = "moderate",
                      duration: str = "long", actions: bool = False,
                      ack_link: str = "") -> tuple[bool, str]:
    """Show a native toast and return (accepted, diagnostic text).

    If action buttons are rejected, a plain toast is sent before giving up.
    """
    link = link or "wam://alerts"

    def call_show(app_id, use_actions):
        if ack_link:
            try:
                return _show(app_id, title, body, link, duration, use_actions,
                             ack_link=ack_link)
            except TypeError:
                pass
        return _show(app_id, title, body, link, duration, use_actions)

    ok, out = call_show(AUMID, actions)
    if ok:
        return True, out or "WAM-TOAST-OK"
    ok2, out2 = call_show(_PS_FALLBACK_ID, actions)
    if ok2:
        return True, out2 or "WAM-TOAST-OK"
    if actions:
        # Some Windows builds reject action buttons. Send a plain toast instead.
        ok3, out3 = call_show(AUMID, False)
        if ok3:
            return True, out3 or "WAM-TOAST-OK (no action buttons)"
        ok4, out4 = call_show(_PS_FALLBACK_ID, False)
        if ok4:
            return True, out4 or "WAM-TOAST-OK (no action buttons)"
        out = out3 or out4 or out2 or out
    else:
        out = out2 or out
    return False, out or "Windows did not accept the notification"


def show_toast(title: str, body: str, link: str = "", severity: str = "moderate",
               duration: str = "long", actions: bool = False) -> bool:
    """Show a native Windows notification. Returns True when Windows took it."""
    ok, _ = show_toast_result(title, body, link=link, severity=severity,
                              duration=duration, actions=actions)
    return ok


def show_toast_verbose(title: str, body: str, link: str = "",
                       duration: str = "long", actions: bool = False) -> tuple[bool, str]:
    """Same path as show_toast, with the diagnostic text for the settings test."""
    return show_toast_result(title, body, link=link, duration=duration, actions=actions)


def show_test_toast() -> bool:
    return show_toast(
        "Test notification",
        "Weather Alert Monitor can show Windows alerts. The name above is the app.",
        severity="moderate",
    )


def show_alert_toast(title: str, body: str, severity: str = "moderate",
                     ack_ids=None) -> tuple[bool, str]:
    """Send one alert notification with action buttons and an optional
    Acknowledge button for severe or extreme alerts."""
    ack_link = ""
    if ack_ids:
        ids = [ack_ids] if isinstance(ack_ids, str) else list(ack_ids)
        cleaned = [urllib.parse.quote(str(item), safe="") for item in ids if str(item or "").strip()]
        if cleaned:
            ack_link = "wam://ack?ids=" + ",".join(cleaned)
    return show_toast_result(title, body, link="wam://alerts", severity=severity,
                             duration="long", actions=True, ack_link=ack_link)


def flash_window(hwnd: int) -> None:
    if os.name != "nt" or not hwnd:
        return
    try:
        class FLASHWINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_uint), ("hwnd", ctypes.c_void_p),
                        ("dwFlags", ctypes.c_uint), ("uCount", ctypes.c_uint),
                        ("dwTimeout", ctypes.c_uint)]
        info = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x00000003 | 0x0000000C, 4, 0)
        ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
    except Exception:
        pass


def set_dark_title_bar(hwnd: int) -> None:
    if os.name != "nt" or not hwnd:
        return
    try:
        root = ctypes.windll.user32.GetAncestor(hwnd, 2) or hwnd
        value = ctypes.c_int(1)
        for attr in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    ctypes.c_void_p(root), ctypes.c_int(attr),
                    ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def dpi_aware() -> None:
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def app_icon_path() -> Path | None:
    """Find the icon in the bundle, or next to the source files."""
    from . import config
    p = config.resource_path("assets", "icon.ico")
    return p if p.exists() else None

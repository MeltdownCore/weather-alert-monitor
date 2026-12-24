"""Offline checks for administrator start-with-Windows (1.3.3).

No real UAC prompt, Task Scheduler task or network call is used.
Run with: python tools/check_133_admin_start.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

base = Path(tempfile.gettempdir()) / "wam_133_appdata"
base.mkdir(parents=True, exist_ok=True)
os.environ["LOCALAPPDATA"] = str(base)

from weather_monitor import autostart, config, i18n  # noqa: E402
from weather_monitor.ui import settings_view  # noqa: E402
from weather_monitor.ui.settings_view import SettingsPage  # noqa: E402
import main as main_module  # noqa: E402

failures = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f" - {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- version and XML
check("version is 1.5.2", config.VERSION == "1.5.2", config.VERSION)
check("is_admin_account returns a bool", isinstance(autostart.is_admin_account(), bool))
xml = autostart._task_xml()
check("autostart task has a logon trigger", "<LogonTrigger>" in xml)
check("autostart task asks for highest privileges",
      "<RunLevel>HighestAvailable</RunLevel>" in xml)
check("autostart task has no low-privilege run level", "LeastPrivilege" not in xml)
check("autostart task restarts on failure", "<RestartOnFailure>" in xml)
check("autostart task does not wake the PC", "<WakeToRun>false</WakeToRun>" in xml)
check("autostart task has no time limit", "<ExecutionTimeLimit>PT0S</ExecutionTimeLimit>" in xml)
check("autostart task uses the interactive token", "<LogonType>InteractiveToken</LogonType>" in xml)
check("autostart XML escapes special characters",
      autostart._xml_escape('a&b<c>"') == "a&amp;b&lt;c&gt;&quot;")
custom_xml = autostart._task_xml(user_id=r"LAB\A&B")
check("autostart XML uses the given user and escapes it",
      custom_xml.count(r"<UserId>LAB\A&amp;B</UserId>") == 2)
with patch.dict(os.environ, {"USERDOMAIN": "LAB", "USERNAME": "alice"}):
    check("autostart XML uses the signed-in user",
          autostart._task_xml().count(r"<UserId>LAB\alice</UserId>") == 2)


# ---------------------------------------------------------------- task query
class FakeProc:
    def __init__(self, returncode=0, stdout=b""):
        self.returncode = returncode
        self.stdout = stdout


with patch.object(autostart.subprocess, "run",
                  return_value=FakeProc(0, b"<RunLevel>HighestAvailable</RunLevel>")) as run:
    check("task_is_elevated reads HighestAvailable", autostart.task_is_elevated())
    args = run.call_args.args[0]
    check("task query asks for the task XML",
          args == ["schtasks.exe", "/Query", "/TN", autostart.TASK_NAME, "/XML"], args)
with patch.object(autostart.subprocess, "run", return_value=FakeProc(0, b"<Task></Task>")):
    check("task_is_elevated rejects a task without RunLevel", not autostart.task_is_elevated())
with patch.object(autostart.subprocess, "run", return_value=FakeProc(1, b"")):
    check("task_is_elevated is false when the task is missing", not autostart.task_is_elevated())
with patch.object(autostart.subprocess, "run",
                  return_value=FakeProc(0, "<RunLevel>HighestAvailable</RunLevel>".encode("utf-16"))):
    check("task_is_elevated reads UTF-16 task XML", autostart.task_is_elevated())


# ---------------------------------------------------------------- direct task writes
seen = {}


def fake_create_run(cmd, **kwargs):
    seen["cmd"] = cmd
    if "/Create" in cmd:
        xml_path = cmd[cmd.index("/XML") + 1]
        seen["xml_path"] = xml_path
        seen["xml"] = Path(xml_path).read_text(encoding="utf-16")
    return FakeProc(1 if seen.get("fail_create") else 0)


with patch.object(autostart, "_exec_parts", return_value=(r"C:\Apps\WeatherAlertMonitor.exe", "")), \
     patch.object(autostart.subprocess, "run", fake_create_run), \
     patch.object(autostart, "task_enabled", return_value=True):
    ok = autostart._set_task(True, r"LAB\alice")
check("_set_task creates the task with schtasks", ok and seen.get("cmd") == [
    "schtasks.exe", "/Create", "/TN", autostart.TASK_NAME, "/XML", seen.get("xml_path"), "/F"],
    seen.get("cmd"))
check("_set_task writes the elevated XML for the user",
      "<RunLevel>HighestAvailable</RunLevel>" in seen.get("xml", "")
      and r"<UserId>LAB\alice</UserId>" in seen.get("xml", "")
      and r"<Command>C:\Apps\WeatherAlertMonitor.exe</Command>" in seen.get("xml", ""))
check("_set_task removes the temporary XML file",
      bool(seen.get("xml_path")) and not Path(seen["xml_path"]).exists())

seen.clear()
seen["fail_create"] = True
with patch.object(autostart, "_exec_parts", return_value=(r"C:\Apps\WeatherAlertMonitor.exe", "")), \
     patch.object(autostart.subprocess, "run", fake_create_run), \
     patch.object(autostart, "task_enabled", return_value=True):
    failed = autostart._set_task(True, r"LAB\alice")
check("_set_task reports a rejected create", not failed)
check("_set_task removes the XML after a rejected create",
      bool(seen.get("xml_path")) and not Path(seen["xml_path"]).exists())

with patch.object(autostart.subprocess, "run", return_value=FakeProc(0)) as run:
    ok = autostart._set_task(False)
check("_set_task deletes the task", ok and run.call_args.args[0] == [
    "schtasks.exe", "/Delete", "/TN", autostart.TASK_NAME, "/F"], run.call_args)
with patch.object(autostart.subprocess, "run", return_value=FakeProc(1)), \
     patch.object(autostart, "task_enabled", return_value=False):
    check("_set_task accepts an already missing task", autostart._set_task(False))
with patch.object(autostart.subprocess, "run", return_value=FakeProc(1)), \
     patch.object(autostart, "task_enabled", return_value=True):
    check("_set_task reports a failed delete", not autostart._set_task(False))


# ---------------------------------------------------------------- enable/disable logic
class FakeSystem:
    """Small stand-in for Task Scheduler, the Run key and the approval helper."""

    def __init__(self, elevated=False, admin_account=True, task=False, admin=False, run=False):
        self.elevated = elevated
        self.admin_account = admin_account
        self.task = task
        self.admin = admin
        self.run = run
        self.calls = []
        self.cancel = False
        self.fail_helper = False
        self.helper_creates_admin = True
        self.delete_direct = True
        self.create_direct = True
        self.clear_run_ok = True

    def is_elevated(self):
        return self.elevated

    def is_admin_account(self):
        return self.admin_account

    def task_enabled(self):
        return self.task

    def task_is_elevated(self):
        return bool(self.task and self.admin)

    def admin_enabled(self):
        return self.task_is_elevated()

    def run_enabled(self):
        return self.run

    def enabled(self):
        return self.task_enabled() or self.run_enabled()

    def _clear_run(self):
        self.calls.append(("_clear_run",))
        if self.clear_run_ok:
            self.run = False
        return self.clear_run_ok

    def _set_task(self, on, user_id=None):
        self.calls.append(("_set_task", on, user_id))
        if on:
            if not self.create_direct:
                return False
            self.task = True
            self.admin = True
            return True
        if not self.delete_direct:
            return False
        self.task = False
        self.admin = False
        return True

    def _elevated_change(self, mode):
        self.calls.append(("_elevated_change", mode))
        if self.cancel:
            return autostart.CANCELLED
        if self.fail_helper:
            return autostart.FAILED
        if mode == "on":
            self.task = True
            self.admin = self.helper_creates_admin
        else:
            self.task = False
            self.admin = False
        return autostart.OK


@contextmanager
def fake_system(fake):
    with patch.object(autostart, "is_elevated", fake.is_elevated), \
         patch.object(autostart, "is_admin_account", fake.is_admin_account), \
         patch.object(autostart, "task_enabled", fake.task_enabled), \
         patch.object(autostart, "task_is_elevated", fake.task_is_elevated), \
         patch.object(autostart, "admin_enabled", fake.admin_enabled), \
         patch.object(autostart, "run_enabled", fake.run_enabled), \
         patch.object(autostart, "enabled", fake.enabled), \
         patch.object(autostart, "_clear_run", fake._clear_run), \
         patch.object(autostart, "_set_task", fake._set_task), \
         patch.object(autostart, "_elevated_change", fake._elevated_change):
        yield fake


fake = FakeSystem(elevated=False, run=True)
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("non-elevated enable asks for approval and succeeds", result == autostart.OK, result)
check("enable removes the old Run entry before asking for approval",
      fake.calls.index(("_clear_run",)) < fake.calls.index(("_elevated_change", "on")),
      fake.calls)
check("non-elevated enable uses the helper, not a direct task write",
      ("_set_task", True, None) not in fake.calls, fake.calls)
check("enable creates the administrator task", fake.task and fake.admin)
check("enable removes the old Run entry", not fake.run)

fake = FakeSystem(elevated=False, admin_account=False, run=True)
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("standard account is rejected with a clear result", result == autostart.NOT_ADMIN, result)
check("standard account does not ask for approval or create a task",
      fake.calls == [] and not fake.task and fake.run, fake.calls)

fake = FakeSystem(elevated=False, run=True)
fake.clear_run_ok = False
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("enable fails when the old Run entry cannot be removed",
      result == autostart.FAILED and not fake.task and fake.run
      and ("_elevated_change", "on") not in fake.calls, fake.calls)

fake = FakeSystem(elevated=False, run=True)
fake.cancel = True
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("cancelled approval leaves start off", result == autostart.CANCELLED and not fake.task, result)
check("cancelled approval leaves no old Run entry", not fake.run, fake.calls)

fake = FakeSystem(elevated=False, run=True)
fake.fail_helper = True
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("failed helper leaves start off", result == autostart.FAILED and not fake.task, result)
check("failed helper leaves no old Run entry", not fake.run, fake.calls)

fake = FakeSystem(elevated=False)
fake.helper_creates_admin = False
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("enable fails when the new task is not elevated", result == autostart.FAILED, result)

fake = FakeSystem(elevated=True, run=True)
with fake_system(fake):
    result = autostart.apply_enabled(True)
check("elevated enable writes the task directly", result == autostart.OK
      and ("_set_task", True, None) in fake.calls
      and ("_elevated_change", "on") not in fake.calls, fake.calls)
check("elevated enable clears the old Run entry", not fake.run)

fake = FakeSystem(elevated=True, task=True, admin=True, run=True)
with fake_system(fake):
    result = autostart.apply_enabled(False)
check("disable removes the task and Run entry without a prompt",
      result == autostart.OK and not fake.task and not fake.run
      and ("_elevated_change", "off") not in fake.calls, fake.calls)

fake = FakeSystem(elevated=False, task=True, admin=True, run=True)
fake.delete_direct = False
with fake_system(fake):
    result = autostart.apply_enabled(False)
check("disable asks for approval when Windows refuses the direct delete",
      result == autostart.OK and not fake.task and not fake.run
      and ("_elevated_change", "off") in fake.calls, fake.calls)

fake = FakeSystem(elevated=False, task=True, admin=True)
fake.delete_direct = False
fake.cancel = True
with fake_system(fake):
    result = autostart.apply_enabled(False)
check("cancelled disable keeps the task on", result == autostart.CANCELLED and fake.task, result)

fake = FakeSystem(elevated=False, task=True, admin=True, run=True)
fake.delete_direct = False
fake.fail_helper = True
with fake_system(fake):
    result = autostart.apply_enabled(False)
check("failed disable keeps the task on and clears the old Run entry",
      result == autostart.FAILED and fake.task and not fake.run, fake.calls)

fake = FakeSystem(elevated=False, task=True, admin=False)
with fake_system(fake):
    legacy = autostart.admin_enabled()
    result = autostart.apply_enabled(True)
check("legacy low-privilege task is not reported as administrator start", not legacy)
check("turning on a legacy task upgrades it through the helper",
      result == autostart.OK and fake.admin and ("_elevated_change", "on") in fake.calls,
      fake.calls)

fake = FakeSystem(elevated=False)
fake.cancel = True
with fake_system(fake):
    check("set_enabled keeps its bool result", autostart.set_enabled(True) is False)
fake = FakeSystem(elevated=False)
with fake_system(fake):
    check("set_enabled returns true on success", autostart.set_enabled(True) is True)


# ---------------------------------------------------------------- helper command and launch
with patch.object(autostart.sys, "frozen", True, create=True), \
     patch.object(autostart.sys, "executable", r"C:\Apps\Weather Alert Monitor.exe"):
    program, params, cwd = autostart._helper_command("on", r"PC\alice")
check("frozen helper uses the app exe", program == r"C:\Apps\Weather Alert Monitor.exe", program)
check("frozen helper passes the mode and user",
      "--autostart-task on" in params and "--autostart-user" in params and r"PC\alice" in params,
      params)
check("frozen helper starts in the app folder", cwd == r"C:\Apps", cwd)

with patch.object(autostart.sys, "frozen", False, create=True), \
     patch.object(autostart.sys, "argv", [str(ROOT / "main.py")]):
    program, params, cwd = autostart._helper_command("off", r"PC\alice")
check("source helper uses pythonw or python",
      program.lower().endswith(("pythonw.exe", "python.exe")), program)
check("source helper passes main.py, mode and user",
      str(ROOT / "main.py") in params and "--autostart-task off" in params
      and r"PC\alice" in params, params)
check("source helper starts in the project folder", cwd == str(ROOT), cwd)

if os.name == "nt":
    comspec = os.environ.get("ComSpec", "cmd.exe")
    ok, err = autostart._launch_and_wait("open", comspec, "/c exit 0", str(ROOT), timeout=15)
    check("ShellExecuteEx launch waits for exit code 0", ok and err == 0, (ok, err))
    ok, err = autostart._launch_and_wait("open", comspec, "/c exit 7", str(ROOT), timeout=15)
    check("ShellExecuteEx launch reports a nonzero exit", not ok and err == 0, (ok, err))

with patch.object(autostart, "_current_user", return_value=r"PC\alice"), \
     patch.object(autostart, "_helper_command", return_value=("prog.exe", "--x", r"C:\Apps")) as cmd, \
     patch.object(autostart, "_launch_and_wait", return_value=(True, 0)) as launch:
    result = autostart._elevated_change("on")
check("elevated helper uses the runas verb", result == autostart.OK
      and launch.call_args.args[0] == "runas", launch.call_args)
check("elevated helper passes the helper command",
      launch.call_args.args[1:4] == ("prog.exe", "--x", r"C:\Apps"), launch.call_args)
with patch.object(autostart, "_helper_command", return_value=("prog.exe", "", "")), \
     patch.object(autostart, "_launch_and_wait", return_value=(False, 1223)):
    check("closing the approval prompt is reported as cancelled",
          autostart._elevated_change("on") == autostart.CANCELLED)
with patch.object(autostart, "_helper_command", return_value=("prog.exe", "", "")), \
     patch.object(autostart, "_launch_and_wait", return_value=(False, 5)):
    check("other launch errors are reported as failed",
          autostart._elevated_change("on") == autostart.FAILED)
with patch.object(autostart, "_helper_command", return_value=("prog.exe", "", "")), \
     patch.object(autostart, "_launch_and_wait", return_value=(False, 0)):
    check("a nonzero helper exit is reported as failed",
          autostart._elevated_change("on") == autostart.FAILED)


# ---------------------------------------------------------------- helper mode
with patch.object(autostart, "_set_task", return_value=True) as set_task, \
     patch.object(autostart, "task_is_elevated", return_value=True):
    ok = autostart.apply_task_helper(True, r"LAB\alice")
check("helper creates the task for the given user", ok and set_task.call_args.args == (True, r"LAB\alice"),
      set_task.call_args)
with patch.object(autostart, "_current_user", return_value=r"LAB\bob"), \
     patch.object(autostart, "_set_task", return_value=True) as set_task, \
     patch.object(autostart, "task_is_elevated", return_value=True):
    ok = autostart.apply_task_helper(True, "")
check("helper falls back to the current user", ok and set_task.call_args.args == (True, r"LAB\bob"),
      set_task.call_args)
with patch.object(autostart, "_set_task", return_value=True), \
     patch.object(autostart, "task_is_elevated", return_value=False):
    check("helper rejects a task that is not elevated", not autostart.apply_task_helper(True, r"LAB\alice"))
with patch.object(autostart, "_set_task", return_value=True) as set_task:
    ok = autostart.apply_task_helper(False, r"LAB\alice")
check("helper deletes the task", ok and set_task.call_args.args == (False,), set_task.call_args)
with patch.object(autostart, "_set_task", return_value=False), \
     patch.object(autostart, "task_enabled", return_value=False):
    check("helper accepts an already missing task on off", autostart.apply_task_helper(False))
with patch.object(autostart, "_set_task", return_value=False), \
     patch.object(autostart, "task_enabled", return_value=True):
    check("helper reports a task that could not be deleted", not autostart.apply_task_helper(False))


# ---------------------------------------------------------------- main helper arguments
def run_main_helper(argv, helper_result=True):
    seen = {}

    def fake_helper(on, user_id=""):
        seen["on"] = on
        seen["user"] = user_id
        return helper_result

    with patch.object(sys, "argv", argv), \
         patch.object(autostart, "apply_task_helper", fake_helper), \
         patch.object(main_module.commands, "claim_single_instance",
                      side_effect=AssertionError("helper must not claim the app mutex")), \
         patch.object(main_module.toasts, "dpi_aware",
                      side_effect=AssertionError("helper must not start the UI")):
        try:
            code = main_module.main()
        except SystemExit as exc:
            code = exc.code
    return code, seen


code, seen = run_main_helper(["WeatherAlertMonitor.exe", "--autostart-task", "on",
                              "--autostart-user", r"PC\alice"])
check("main helper accepts on and the user", code == 0 and seen == {"on": True, "user": r"PC\alice"},
      (code, seen))
code, seen = run_main_helper(["WeatherAlertMonitor.exe", "--autostart-task", "off"])
check("main helper accepts off", code == 0 and seen == {"on": False, "user": ""}, (code, seen))
code, seen = run_main_helper(["WeatherAlertMonitor.exe", "--autostart-task", "on"], helper_result=False)
check("main helper returns 1 on failure", code == 1, code)


# ---------------------------------------------------------------- Settings messages
class FakeToggle:
    def __init__(self, value=False):
        self.value = bool(value)

    def set(self, value):
        self.value = bool(value)


class FakeLabel:
    def __init__(self):
        self.options = {}

    def config(self, **kwargs):
        self.options.update(kwargs)


class FakeSettings:
    def __init__(self):
        self.data = {}
        self.saved = 0

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        self.saved += 1


class InlineThread:
    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.target = target
        self.args = args or ()

    def start(self):
        self.target(*self.args)


class DeferredThread:
    last = None

    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.target = target
        self.args = args or ()
        DeferredThread.last = self

    def start(self):
        pass


def fake_page():
    page = SettingsPage.__new__(SettingsPage)
    page.app = SimpleNamespace(settings=FakeSettings(), _closing=False)
    page.autostart_toggle = FakeToggle()
    page.autostart_status = FakeLabel()
    page._autostart_busy = False
    page._ui = lambda callback: callback()
    page.update_idletasks = lambda: None
    return page


page = fake_page()
with patch.object(settings_view.threading, "Thread", DeferredThread), \
     patch.object(autostart, "apply_enabled", return_value=autostart.OK) as apply:
    page._set_autostart(True)
check("Settings shows the waiting message while approval is open",
      page.autostart_status.options.get("text") == i18n.t("settings.autostart_wait")
      and page._autostart_busy and not apply.called)
with patch.object(autostart, "apply_enabled", return_value=autostart.OK), \
     patch.object(autostart, "enabled", return_value=True), \
     patch.object(autostart, "admin_enabled", return_value=True):
    DeferredThread.last.target(*DeferredThread.last.args)
check("Settings shows the ready message after approval",
      page.autostart_toggle.value and page._autostart_busy is False
      and page.autostart_status.options.get("text") == i18n.t("settings.autostart_ready")
      and page.app.settings.data.get("autostart") is True, page.autostart_status.options)

page = fake_page()
with patch.object(settings_view.threading, "Thread", InlineThread), \
     patch.object(autostart, "apply_enabled", return_value=autostart.CANCELLED), \
     patch.object(autostart, "enabled", return_value=False), \
     patch.object(autostart, "admin_enabled", return_value=False):
    page._set_autostart(True)
check("Settings resets the switch after a cancelled prompt",
      page.autostart_toggle.value is False
      and page.autostart_status.options.get("text") == i18n.t("settings.autostart_cancelled")
      and page.app.settings.data.get("autostart") is False, page.autostart_status.options)

page = fake_page()
with patch.object(settings_view.threading, "Thread", InlineThread), \
     patch.object(autostart, "apply_enabled", return_value=autostart.NOT_ADMIN), \
     patch.object(autostart, "enabled", return_value=False), \
     patch.object(autostart, "admin_enabled", return_value=False):
    page._set_autostart(True)
check("Settings explains that an administrator account is needed",
      page.autostart_toggle.value is False
      and page.autostart_status.options.get("text") == i18n.t("settings.autostart_not_admin")
      and page.app.settings.data.get("autostart") is False, page.autostart_status.options)

page = fake_page()
with patch.object(settings_view.threading, "Thread", InlineThread), \
     patch.object(autostart, "apply_enabled", return_value=autostart.FAILED), \
     patch.object(autostart, "enabled", return_value=True), \
     patch.object(autostart, "admin_enabled", return_value=True):
    page._set_autostart(False)
check("Settings keeps the switch on when turning off fails",
      page.autostart_toggle.value is True
      and page.autostart_status.options.get("text") == i18n.t("settings.autostart_failed")
      and page.app.settings.data.get("autostart") is True, page.autostart_status.options)

page = fake_page()
with patch.object(settings_view.threading, "Thread", InlineThread), \
     patch.object(autostart, "apply_enabled", return_value=autostart.OK), \
     patch.object(autostart, "enabled", return_value=False), \
     patch.object(autostart, "admin_enabled", return_value=False):
    page._set_autostart(False)
check("Settings clears the message after turning off",
      page.autostart_toggle.value is False
      and page.autostart_status.options.get("text") == ""
      and page.app.settings.data.get("autostart") is False, page.autostart_status.options)

page = fake_page()
with patch.object(settings_view.threading, "Thread", InlineThread), \
     patch.object(autostart, "apply_enabled", return_value=autostart.OK), \
     patch.object(autostart, "enabled", return_value=True), \
     patch.object(autostart, "admin_enabled", return_value=False):
    page._set_autostart(True)
check("Settings warns when the start entry is not elevated",
      page.autostart_status.options.get("text") == i18n.t("settings.autostart_legacy"),
      page.autostart_status.options)

page = fake_page()
page._autostart_busy = True
with patch.object(settings_view.threading, "Thread", InlineThread), \
     patch.object(autostart, "apply_enabled") as apply, \
     patch.object(autostart, "enabled", return_value=True):
    page._set_autostart(False)
check("Settings ignores a second click while approval is open",
      not apply.called and page.autostart_toggle.value is True)

page = fake_page()
with patch.object(settings_view.messagebox, "askyesno", return_value=True), \
     patch.object(settings_view.messagebox, "showwarning") as warn, \
     patch.object(autostart, "set_enabled", return_value=False):
    page._reset_app()
check("Reset stops when the start task cannot be removed",
      warn.called and page.app._closing is False)

# ---------------------------------------------------------------- translations
new_keys = ("settings.autostart_note", "settings.autostart_wait", "settings.autostart_ready",
            "settings.autostart_not_admin", "settings.autostart_cancelled",
            "settings.autostart_failed", "settings.autostart_legacy",
            "settings.reset_autostart_failed")
for code in ("en", "es", "de", "fr"):
    i18n.set_language(code)
    missing = [key for key in new_keys if not i18n.t(key) or i18n.t(key) == key]
    check(f"autostart text exists in {code}", not missing, missing)
    check(f"autostart note mentions administrator in {code}",
          "administr" in i18n.t("settings.autostart_note").lower())
i18n.set_language("en")

shutil.rmtree(base, ignore_errors=True)
print()
if failures:
    print(f"{len(failures)} failure(s): {failures}")
    raise SystemExit(1)
print("0 failures")

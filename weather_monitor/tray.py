"""Windows notification-area icon, built with ctypes and no extra package."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import itertools
import os
import queue
import threading

_CLASS_IDS = itertools.count(1)

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_USER = 0x0400
WM_TRAY = WM_USER + 20
WM_TIP = WM_USER + 21
WM_NULL = 0
WM_COMMAND = 0x0111
WM_CONTEXTMENU = 0x007B
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205

NIM_ADD = 0
NIM_MODIFY = 1
NIM_DELETE = 2
NIF_MESSAGE = 0x1
NIF_ICON = 0x2
NIF_TIP = 0x4
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x10
MF_STRING = 0x0
MF_SEPARATOR = 0x800
TPM_RETURNCMD = 0x100
TPM_NONOTIFY = 0x80
TPM_RIGHTBUTTON = 0x2
HWND_MESSAGE = -3
CS_DBLCLKS = 0x0008


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("hWnd", ctypes.c_void_p),
        ("uID", ctypes.c_uint32),
        ("uFlags", ctypes.c_uint32),
        ("uCallbackMessage", ctypes.c_uint32),
        ("hIcon", ctypes.c_void_p),
        ("szTip", ctypes.c_wchar * 128),
        ("dwState", ctypes.c_uint32),
        ("dwStateMask", ctypes.c_uint32),
        ("szInfo", ctypes.c_wchar * 256),
        ("uVersion", ctypes.c_uint32),
        ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", ctypes.c_uint32),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", ctypes.c_void_p),
    ]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint,
                             ctypes.c_size_t, ctypes.c_ssize_t)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", ctypes.c_uint),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", ctypes.c_void_p),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", ctypes.c_wchar_p),
        ("lpszClassName", ctypes.c_wchar_p),
    ]


class TrayIcon:
    """Runs its own window and message pump in a background thread."""

    def __init__(self, icon_path: str, tooltip: str, labels: dict, on_ready=None):
        self.icon_path = str(icon_path)
        self.tip = (tooltip or "")[:120]
        self.labels = dict(labels)
        self.commands: queue.Queue = queue.Queue()
        self.hwnd = None
        self._nid = None
        self._thread = None
        self._ready = threading.Event()
        self._on_ready = on_ready
        self._user32 = None
        self._shell32 = None
        self._proc = None

    # ------------------------------------------------------------------ public
    def start(self) -> None:
        if os.name != "nt":
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="wam-tray")
        self._thread.start()
        self._ready.wait(3)

    def set_tooltip(self, text: str) -> None:
        self.tip = (text or "")[:120]
        if self.hwnd:
            try:
                self._user32.PostMessageW(self.hwnd, WM_TIP, 0, 0)
            except Exception:
                pass

    def stop(self) -> None:
        if self.hwnd and self._user32:
            try:
                self._user32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)
            except Exception:
                pass

    # ------------------------------------------------------------------ thread
    def _run(self) -> None:
        user32 = ctypes.windll.user32
        shell32 = ctypes.windll.shell32
        kernel32 = ctypes.windll.kernel32
        self._user32, self._shell32 = user32, shell32

        kernel32.GetModuleHandleW.restype = ctypes.c_void_p
        user32.DefWindowProcW.argtypes = [ctypes.c_void_p, ctypes.c_uint,
                                          ctypes.c_size_t, ctypes.c_ssize_t]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
        user32.UnregisterClassW.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p]
        user32.UnregisterClassW.restype = ctypes.c_int
        user32.CreateWindowExW.argtypes = [ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p,
                                           ctypes.c_uint, ctypes.c_int, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        user32.CreateWindowExW.restype = ctypes.c_void_p
        user32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint,
                                      ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        user32.LoadImageW.restype = ctypes.c_void_p
        user32.LoadIconW.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        user32.LoadIconW.restype = ctypes.c_void_p
        user32.CreatePopupMenu.restype = ctypes.c_void_p
        user32.AppendMenuW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                       ctypes.c_wchar_p]
        user32.DestroyMenu.argtypes = [ctypes.c_void_p]
        user32.TrackPopupMenu.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int,
                                          ctypes.c_int, ctypes.c_int, ctypes.c_void_p,
                                          ctypes.c_void_p]
        user32.TrackPopupMenu.restype = ctypes.c_int
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t,
                                        ctypes.c_ssize_t]
        user32.DestroyWindow.argtypes = [ctypes.c_void_p]
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), ctypes.c_void_p,
                                       ctypes.c_uint, ctypes.c_uint]
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        shell32.Shell_NotifyIconW.argtypes = [ctypes.c_uint32, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = ctypes.c_int

        hinst = kernel32.GetModuleHandleW(None)
        # Each tray thread registers its own window class. A rebuilt tray must
        # never reuse a class whose WNDPROC belonged to an earlier thread.
        class_name = f"WAMTrayWindow{os.getpid()}_{next(_CLASS_IDS)}"
        self._proc = WNDPROC(self._wndproc)
        wc = WNDCLASSW()
        wc.lpfnWndProc = self._proc
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        wc.style = CS_DBLCLKS
        try:
            user32.RegisterClassW(ctypes.byref(wc))
        except Exception:
            pass
        hwnd = user32.CreateWindowExW(0, ctypes.c_wchar_p(class_name),
                                      ctypes.c_wchar_p("Weather Alert Monitor"), 0,
                                      0, 0, 0, 0, ctypes.c_void_p(HWND_MESSAGE),
                                      None, hinst, None)
        self.hwnd = hwnd
        if not hwnd:
            try:
                user32.UnregisterClassW(ctypes.c_wchar_p(class_name), hinst)
            except Exception:
                pass
            self._ready.set()
            return

        icon = 0
        try:
            if os.path.exists(self.icon_path):
                icon = user32.LoadImageW(None, ctypes.c_wchar_p(self.icon_path),
                                         IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        except Exception:
            icon = 0
        if not icon:
            icon = user32.LoadIconW(None, ctypes.c_void_p(32512))

        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = hwnd
        nid.uID = 1
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAY
        nid.hIcon = icon
        nid.szTip = self.tip
        self._nid = nid
        try:
            shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        except Exception:
            pass
        self._ready.set()
        if self._on_ready:
            try:
                self._on_ready()
            except Exception:
                pass

        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            try:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
            except Exception:
                pass
            try:
                user32.DestroyWindow(hwnd)
            except Exception:
                pass
            try:
                # Release the class now that its window is gone, so the
                # callback thunk is no longer referenced by Windows.
                user32.UnregisterClassW(ctypes.c_wchar_p(class_name), hinst)
            except Exception:
                pass
            self.hwnd = None

    def _wndproc(self, hwnd, msg, wparam, lparam):
        user32 = self._user32
        if msg == WM_TRAY:
            low = int(lparam) & 0xFFFF
            if low == WM_LBUTTONDBLCLK:
                self.commands.put("open")
            elif low in (WM_RBUTTONUP, WM_CONTEXTMENU):
                self._menu()
            return 0
        if msg == WM_TIP:
            self._apply_tip()
            return 0
        if msg == WM_CLOSE:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _apply_tip(self) -> None:
        if self._nid is None:
            return
        try:
            self._nid.szTip = self.tip
            self._shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(self._nid))
        except Exception:
            pass

    def _menu(self) -> None:
        user32 = self._user32
        labels = self.labels
        items = [
            ("open", labels.get("open", "Open")),
            ("refresh", labels.get("refresh", "Refresh now")),
            ("mini", labels.get("mini", "Mini window")),
            None,
            ("pause", labels.get("pause", "Pause or resume monitoring")),
            ("snooze", labels.get("snooze", "Snooze 1 hour")),
            ("settings", labels.get("settings", "Settings")),
            None,
            ("quit", labels.get("quit", "Quit")),
        ]
        try:
            menu = user32.CreatePopupMenu()
            mapping = {}
            index = 1
            for item in items:
                if item is None:
                    user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                    continue
                cmd, label = item
                user32.AppendMenuW(menu, MF_STRING, index, ctypes.c_wchar_p(label))
                mapping[index] = cmd
                index += 1
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.SetForegroundWindow(self.hwnd)
            choice = user32.TrackPopupMenu(
                menu, TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_NONOTIFY,
                point.x, point.y, 0, self.hwnd, None)
            user32.DestroyMenu(menu)
            user32.PostMessageW(self.hwnd, WM_NULL, 0, 0)
            if choice in mapping:
                self.commands.put(mapping[choice])
        except Exception:
            pass

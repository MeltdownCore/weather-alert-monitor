"""Window self-capture used by the developer self-test (Windows only)."""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def _root_hwnd(hwnd: int) -> int:
    try:
        return ctypes.windll.user32.GetAncestor(hwnd, 2) or hwnd
    except Exception:
        return hwnd


def capture_client(widget, path: Path) -> bool:
    """Capture the Tk client window with PrintWindow (works while covered)."""
    return _print_window(widget.winfo_id(), path, client_only=True)


def capture_window(hwnd: int, path: Path) -> bool:
    """Capture a whole window, including its frame."""
    return _print_window(_root_hwnd(hwnd), path, client_only=False)


def _print_window(hwnd: int, path: Path, client_only: bool = True) -> bool:
    from PIL import Image
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    rect = RECT()
    getter = user32.GetClientRect if client_only else user32.GetWindowRect
    if not getter(hwnd, ctypes.byref(rect)):
        return False
    if client_only:
        w, h = rect.right, rect.bottom
    else:
        w, h = rect.right - rect.left, rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return False
    hdc = user32.GetDC(hwnd)
    mem = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mem, bmp)
    flags = 3 if client_only else 2
    ok = user32.PrintWindow(hwnd, mem, flags)
    if not ok:
        user32.PrintWindow(hwnd, mem, 0)
    info = BITMAPINFO()
    info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    info.bmiHeader.biWidth = w
    info.bmiHeader.biHeight = -h
    info.bmiHeader.biPlanes = 1
    info.bmiHeader.biBitCount = 32
    info.bmiHeader.biCompression = 0
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(info), 0)
    img = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")
    img.save(path)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mem)
    user32.ReleaseDC(hwnd, hdc)
    return True

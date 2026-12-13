# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build: one file, no console, trimmed module list."""

EXCLUDES = [
    "numpy", "scipy", "pandas", "matplotlib", "PySide6", "PyQt5", "PyQt6",
    "pygame", "sounddevice", "cffi", "pip", "setuptools", "pkg_resources",
    "unittest", "pydoc", "doctest", "test", "tkinter.test", "lib2to3",
    "multiprocessing.pool", "concurrent.futures.process", "sqlite3",
    "xmlrpc", "ftplib", "distutils", "ensurepip", "venv", "turtle",
    "pdb", "profile", "cProfile", "pstats", "trace", "curses",
    "PIL._avif", "PIL._webp", "PIL._imagingcms", "PIL._imagingmath",
    "PIL._imagingft",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=[
        ("CHANGELOG.md", "."),
        ("assets/icon.ico", "assets"),
    ],
    hiddenimports=["PIL._tkinter_finder"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="WeatherAlertMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico",
    version="build/version_info.txt",
)

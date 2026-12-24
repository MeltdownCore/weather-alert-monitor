# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build for the separate Director-enabled developer copy.

The normal release spec stays WeatherAlertMonitor.spec. This copy has its own
exe name and its own data folder; the visible app name and version are the same.
"""
import os

EXCLUDES = [
    "numpy", "scipy", "pandas", "matplotlib", "PySide6", "PyQt5", "PyQt6",
    "pygame", "sounddevice", "cffi", "pip", "setuptools", "pkg_resources",
    "unittest", "pydoc", "doctest", "test", "tkinter.test", "lib2to3",
    "multiprocessing.pool", "concurrent.futures.process", "sqlite3",
    "xmlrpc", "ftplib", "distutils", "ensurepip", "venv", "turtle",
    "pdb", "profile", "cProfile", "pstats", "trace", "curses",
    "tarfile", "bz2", "lzma", "_bz2", "_lzma",
    "statistics", "argparse", "gettext", "_pydecimal",
    # PIL: keep only the core drawing, PNG and Tk modules the app uses.
    "PIL.AvifImagePlugin", "PIL.BlpImagePlugin", "PIL.BmpImagePlugin",
    "PIL.BufrStubImagePlugin", "PIL.CurImagePlugin", "PIL.DcxImagePlugin",
    "PIL.DdsImagePlugin", "PIL.EpsImagePlugin", "PIL.FitsImagePlugin",
    "PIL.FliImagePlugin", "PIL.FpxImagePlugin", "PIL.FtexImagePlugin",
    "PIL.GbrImagePlugin", "PIL.GifImagePlugin",
    "PIL.GribStubImagePlugin", "PIL.Hdf5StubImagePlugin",
    "PIL.IcnsImagePlugin", "PIL.IcoImagePlugin", "PIL.ImImagePlugin",
    "PIL.ImageCms", "PIL.ImageDraw2", "PIL.ImageOps", "PIL.ImagePath",
    "PIL.ImageQt", "PIL.ImageShow",
    "PIL.ImageWin", "PIL.ImtImagePlugin", "PIL.IptcImagePlugin",
    "PIL.Jpeg2KImagePlugin",
    "PIL.McIdasImagePlugin", "PIL.MicImagePlugin", "PIL.MpegImagePlugin",
    "PIL.MpoImagePlugin", "PIL.MspImagePlugin",
    "PIL.PalmImagePlugin", "PIL.PcdImagePlugin", "PIL.PcxImagePlugin",
    "PIL.PdfImagePlugin", "PIL.PdfParser", "PIL.PixarImagePlugin",
    "PIL.PpmImagePlugin", "PIL.PsdImagePlugin", "PIL.QoiImagePlugin",
    "PIL.SgiImagePlugin", "PIL.SpiderImagePlugin", "PIL.SunImagePlugin",
    "PIL.TgaImagePlugin", "PIL.TiffImagePlugin", "PIL.WebPImagePlugin",
    "PIL.WmfImagePlugin", "PIL.XVThumbImagePlugin", "PIL.XbmImagePlugin",
    "PIL.XpmImagePlugin",
    "PIL._avif", "PIL._webp", "PIL._imagingcms", "PIL._imagingmath",
    "PIL._imagingft",
]

a = Analysis(
    ["main_dev.py"],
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


_UI_LANGS = ("en", "es", "de", "fr", "pt", "it", "nl", "pl")


def _keep_tcl_message(name: str) -> bool:
    base = os.path.basename(name)
    return base.split(".")[0].split("_")[0] in _UI_LANGS


def _keep_bundled_data(entry) -> bool:
    """Drop Tcl/Tk files that the app never loads."""
    name, source = entry[0].replace("\\", "/"), entry[1]
    if name.startswith("_tcl_data/tzdata"):
        return False
    if name.startswith("_tk_data/images/"):
        return False
    if name.startswith("_tcl_data/opt0.4/"):
        return False
    if name in ("_tcl_data/safe.tcl", "_tk_data/safetk.tcl", "_tk_data/console.tcl"):
        return False
    if (name.startswith("_tk_data/msgs/") or name.startswith("_tcl_data/msgs/")) \
            and not _keep_tcl_message(name):
        return False
    if name.startswith("_tcl_data/encoding/") and name.endswith(".enc"):
        try:
            if os.path.getsize(source) > 3000:
                return False
        except OSError:
            pass
    if name.startswith("tcl8/8.5/tcltest-") or name.startswith("tcl8/8.6/http-"):
        return False
    return True


a.datas = [entry for entry in a.datas if _keep_bundled_data(entry)]
# Windows 10 and 11 include the Universal C Runtime in System32.
a.binaries = [entry for entry in a.binaries
              if os.path.basename(entry[0].replace("\\", "/")).lower() != "ucrtbase.dll"]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="WeatherAlertMonitorDev",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    # UPX is off on purpose: packed executables trigger antivirus false
    # positives such as Defender Trojan:Win32/Bearfoos.A!ml.
    upx=False,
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

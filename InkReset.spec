# -*- mode: python ; coding: utf-8 -*-
# Budowanie:
#   pyinstaller InkReset.spec                    -> dist\InkReset\InkReset.exe  (folder, do instalatora)
#   set INKRESET_ONEFILE=1 & pyinstaller ...     -> dist\InkReset.exe           (jeden plik, wersja przenośna)
import os
from PyInstaller.utils.hooks import collect_all

ONEFILE = os.environ.get("INKRESET_ONEFILE") == "1"

datas, binaries, hidden = [], [], []
for pkg in ("customtkinter", "pysnmp", "pyasn1", "epson_usb"):
    try:
        d, b, h = collect_all(pkg)
        datas += d; binaries += b; hidden += h
    except Exception:
        pass
hidden += ["win32print", "epson_escp2.epson_encode", "epson_print_conf", "epson_usb_bridge", "find_printers",
           "pysnmp_sync_adapter", "pyprintlpr", "epson_escp2", "usb", "yaml"]

a = Analysis(
    ["main.py"],
    pathex=[".", "vendor"],
    binaries=binaries,
    datas=datas + [("vendor/LICENSE-EUPL-1.2.txt", "."), ("assets/icon.ico", "assets")],
    hiddenimports=hidden,
    excludes=["black", "matplotlib", "numpy"],
)
pyz = PYZ(a.pure)
common = dict(name="InkReset", icon="assets/icon.ico", version="installer/version_info.txt",
              console=False, upx=False)   # console=False: bez czarnego okna konsoli

if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], **common)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **common)
    coll = COLLECT(exe, a.binaries, a.datas, name="InkReset", upx=False)

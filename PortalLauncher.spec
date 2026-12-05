# -*- mode: python ; coding: utf-8 -*-
import sys

# Build with:  .venv/Scripts/pyinstaller PortalLauncher.spec --noconfirm
# Produces dist/PortalLauncher/PortalLauncher.exe (one-folder build, which is
# the reliable mode for QtWebEngine apps).

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=['PySide6.QtSvg'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['tkinter'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='PortalLauncher',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon='assets/app-icon.ico' if sys.platform.startswith('win') else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='PortalLauncher',
)

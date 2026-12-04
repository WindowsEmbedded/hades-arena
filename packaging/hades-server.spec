# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec: bundles the authoritative game server (HTTP + WebSocket)
# together with the web client assets into a single executable.
from pathlib import Path

ROOT = Path(SPECPATH).parent

a = Analysis(
    [str(ROOT / "server" / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "server-config.json"), "."),
        (str(ROOT / "index.html"), "."),
        (str(ROOT / "manifest.webmanifest"), "."),
        (str(ROOT / "out"), "out"),
        (str(ROOT / "img"), "img"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="hades-arena-server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

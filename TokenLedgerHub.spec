# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Token Ledger Hub (onedir + QtWebEngine, no console)."""

from pathlib import Path

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "index.html"), "."),
    (str(ROOT / "styles.css"), "."),
    (str(ROOT / "app.js"), "."),
    (str(ROOT / "README.md"), "."),
    (str(ROOT / "assets" / "token-ledger.ico"), "assets"),
    (str(ROOT / "assets" / "icon-256.png"), "assets"),
    (str(ROOT / "parsers" / "antigravity.py"), "parsers"),
    (str(ROOT / "parsers" / "codex.py"), "parsers"),
    (str(ROOT / "parsers" / "claude.py"), "parsers"),
]

hiddenimports = [
    "server",
    "argparse",
    "datetime",
    "http.server",
    "importlib.util",
    "json",
    "queue",
    "re",
    "signal",
    "threading",
    "time",
    "urllib.parse",
]

excludes = [
    "tkinter",
    "PIL",
    "unittest",
    "pydoc",
    "test",
    "numpy",
    "matplotlib",
    "scipy",
    "pandas",
]

a = Analysis(
    [str(ROOT / "desktop_app.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TokenLedgerHub",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "token-ledger.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TokenLedgerHub",
)

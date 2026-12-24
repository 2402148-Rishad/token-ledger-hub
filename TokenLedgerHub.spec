# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Token Ledger Hub (onedir + QtWebEngine, no console, pruned)."""

from pathlib import Path
import pefile

ROOT = Path(SPECPATH)

datas = [
    (str(ROOT / "index.html"), "."),
    (str(ROOT / "styles.css"), "."),
    (str(ROOT / "app.js"), "."),
    (str(ROOT / "assets" / "token-ledger.ico"), "assets"),
    (str(ROOT / "parsers" / "antigravity.py"), "parsers"),
    (str(ROOT / "parsers" / "codex.py"), "parsers"),
    (str(ROOT / "parsers" / "claude.py"), "parsers"),
]

# Dynamic imports used exclusively by parsers/*.py loaded via importlib.util.
hiddenimports = [
    "datetime",
    "re",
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


def _norm(dest: str) -> str:
    return dest.replace("\\", "/").lower()


def _is_dropped_qt_asset(dest: str) -> bool:
    n = _norm(dest)
    if n.startswith("pyside6/resources/") and ".debug." in n:
        return True
    if n.startswith("pyside6/qml/") or n.startswith("pyside6/plugins/qmltooling/"):
        return True
    return False


def _prune_qt_bundle(analysis) -> None:
    dropped_bytes = 0
    dropped_datas = 0
    kept_datas = []
    for entry in analysis.datas:
        dest, src = entry[0], entry[1]
        if _is_dropped_qt_asset(dest):
            dropped_datas += 1
            try:
                dropped_bytes += Path(src).stat().st_size
            except OSError:
                pass
        else:
            kept_datas.append(entry)
    analysis.datas = kept_datas

    pre_bins = [e for e in analysis.binaries if not _is_dropped_qt_asset(e[0])]
    dropped_bins = len(analysis.binaries) - len(pre_bins)
    for e in analysis.binaries:
        if _is_dropped_qt_asset(e[0]):
            try:
                dropped_bytes += Path(e[1]).stat().st_size
            except OSError:
                pass

    # Build PE import + delay-import closure from the Qt modules desktop_app.py actually uses.
    by_name = {}
    for entry in pre_bins:
        src_p = Path(entry[1])
        if src_p.suffix.lower() in (".dll", ".pyd", ".exe"):
            by_name.setdefault(src_p.name.lower(), src_p)

    seed_names = {
        "qtcore.pyd", "qtgui.pyd", "qtwidgets.pyd", "qtnetwork.pyd",
        "qtwebenginecore.pyd", "qtwebenginewidgets.pyd", "qtwebengineprocess.exe",
        "qt6webenginecore.dll", "qt6webenginewidgets.dll", "qt6widgets.dll",
        "qt6gui.dll", "qt6core.dll", "qt6network.dll",
    }
    keep_plugin_dirs = (
        "pyside6/plugins/platforms/",
        "pyside6/plugins/styles/",
        "pyside6/plugins/imageformats/",
        "pyside6/plugins/iconengines/",
        "pyside6/plugins/tls/",
        "pyside6/plugins/platforminputcontexts/",
        "pyside6/plugins/generic/",
        "pyside6/plugins/networkinformation/",
    )
    queue = []
    for entry in pre_bins:
        n = _norm(entry[0])
        src_p = Path(entry[1])
        if src_p.name.lower() in seed_names or n.startswith(keep_plugin_dirs):
            queue.append(src_p)

    reached = set()
    while queue:
        cur = queue.pop(0)
        key = cur.name.lower()
        if key in reached:
            continue
        reached.add(key)
        try:
            pe = pefile.PE(str(cur), fast_load=True)
            pe.parse_data_directories(
                directories=[
                    pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                    pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
                ]
            )
            for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
                for imp in getattr(pe, attr, None) or []:
                    dep = imp.dll.decode("utf-8", "ignore").lower()
                    if dep in by_name and dep not in reached:
                        queue.append(by_name[dep])
            pe.close()
        except Exception:
            pass

    # Keep opengl32sw.dll explicitly as Qt's dynamic software OpenGL fallback.
    reached.add("opengl32sw.dll")

    kept_bins = []
    pruned_dlls = 0
    for entry in pre_bins:
        n = _norm(entry[0])
        is_top_pyside_dll = (
            n.startswith("pyside6/")
            and "/" not in n[len("pyside6/"):]
            and n.endswith(".dll")
        )
        if is_top_pyside_dll and Path(entry[1]).name.lower() not in reached:
            pruned_dlls += 1
            try:
                dropped_bytes += Path(entry[1]).stat().st_size
            except OSError:
                pass
        else:
            kept_bins.append(entry)
    analysis.binaries = kept_bins

    print(
        f"[spec prune] dropped {dropped_datas} datas, {dropped_bins} qml/debug binaries, "
        f"{pruned_dlls} unreached PySide6 DLLs ({dropped_bytes / 1048576:.2f} MB)"
    )


_prune_qt_bundle(a)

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

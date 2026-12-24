#!/usr/bin/env python3
"""Native Windows desktop wrapper for Token Ledger Hub (PySide6 + QtWebEngine + Tray)."""

from __future__ import annotations

import ctypes
from http.server import ThreadingHTTPServer
import logging
import os
from pathlib import Path
import sys
import threading
import winreg

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest,
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineSettings,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMenu, QSystemTrayIcon

APP_NAME = "Token Ledger Hub"
APP_ID = "Local.TokenLedgerHub.DesktopApp"
INSTANCE_NAME = "TokenLedgerHub_SingleInstance_v1"
RUN_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_REG_NAME = "TokenLedgerHub"

IS_FROZEN = bool(getattr(sys, "frozen", False))
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
APP_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "TokenLedgerHub"
PROFILE_DIR = DATA_DIR / "profile"
LOG_FILE = DATA_DIR / "app.log"
ICON_PATH = RESOURCE_DIR / "assets" / "token-ledger.ico"

if not IS_FROZEN and str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))
import server as hub_server  # noqa: E402

LOADING_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<style>
  html, body {
    margin: 0; height: 100%; background: #f3f1ec; color: #151614;
    font-family: Georgia, "Times New Roman", serif;
    display: grid; place-items: center;
  }
  .box {
    border: 2px solid #151614; background: #fcfbf9; padding: 36px 48px;
    text-align: center; min-width: 300px;
  }
  .bars { display: flex; flex-direction: column; gap: 6px; width: 42px; margin: 0 auto 18px; }
  .bars span { display: block; height: 6px; }
  .b1 { background: #c93b1a; width: 42px; }
  .b2 { background: #1b4d8f; width: 32px; }
  .b3 { background: #1d5f6a; width: 37px; }
  h1 { margin: 0 0 8px; font-size: 24px; font-weight: 600; letter-spacing: -0.02em; }
  p { margin: 0; font-family: ui-monospace, Consolas, monospace; font-size: 12px; color: #5c5e58; }
</style>
</head>
<body>
  <div class="box">
    <div class="bars"><span class="b1"></span><span class="b2"></span><span class="b3"></span></div>
    <h1>Token Ledger Hub</h1>
    <p>Indexing Antigravity, Codex &amp; Claude Code logs…</p>
  </div>
</body>
</html>"""


def configure_logging() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    # Guard pythonw.exe where stdout/stderr may be None.
    logging.basicConfig(
        filename=str(LOG_FILE),
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def set_windows_app_id() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        except Exception:
            pass


def _startup_command() -> str:
    if IS_FROZEN:
        return f'"{sys.executable}" --minimized'
    pythonw = Path(sys.executable)
    if pythonw.name.lower() == "python.exe":
        cand = pythonw.with_name("pythonw.exe")
        if cand.is_file():
            pythonw = cand
    return f'"{pythonw}" "{APP_DIR / "desktop_app.py"}" --minimized'


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, RUN_REG_NAME)
            return bool(val)
    except OSError:
        return False


def set_autostart_enabled(enabled: bool) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, RUN_REG_NAME, 0, winreg.REG_SZ, _startup_command())
            else:
                try:
                    winreg.DeleteValue(key, RUN_REG_NAME)
                except FileNotFoundError:
                    pass
    except OSError as exc:
        logging.warning("Failed to update autostart registry: %s", exc)


class AppPage(QWebEnginePage):
    """Keep local hub URLs inside the app window and route external links to the default browser."""

    def __init__(self, profile: QWebEngineProfile, parent: QObject | None = None) -> None:
        super().__init__(profile, parent)
        self._local_origin = ""

    def set_local_origin(self, origin: str) -> None:
        self._local_origin = origin

    def acceptNavigationRequest(self, url: QUrl, nav_type: QWebEnginePage.NavigationType, is_main_frame: bool) -> bool:
        scheme = url.scheme().lower()
        if scheme in ("data", "about"):
            return True
        if scheme in ("http", "https"):
            if url.host() in ("127.0.0.1", "localhost"):
                return True
            QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, nav_type, is_main_frame)


class ServerBridge(QObject):
    ready = Signal(int, int, int, int)  # port, ag_calls, cx_calls, cl_calls
    failed = Signal(str)


class TokenLedgerWindow(QMainWindow):
    def __init__(self, start_minimized: bool = False, initial_view: str | None = None) -> None:
        super().__init__()
        self._start_minimized = start_minimized
        self._initial_view = initial_view
        self._quitting = False
        self._shown_tray_tip = False
        self._server: ThreadingHTTPServer | None = None
        self._hub = None
        self._port: int | None = None

        self.setWindowTitle(APP_NAME)
        if ICON_PATH.is_file():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(1380, 900)
        self.setMinimumSize(520, 480)

        self._settings = QSettings("TokenLedgerHub", "DesktopApp")
        geom = self._settings.value("geometry")
        if geom is not None:
            self.restoreGeometry(geom)

        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        self._profile = QWebEngineProfile("TokenLedgerHub", self)
        self._profile.setPersistentStoragePath(str(PROFILE_DIR / "storage"))
        self._profile.setCachePath(str(PROFILE_DIR / "cache"))
        self._profile.downloadRequested.connect(self._handle_download)

        self._page = AppPage(self._profile, self)
        self._page.setBackgroundColor(QColor("#f3f1ec"))

        self._view = QWebEngineView(self)
        self._view.setPage(self._page)
        ws = self._view.settings()
        ws.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
        ws.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanAccessClipboard, True)
        ws.setAttribute(QWebEngineSettings.WebAttribute.ScrollAnimatorEnabled, True)
        self._view.setHtml(LOADING_HTML, QUrl("about:blank"))
        self.setCentralWidget(self._view)

        self._setup_tray()

        self._bridge = ServerBridge()
        self._bridge.ready.connect(self._on_server_ready)
        self._bridge.failed.connect(self._on_server_failed)
        threading.Thread(target=self._boot_server, name="hub-bootstrap", daemon=True).start()

        self._tooltip_timer = QTimer(self)
        self._tooltip_timer.setInterval(15000)
        self._tooltip_timer.timeout.connect(self._refresh_tray_tooltip)
        self._tooltip_timer.start()

    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray = None
            return
        icon = QIcon(str(ICON_PATH)) if ICON_PATH.is_file() else self.windowIcon()
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip(f"{APP_NAME} — Loading…")

        menu = QMenu()
        act_open = QAction("Open Token Ledger Hub", menu)
        act_open.triggered.connect(self.bring_to_front)
        menu.addAction(act_open)
        menu.addSeparator()

        for label, view_key in [
            ("Combined view", "all"),
            ("Antigravity", "antigravity"),
            ("Codex", "codex"),
            ("Claude Code", "claude"),
        ]:
            act = QAction(label, menu)
            act.triggered.connect(lambda _checked=False, vk=view_key: self.open_view(vk))
            menu.addAction(act)

        menu.addSeparator()
        act_reload = QAction("Reload", menu)
        act_reload.triggered.connect(lambda: self._view.reload())
        menu.addAction(act_reload)

        self._act_autostart = QAction("Launch at Windows startup", menu)
        self._act_autostart.setCheckable(True)
        self._act_autostart.setChecked(is_autostart_enabled())
        self._act_autostart.toggled.connect(self._toggle_autostart)
        menu.addAction(self._act_autostart)

        menu.addSeparator()
        act_quit = QAction("Quit", menu)
        act_quit.triggered.connect(self.quit_app)
        menu.addAction(act_quit)

        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible() and not self.isMinimized() and self.isActiveWindow():
                self.hide()
            else:
                self.bring_to_front()

    def _toggle_autostart(self, checked: bool) -> None:
        set_autostart_enabled(checked)
        self._act_autostart.setChecked(is_autostart_enabled())

    def _handle_download(self, req: QWebEngineDownloadRequest) -> None:
        suggested = req.downloadFileName() or "token-ledger-export"
        dest, _ = QFileDialog.getSaveFileName(self, "Save Export", str(Path.home() / "Downloads" / suggested))
        if not dest:
            req.cancel()
            return
        dest_path = Path(dest)
        req.setDownloadDirectory(str(dest_path.parent))
        req.setDownloadFileName(dest_path.name)
        req.accept()

    def _boot_server(self) -> None:
        try:
            home = Path.home()
            hub = hub_server.UnifiedHub(
                brain_dir=(home / ".gemini" / "antigravity" / "brain").resolve(),
                codex_dir=(home / ".codex").resolve(),
                claude_dir=(home / ".claude").resolve(),
            )
            counts = hub.initial_scan()
            hub.start_watchers()

            handler = hub_server.make_handler(hub)
            # Prefer 8770, fall back cleanly to an ephemeral free port if busy.
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", 8770), handler)
            except OSError:
                srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            srv.daemon_threads = True

            self._hub = hub
            self._server = srv
            self._port = int(srv.server_address[1])
            threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.5}, name="hub-http", daemon=True).start()
            logging.info("Embedded server started on 127.0.0.1:%d (%s)", self._port, counts)
            self._bridge.ready.emit(
                self._port,
                counts.get("antigravity", 0),
                counts.get("codex", 0),
                counts.get("claude", 0),
            )
        except Exception as exc:
            logging.exception("Failed to start embedded hub server")
            self._bridge.failed.emit(str(exc))

    def _on_server_ready(self, port: int, ag: int, cx: int, cl: int) -> None:
        url = f"http://127.0.0.1:{port}/"
        if self._initial_view in ("antigravity", "codex", "claude"):
            url += f"?view={self._initial_view}"
        self._page.set_local_origin(f"http://127.0.0.1:{port}")
        self._view.load(QUrl(url))
        if self._tray:
            self._tray.setToolTip(f"{APP_NAME} — {ag + cx + cl:,} calls (AG {ag:,}, CX {cx:,}, CL {cl:,})")

    def _on_server_failed(self, msg: str) -> None:
        safe = msg.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        self._view.setHtml(
            f"<html><body style='font-family:monospace;padding:32px;background:#f3f1ec;color:#151614'>"
            f"<h2>Could not start Token Ledger Hub</h2><p>{safe}</p></body></html>"
        )

    def _refresh_tray_tooltip(self) -> None:
        if not self._tray or not self._hub:
            return
        try:
            snap = self._hub.snapshot()
            s = snap.get("sources", {})
            ag = s.get("antigravity", {}).get("calls", 0)
            cx = s.get("codex", {}).get("calls", 0)
            cl = s.get("claude", {}).get("calls", 0)
            self._tray.setToolTip(f"{APP_NAME} — {ag + cx + cl:,} calls (AG {ag:,}, CX {cx:,}, CL {cl:,})")
        except Exception:
            pass

    def open_view(self, view_key: str) -> None:
        self.bring_to_front()
        if view_key in ("all", "antigravity", "codex", "claude"):
            self._page.runJavaScript(
                f"document.querySelector('[data-view-btn=\"{view_key}\"]')?.click();"
            )

    def bring_to_front(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:
        self._settings.setValue("geometry", self.saveGeometry())
        if not self._quitting and self._tray and self._tray.isVisible():
            event.ignore()
            self.hide()
            if not self._shown_tray_tip:
                self._shown_tray_tip = True
                self._tray.showMessage(
                    APP_NAME,
                    "Still tracking live in the system tray. Right-click the tray icon and choose Quit to exit.",
                    QSystemTrayIcon.MessageIcon.Information,
                    3000,
                )
            return
        self._shutdown()
        super().closeEvent(event)

    def _shutdown(self) -> None:
        if self._hub:
            self._hub.stop()
        if self._server:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None

    def quit_app(self) -> None:
        self._quitting = True
        if self._tray:
            self._tray.hide()
        self.close()
        QApplication.quit()


def notify_existing_instance(message: str) -> bool:
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_NAME)
    if sock.waitForConnected(250):
        sock.write(message.encode("utf-8"))
        sock.flush()
        sock.waitForBytesWritten(250)
        sock.disconnectFromServer()
        return True
    return False


def main() -> int:
    configure_logging()
    set_windows_app_id()

    args = sys.argv[1:]
    start_minimized = "--minimized" in args
    view_arg = None
    for a in args:
        if a.startswith("--view="):
            view_arg = a.split("=", 1)[1].strip().lower()

    cmd = f"VIEW:{view_arg}" if view_arg in ("all", "antigravity", "codex", "claude") else "SHOW"
    if notify_existing_instance(cmd):
        return 0

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)
    if ICON_PATH.is_file():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    ipc = QLocalServer()
    QLocalServer.removeServer(INSTANCE_NAME)
    ipc.listen(INSTANCE_NAME)

    win = TokenLedgerWindow(start_minimized=start_minimized, initial_view=view_arg)

    def _handle_ipc() -> None:
        conn = ipc.nextPendingConnection()
        if not conn:
            return
        conn.waitForReadyRead(200)
        msg = bytes(conn.readAll()).decode("utf-8", errors="ignore").strip()
        conn.disconnectFromServer()
        if msg.startswith("VIEW:"):
            win.open_view(msg.split(":", 1)[1])
        else:
            win.bring_to_front()

    ipc.newConnection.connect(_handle_ipc)

    if not start_minimized:
        win.show()

    exit_code = app.exec()
    ipc.close()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

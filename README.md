# Token Ledger Hub

A native Windows desktop app tracking **exact** token usage and API equivalent spend across **Antigravity**, **ChatGPT Codex**, and **Claude Code** — zero tokens consumed, zero external browser tabs required.

## Download & Install (Windows, No Python Needed)
Grab **`TokenLedgerHub-Setup-1.0.0.exe`** from the [latest GitHub Release](https://github.com/2402148-Rishad/token-ledger-hub/releases/latest):
- Installs per-user (no admin required) to `%LOCALAPPDATA%\Programs\Token Ledger Hub\`.
- Bundles Python, PySide6, QtWebEngine, all 3 provider parsers, icons, and web assets.
- Automatically reads **your PC's own** logs (`~/.gemini/antigravity/brain`, `~/.codex`, `~/.claude`). Missing folders are skipped cleanly with `0` calls.
- **Note:** Because the installer is unsigned, Windows SmartScreen may show *"Windows protected your PC"* — click **More info → Run anyway**.
- Uninstalls cleanly via Windows **Settings → Apps → Installed apps** or the Start Menu shortcut (also clears any startup registry entry).

Build the standalone `.exe` and installer from source anytime:
```powershell
pip install PySide6 pyinstaller
python -m PyInstaller --noconfirm --clean TokenLedgerHub.spec
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer.iss
```

## Installed Desktop App (From Source)
Run `install.bat` (uses your local Python 3 + PySide6):
- **Desktop & Start Menu shortcuts** (`Token Ledger Hub`) with custom multi-size icon.
- **Windows Settings → Apps → Installed apps** entry (`uninstall.bat` removes it cleanly).
- **Single-instance window** (launching again brings the open window to front).
- **System tray icon** with live call counts, quick view switching (`Combined`, `Antigravity`, `Codex`, `Claude Code`), **Launch at Windows startup** toggle, and **Quit**.
- **Closing the window (`X`)** minimizes to the tray so live tracking keeps running; right-click the tray icon and choose **Quit** to exit completely.
- **Embedded local server:** starts automatically inside the app on `127.0.0.1:8770` (or an ephemeral free port if busy) and stops cleanly on **Quit**.
- **Native Save dialogs** for CSV and JSON exports; custom rates and budget persist in `%LOCALAPPDATA%\TokenLedgerHub\profile\`.

## Features
- **4 themed editions in one window (`1`–`4`):** **Combined**, **Antigravity**, **Codex** (5h/weekly quota bars + `272k+` cliff), and **Claude Code** (4-band `1h`/`5m` cache writes, thinking tokens, `cost-state` lines).
- **Global filters:** Search (`/`), date range (`All`, `30d`, `7d`, `24h`, `1h`), model filter, session filter, click-to-filter from any row or receipt slip, and **Reset** (`R`).
- **Sorting everywhere:** Clickable headers across **Sessions**, **Models**, and **Daily**; quick Sort dropdown; and **Live Receipt Tape** sorted by **Newest**, **Priciest**, or **Largest**.
- **Multi-window seismograph:** **`60m` / `24h` / `30d`** and **`Tokens` / `Cost (USD)`** with hover tooltips.
- **Analytics tabs:** **Sessions**, **Models**, **Daily**, **Highlights** (records + provider comparison), and editable **Rate card** + optional monthly budget bar.
- **Exports (`Export` menu):** CSV (`E`), JSON summary, and Markdown report.

## Optional Web-Only Mode
Double-click `run.bat` (or `python server.py`) to run strictly as a local HTTP server at `http://127.0.0.1:8770/`.

Self-contained — all three provider parsers (`antigravity.py`, `codex.py`, `claude.py`) live inside `parsers/`.

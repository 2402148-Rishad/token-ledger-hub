$ErrorActionPreference = "SilentlyContinue"

$installDir = Join-Path $env:LOCALAPPDATA "Programs\TokenLedgerHub"
$desktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Token Ledger Hub.lnk"
$startMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) "Token Ledger Hub"
$regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\TokenLedgerHub"
$runReg = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run"

# Stop running desktop_app.py instance if present
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*TokenLedgerHub*desktop_app.py*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep -Milliseconds 400

Remove-Item -LiteralPath $desktopLnk -Force
Remove-Item -LiteralPath $startMenuDir -Recurse -Force
Remove-Item -LiteralPath $regPath -Recurse -Force
Remove-ItemProperty -Path $runReg -Name "TokenLedgerHub" -ErrorAction SilentlyContinue
if (Test-Path $installDir) {
  Remove-Item -LiteralPath $installDir -Recurse -Force
}

Write-Host "Token Ledger Hub uninstalled. Local browser preferences in $env:LOCALAPPDATA\TokenLedgerHub were kept (delete manually if desired)."

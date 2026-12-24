$ErrorActionPreference = "Stop"

$srcDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$installDir = Join-Path $env:LOCALAPPDATA "Programs\TokenLedgerHub"
$desktopLnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "Token Ledger Hub.lnk"
$startMenuDir = Join-Path ([Environment]::GetFolderPath("Programs")) "Token Ledger Hub"
$startMenuLnk = Join-Path $startMenuDir "Token Ledger Hub.lnk"
$uninstallLnk = Join-Path $startMenuDir "Uninstall Token Ledger Hub.lnk"
$iconPath = Join-Path $installDir "assets\token-ledger.ico"

$pythonw = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $pythonw) {
  $py = (Get-Command python.exe).Source
  $pythonw = Join-Path (Split-Path $py -Parent) "pythonw.exe"
}
if (-not (Test-Path $pythonw)) {
  throw "Could not locate pythonw.exe on PATH."
}

Write-Host "Installing Token Ledger Hub to $installDir ..."
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
New-Item -ItemType Directory -Force -Path $startMenuDir | Out-Null

# Copy application files (clean, excluding __pycache__)
$items = @("desktop_app.py", "server.py", "index.html", "styles.css", "app.js", "README.md", "run.bat", "install.bat", "install.ps1", "uninstall.bat", "uninstall.ps1")
foreach ($item in $items) {
  $s = Join-Path $srcDir $item
  if (Test-Path $s) { Copy-Item $s (Join-Path $installDir $item) -Force }
}
Copy-Item (Join-Path $srcDir "parsers") (Join-Path $installDir "parsers") -Recurse -Force
Copy-Item (Join-Path $srcDir "assets") (Join-Path $installDir "assets") -Recurse -Force
Get-ChildItem $installDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

# Create Desktop & Start Menu shortcuts
$shell = New-Object -ComObject WScript.Shell
foreach ($targetLnk in @($desktopLnk, $startMenuLnk)) {
  $sc = $shell.CreateShortcut($targetLnk)
  $sc.TargetPath = $pythonw
  $sc.Arguments = "`"$installDir\desktop_app.py`""
  $sc.WorkingDirectory = $installDir
  $sc.IconLocation = "$iconPath,0"
  $sc.Description = "Live exact token and API cost ledger for Antigravity, Codex, and Claude Code"
  $sc.Save()
}

$unsc = $shell.CreateShortcut($uninstallLnk)
$unsc.TargetPath = "$installDir\uninstall.bat"
$unsc.WorkingDirectory = $installDir
$unsc.IconLocation = "$iconPath,0"
$unsc.Description = "Uninstall Token Ledger Hub"
$unsc.Save()

# Register in Windows Settings > Apps > Installed apps (current user, no admin required)
$regPath = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\TokenLedgerHub"
New-Item -Path $regPath -Force | Out-Null
$sizeKB = [int](((Get-ChildItem $installDir -Recurse -File | Measure-Object Length -Sum).Sum) / 1KB)
New-ItemProperty -Path $regPath -Name "DisplayName" -Value "Token Ledger Hub" -PropertyType String -Force | Out-Null
New-ItemProperty -Path $regPath -Name "DisplayVersion" -Value "1.0.0" -PropertyType String -Force | Out-Null
New-ItemProperty -Path $regPath -Name "Publisher" -Value "Local" -PropertyType String -Force | Out-Null
New-ItemProperty -Path $regPath -Name "DisplayIcon" -Value "$iconPath,0" -PropertyType String -Force | Out-Null
New-ItemProperty -Path $regPath -Name "InstallLocation" -Value $installDir -PropertyType String -Force | Out-Null
New-ItemProperty -Path $regPath -Name "UninstallString" -Value "`"$installDir\uninstall.bat`"" -PropertyType String -Force | Out-Null
New-ItemProperty -Path $regPath -Name "EstimatedSize" -Value $sizeKB -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $regPath -Name "NoModify" -Value 1 -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $regPath -Name "NoRepair" -Value 1 -PropertyType DWord -Force | Out-Null

Write-Host "Installed successfully!"
Write-Host "  App:        $installDir"
Write-Host "  Desktop:    $desktopLnk"
Write-Host "  Start Menu: $startMenuLnk"
Write-Host "  Apps entry: HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\TokenLedgerHub"

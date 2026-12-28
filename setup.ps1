# ARIS setup: installs what ARIS needs, adds Desktop and Start menu icons, then opens ARIS.
$ErrorActionPreference = "Continue"
$Aris = $PSScriptRoot
Write-Host "`nSetting up ARIS in $Aris`n" -ForegroundColor Yellow

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User")
}

function Find-Python {
  foreach ($c in @("py", "python")) {
    $cmd = Get-Command $c -ErrorAction SilentlyContinue
    if ($cmd -and $cmd.Source -notlike "*WindowsApps*") {
      $exe = & $cmd.Source -c "import sys; print(sys.executable)" 2>$null
      if ($LASTEXITCODE -eq 0 -and $exe) { return $exe.Trim() }
    }
  }
  return $null
}

[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = "SilentlyContinue"   # makes downloads much faster in Windows PowerShell
$hasWinget = [bool](Get-Command winget -ErrorAction SilentlyContinue)

# 1. Python (the Microsoft Store "python" shortcut doesn't count)
$python = Find-Python
if (-not $python) {
  Write-Host "Installing Python 3.12 (about 25 MB)..." -ForegroundColor Cyan
  if ($hasWinget) {
    winget install -e --id Python.Python.3.12 --scope user --accept-source-agreements --accept-package-agreements
  } else {
    $inst = "$env:TEMP\python-3.12-installer.exe"
    Invoke-WebRequest "https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe" -OutFile $inst
    Start-Process $inst -ArgumentList "/quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1" -Wait
    Remove-Item $inst -ErrorAction SilentlyContinue
  }
  Refresh-Path
  $python = Find-Python
  if (-not $python) {
    $guess = Get-ChildItem "$env:LOCALAPPDATA\Programs\Python" -Recurse -Filter python.exe -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($guess) { $python = $guess.FullName }
  }
}
if (-not $python) {
  Write-Host "Python could not be installed. Get it from python.org (tick 'Add python.exe to PATH'), then run setup again." -ForegroundColor Red
  exit 1
}
Write-Host "Python:       $python" -ForegroundColor Green

# 2. llama.cpp: downloaded straight from GitHub into tools\llama (no winget needed)
function Find-Llama {
  $local = Get-ChildItem "$Aris\tools\llama" -Recurse -Filter llama-server.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($local) { return $local.FullName }
  $cmd = Get-Command llama-server -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}
$llama = Find-Llama
if (-not $llama) {
  Write-Host "Downloading llama.cpp (about 30 MB)..." -ForegroundColor Cyan
  try {
    $rel = Invoke-RestMethod "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest" -Headers @{ "User-Agent" = "ARIS-setup" }
    $asset = $rel.assets | Where-Object { $_.name -match "bin-win-(cpu|avx2)-x64\.zip$" } | Select-Object -First 1
    if (-not $asset) { $asset = $rel.assets | Where-Object { $_.name -match "bin-win-vulkan-x64\.zip$" } | Select-Object -First 1 }
    $zip = "$env:TEMP\llama.zip"
    Invoke-WebRequest $asset.browser_download_url -OutFile $zip
    if (Test-Path "$Aris\tools\llama") { Remove-Item "$Aris\tools\llama" -Recurse -Force }
    New-Item -ItemType Directory -Force "$Aris\tools\llama" | Out-Null
    Expand-Archive $zip "$Aris\tools\llama" -Force
    Remove-Item $zip -ErrorAction SilentlyContinue
    Write-Host "Got $($asset.name)" -ForegroundColor Green
  } catch {
    Write-Host "Download failed: $($_.Exception.Message)" -ForegroundColor Red
  }
  $llama = Find-Llama
}
if ($llama) { Write-Host "llama-server: $llama" -ForegroundColor Green }
else { Write-Host "llama.cpp isn't installed yet. ARIS will still open; run setup again when your connection is better." -ForegroundColor Red }

# 2b. pypdf: lets ARIS read PDFs in your Drive folder. Goes into tools\pylib, not into Python itself
if (-not (Test-Path "$Aris\tools\pylib\pypdf")) {
  Write-Host "Adding the PDF reader (under 1 MB)..." -ForegroundColor Cyan
  & $python -m pip install --quiet --disable-pip-version-check --no-deps --only-binary :all: --target "$Aris\tools\pylib" "pypdf==7.4.2"
}

# 3. Shortcuts
$pythonw = Join-Path (Split-Path $python) "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $python }
$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
  $lnk = $shell.CreateShortcut((Join-Path $dir "ARIS.lnk"))
  $lnk.TargetPath = $pythonw
  $lnk.Arguments = "`"$Aris\hive.py`""
  $lnk.WorkingDirectory = $Aris
  $lnk.IconLocation = "$Aris\aris.ico"
  $lnk.Description = "ARIS - local AI hive"
  $lnk.Save()
}
Write-Host "Shortcuts:    Desktop and Start menu" -ForegroundColor Green

# 4. Launch
Write-Host "`nOpening ARIS..." -ForegroundColor Yellow
Start-Process -FilePath $pythonw -ArgumentList "`"$Aris\hive.py`"" -WorkingDirectory $Aris

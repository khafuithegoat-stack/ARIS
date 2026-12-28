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
      $exe = & $cmd.Source -c "import sys; print(sys.executable if sys.version_info >= (3, 11) else str())" 2>$null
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
    $sig = Get-AuthenticodeSignature $inst
    if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Python Software Foundation") {
      Remove-Item $inst -Force -ErrorAction SilentlyContinue
      throw "Python installer signature is invalid or is not from the Python Software Foundation."
    }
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

# 2. llama.cpp: pinned build and SHA-256 verified before safe extraction
function Find-Llama {
  $local = Get-ChildItem "$Aris\tools\llama" -Recurse -Filter llama-server.exe -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($local) { return $local.FullName }
  $cmd = Get-Command llama-server -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}
$llama = Find-Llama
if (-not $llama) {
  $tag = "b13759"
  $assetName = "llama-b13759-bin-win-cpu-x64.zip"
  $digest = "d19bc55b02fa0d1ed29f3b7b5330b3b710a50a1c8bc63321d8b9d47fa9530027"
  # A real graphics card gets the Vulkan build. The CUDA build needs a second, much bigger download to start at all.
  $gpu = Get-CimInstance Win32_VideoController -ErrorAction SilentlyContinue | Where-Object { $_.Name -match "NVIDIA|Radeon RX|Intel.*Arc.*[AB]\d{3}" } | Select-Object -First 1
  if ($gpu) {
    $assetName = "llama-b13759-bin-win-vulkan-x64.zip"
    $digest = "fd87831806e9cfb0287c46d0d923fd31fc040abbc57b0e3c72177a800963d8b8"
  }
  Write-Host "Downloading pinned llama.cpp $tag (about 30 MB)..." -ForegroundColor Cyan
  try {
    $zip = "$env:TEMP\llama.zip"
    $url = "https://github.com/ggml-org/llama.cpp/releases/download/$tag/$assetName"
    Invoke-WebRequest $url -OutFile $zip
    $actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $digest) { throw "llama.cpp SHA-256 mismatch; refusing to extract the downloaded file." }
    $stage = "$env:TEMP\aris-llama-$tag"
    Remove-Item $stage -Recurse -Force -ErrorAction SilentlyContinue
    & $python "$Aris\artifact.py" extract $zip $stage $digest
    if ($LASTEXITCODE -ne 0) { throw "Verified archive extraction failed." }
    $install = "$Aris\tools\llama"
    $previous = "$Aris\tools\llama.previous"
    New-Item -ItemType Directory -Force "$Aris\tools" | Out-Null   # a fresh PC has no tools folder yet
    if (Test-Path $previous) { Remove-Item $previous -Recurse -Force }
    if (Test-Path $install) { Move-Item $install $previous }
    Move-Item $stage $install
    Remove-Item $previous -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $zip -ErrorAction SilentlyContinue
    Write-Host "Got $assetName ($tag), digest verified" -ForegroundColor Green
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

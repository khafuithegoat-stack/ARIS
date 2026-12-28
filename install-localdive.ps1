# Installs localdive (free, open-source Skydive alternative) and connects it to ARIS.
# Everything installs for this Windows user only. No admin rights needed. Safe to run again.
$ErrorActionPreference = "Continue"  # tools like Scoop print harmless warnings; each step checks its own result
$ProgressPreference = "SilentlyContinue"
$aris = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $aris "localdive-install.log"
Start-Transcript -Path $log -Force | Out-Null
function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Have($c) { [bool](Get-Command $c -ErrorAction SilentlyContinue) }
function Need($what) { if (-not $?) { throw "$what failed" } }
function Fresh-Path { $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine") }
try {
    Step "1/6 Scoop (installs apps for your user only)"
    if (-not (Have scoop)) {
        try { Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser -Force -ErrorAction Stop } catch {}  # an override warning here is harmless
        Invoke-RestMethod -Uri https://get.scoop.sh | Invoke-Expression
        Fresh-Path
        if (-not (Have scoop)) { throw "Scoop did not install" }
    } else { Write-Host "already installed" }
    if (-not (Have git)) { scoop install git; if (-not $?) { throw "Installing git failed" } }

    Step "2/6 Ollama (runs localdive's small models)"
    if (-not (Have ollama)) { scoop install ollama; if (-not $?) { throw "Installing Ollama failed" }; Fresh-Path } else { Write-Host "already installed" }
    $up = $false
    try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 3 | Out-Null; $up = $true } catch {}
    if (-not $up) {
        Start-Process -FilePath (Get-Command ollama).Source -ArgumentList "serve" -WindowStyle Hidden
        for ($i = 0; $i -lt 30 -and -not $up; $i++) { Start-Sleep 1; try { Invoke-RestMethod http://127.0.0.1:11434/api/version -TimeoutSec 2 | Out-Null; $up = $true } catch {} }
    }
    if (-not $up) { throw "Ollama did not start." }

    Step "3/6 localdive"
    if (-not ((scoop bucket list) -match "eschatialabs")) { scoop bucket add eschatialabs https://github.com/EschatiaLabs/scoop-bucket; if (-not $?) { throw "Adding the localdive source failed" } }
    if (Have localdive) { scoop update localdive } else { scoop install localdive; if (-not $?) { throw "Installing localdive failed" } }
    Fresh-Path
    if (-not (Have localdive)) { throw "localdive did not install" }

    Step "4/6 Choosing models for this PC"
    $gb = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
    $profile = if ($gb -ge 15) { "balanced" } else { "tiny" }
    Write-Host "$gb GB of memory, so using the '$profile' models"
    $brain = @{ tiny = "qwen3.5:2b"; balanced = "qwen3.5:4b" }[$profile]
    $eyes = @{ tiny = "mertkayacs/deixis-0.8b:q4_k_m"; balanced = "mertkayacs/deixis-4b:q4_k_m" }[$profile]
    $cfg = Join-Path $env:LOCALAPPDATA "localdive\localdive\config.toml"
    # ARIS's own model server uses LM Studio's port, which localdive mistakes for LM Studio. Pin everything to Ollama.
    function Write-Config {
        New-Item -ItemType Directory -Force -Path (Split-Path $cfg) | Out-Null
        $t = "profile = `"$profile`"`n`n[brain]`nruntime = `"ollama`"`nmodel = `"$brain`"`nvision = true`n`n" +
             "[eyes]`nruntime = `"ollama`"`nmodel = `"$eyes`"`nadapter = `"deixis`"`nvision = true`n`n[decider]`nruntime = `"ollama`"`n"
        [IO.File]::WriteAllText($cfg, $t, (New-Object Text.UTF8Encoding $false))  # no BOM: localdive can't read one
    }
    Write-Config

    Step "5/6 Downloading models (a few GB, this is the slow part)"
    ollama pull $brain; if (-not $?) { throw "Downloading $brain failed" }
    ollama pull $eyes; if (-not $?) { throw "Downloading $eyes failed" }
    localdive setup --yes
    Write-Config  # in case setup picked a different runtime
    localdive doctor
    if (-not $?) { throw "localdive's own check (doctor) found a problem" }

    Step "6/6 Connecting it to ARIS"
    $shim = Join-Path $env:USERPROFILE "scoop\shims\localdive.ps1"
    $mcpFile = Join-Path $aris "mcp.json"
    $m = if (Test-Path $mcpFile) { Get-Content $mcpFile -Raw | ConvertFrom-Json } else { [pscustomobject]@{ mcpServers = [pscustomobject]@{} } }
    if (-not $m.mcpServers) { $m | Add-Member -NotePropertyName mcpServers -NotePropertyValue ([pscustomobject]@{}) }
    $entry = [pscustomobject]@{ command = "powershell"; args = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $shim, "mcp") }
    $m.mcpServers | Add-Member -NotePropertyName localdive -NotePropertyValue $entry -Force
    $m | ConvertTo-Json -Depth 6 | Set-Content -Path $mcpFile -Encoding UTF8

    $lnk = Join-Path ([Environment]::GetFolderPath("Desktop")) "ARIS Dive.lnk"
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
    $s.TargetPath = "powershell.exe"
    $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$shim`" up"
    $s.IconLocation = Join-Path $aris "aris.ico"
    $s.Description = "Talk to your PC (localdive)"
    $s.Save()

    Write-Host ""
    Write-Host "Done. Restart ARIS (power button, then the desktop icon) to connect it." -ForegroundColor Green
    Write-Host "'ARIS Dive' on your desktop opens the voice overlay. Press Esc twice to stop it."
} catch {
    Write-Host ""
    Write-Host "Install stopped: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Nothing in ARIS was changed. The details are in localdive-install.log."
} finally { Stop-Transcript | Out-Null }
Read-Host "Press Enter to close"

# Saves the Groq, Gemini, Claude, OpenRouter and Kaggle keys for ARIS. A key never shows on screen, in a file or in PowerShell's history.
# They go into your Windows user settings, where ARIS reads them. Run it through "Add AI keys.bat".
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Read-Saved($name) { [Environment]::GetEnvironmentVariable($name, "User") }

function Test-Key($kind, $key) {
    # Asks the service for its model list, which costs nothing. "" means the key works.
    try {
        if ($kind -eq "Groq") { $null = Invoke-RestMethod "https://api.groq.com/openai/v1/models" -Headers @{ Authorization = "Bearer $key" } -TimeoutSec 25 }
        elseif ($kind -eq "Gemini") { $null = Invoke-RestMethod "https://generativelanguage.googleapis.com/v1beta/models?pageSize=5" -Headers @{ "x-goog-api-key" = $key } -TimeoutSec 25 }
        elseif ($kind -eq "OpenRouter") { $null = Invoke-RestMethod "https://openrouter.ai/api/v1/key" -Headers @{ Authorization = "Bearer $key" } -TimeoutSec 25 }
        elseif ($kind -eq "Kaggle") { $null = Invoke-RestMethod "https://api.kaggle.com/v1/models.ModelProxyApiService/GetModelProxyQuotas" -Method Post -Body "{}" -ContentType "application/json" -Headers @{ Authorization = "Bearer $key" } -TimeoutSec 25 }
        else { $null = Invoke-RestMethod "https://api.anthropic.com/v1/models?limit=5" -Headers @{ "x-api-key" = $key; "anthropic-version" = "2023-06-01" } -TimeoutSec 25 }
        return ""
    } catch {
        $code = 0
        if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
        if ($code -in 400, 401, 403) { return "refused" }
        return "unreachable"
    }
}

Write-Host ""
Write-Host "ARIS keys" -ForegroundColor Cyan
Write-Host "Paste each key and press Enter. It stays hidden while you paste. Press Enter alone to skip one."

foreach ($k in @(@("Groq", "ARIS_GROQ_KEY"), @("Gemini", "ARIS_GEMINI_KEY"), @("Claude", "CLAUDE_EDITOR_API_KEY"), @("OpenRouter", "ARIS_OPENROUTER_KEY"), @("Kaggle", "ARIS_KAGGLE_KEY"))) {
    $kind, $name = $k
    Write-Host ""
    $old = Read-Saved $name
    if ($old) {
        $state = Test-Key $kind $old
        if ($state -eq "") { Write-Host "$kind`: a saved key was found and it works. Press Enter to keep it." -ForegroundColor Green }
        elseif ($state -eq "refused") { Write-Host "$kind`: a key is saved, but $kind refuses it. Paste a new one." -ForegroundColor Yellow }
        else { Write-Host "$kind`: a key is saved, but I couldn't reach $kind to check it. Press Enter to keep it." -ForegroundColor Yellow }
    }
    $secure = Read-Host "$kind key" -AsSecureString
    $key = ([Net.NetworkCredential]::new("", $secure).Password).Trim()
    if (-not $key) { Write-Host "Skipped."; continue }
    $state = Test-Key $kind $key
    if ($state -eq "refused") { Write-Host "$kind refused that key, so it wasn't saved. Copy it again and rerun this." -ForegroundColor Red; continue }
    [Environment]::SetEnvironmentVariable($name, $key, "User")
    if ($state -eq "") { Write-Host "$kind works. Saved." -ForegroundColor Green }
    else { Write-Host "Saved, but I couldn't reach $kind to check it." -ForegroundColor Yellow }
}
$key = $null
Write-Host ""
Write-Host "Done. You can close this window." -ForegroundColor Cyan

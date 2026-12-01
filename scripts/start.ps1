[CmdletBinding()]
param([switch]$PromptForGeminiKey)
. (Join-Path $PSScriptRoot 'common.ps1')
Assert-Setup

$logDir = (New-Item -ItemType Directory -Force (Join-Path $RepoRoot '.local/logs')).FullName
$previousOrigin = $env:MEETINTEL_API_ORIGIN
$backendProcess = $null
$frontendProcess = $null
$originalKey = $env:GEMINI_API_KEY
$originalHf = $env:HF_TOKEN
$originalGoogleKey = $env:GOOGLE_API_KEY
try {
    $env:MEETINTEL_API_ORIGIN = Get-ApiOrigin
    if ($PromptForGeminiKey) {
        $privateKey = Read-Host 'Gemini API key (hidden, backend process only)' -AsSecureString
        try { $env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', $privateKey).Password }
        finally { $privateKey.Dispose() }
    }
    $backendProcess = Start-Process -FilePath $ProjectPython -ArgumentList '-m','app' -WorkingDirectory $BackendDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir 'backend.out.log') -RedirectStandardError (Join-Path $logDir 'backend.err.log')
    $env:GEMINI_API_KEY = $null
    $env:GOOGLE_API_KEY = $null
    $env:HF_TOKEN = $null
    $frontendProcess = Start-Process -FilePath (Get-Command node.exe).Source -ArgumentList 'node_modules/vite/bin/vite.js' -WorkingDirectory $FrontendDir -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDir 'frontend.out.log') -RedirectStandardError (Join-Path $logDir 'frontend.err.log')
    Write-Host "Workspace http://127.0.0.1:5173  |  API $env:MEETINTEL_API_ORIGIN"
    Write-Host 'Press Ctrl+C to stop both services. Logs are under .local/logs.'
    while (!$backendProcess.HasExited -and !$frontendProcess.HasExited) { Start-Sleep -Milliseconds 400 }
    throw 'A service exited. Check .local/logs for startup errors.'
} finally {
    $env:GEMINI_API_KEY = $originalKey
    $env:GOOGLE_API_KEY = $originalGoogleKey
    $env:HF_TOKEN = $originalHf
    foreach ($process in @($frontendProcess, $backendProcess)) {
        if ($null -ne $process -and !$process.HasExited) {
            & taskkill.exe /PID $process.Id /T /F | Out-Null
        }
    }
    $env:MEETINTEL_API_ORIGIN = $previousOrigin
}

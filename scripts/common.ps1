$ErrorActionPreference = 'Stop'
$RepoRoot = Split-Path $PSScriptRoot -Parent
$BackendDir = Join-Path $RepoRoot 'backend'
$FrontendDir = Join-Path $RepoRoot 'frontend'
$ProjectPython = Join-Path $RepoRoot '.venv/Scripts/python.exe'

function Assert-Success([string]$Operation) {
    if ($LASTEXITCODE -ne 0) { throw "$Operation failed with exit code $LASTEXITCODE." }
}

function Get-ApiOrigin {
    Push-Location $BackendDir
    try {
        $origin = & $ProjectPython -c "from app.core.config import Settings; s=Settings(); print(f'http://{s.host}:{s.port}')"
        Assert-Success 'Reading backend configuration'
        return $origin
    } finally { Pop-Location }
}

function Assert-Setup {
    if (!(Test-Path -LiteralPath $ProjectPython)) { throw 'Run scripts/setup.ps1 first.' }
}

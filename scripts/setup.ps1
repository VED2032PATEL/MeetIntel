[CmdletBinding()]
param([string]$Python, [switch]$WithAI, [switch]$CoreOnly)
. (Join-Path $PSScriptRoot 'common.ps1')

Get-Command node.exe,npm.cmd -ErrorAction Stop | Out-Null
$nodeVersion = & node.exe -p 'process.versions.node'
if ([version]$nodeVersion -lt [version]'22.12.0') { throw 'Install Node.js 22.12 or newer before setup.' }
if (!(Test-Path -LiteralPath $ProjectPython)) {
    if ($Python) {
        & $Python -c 'import sys; sys.exit(sys.version_info[:2] != (3,11))'
        Assert-Success 'Python 3.11 check'
        & $Python -m venv (Join-Path $RepoRoot '.venv')
    } else {
        & py -3.11 -m venv (Join-Path $RepoRoot '.venv')
    }
    Assert-Success 'Creating project virtual environment'
}
& $ProjectPython -c 'import sys; sys.exit(sys.version_info[:2] != (3,11))'
Assert-Success 'Checking project Python version'
$requirements = if ($CoreOnly -and !$WithAI) { 'requirements.txt' } else { 'requirements-ai.txt' }
& $ProjectPython -m pip install --disable-pip-version-check -r (Join-Path $BackendDir $requirements)
Assert-Success 'Installing locked Python dependencies'
$envPath = Join-Path $BackendDir '.env'
if (!(Test-Path -LiteralPath $envPath)) { Copy-Item -LiteralPath (Join-Path $BackendDir '.env.example') -Destination $envPath }
& $ProjectPython -m alembic -c (Join-Path $BackendDir 'alembic.ini') upgrade head
Assert-Success 'Migrating database'
Push-Location $FrontendDir
try {
    & npm.cmd ci
    Assert-Success 'Installing locked frontend dependencies'
} finally { Pop-Location }
Write-Host 'Setup complete. Run scripts/start.ps1.'

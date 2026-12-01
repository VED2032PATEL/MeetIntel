[CmdletBinding()]
param([switch]$Browser)
. (Join-Path $PSScriptRoot 'common.ps1')
Assert-Setup
$previousTemp = $env:PYTEST_DEBUG_TEMPROOT
Push-Location $RepoRoot
try {
    $env:PYTEST_DEBUG_TEMPROOT = (New-Item -ItemType Directory -Force '.local/pytest').FullName
    & $ProjectPython -m pytest -q
    Assert-Success 'Backend tests'
    Set-Location $FrontendDir
    & npm.cmd test
    Assert-Success 'Frontend tests'
    & npm.cmd run build
    Assert-Success 'Production build'
    if ($Browser) {
        & npm.cmd run test:e2e
        Assert-Success 'Browser tests'
    }
} finally {
    $env:PYTEST_DEBUG_TEMPROOT = $previousTemp
    Pop-Location
}

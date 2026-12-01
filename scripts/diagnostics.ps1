[CmdletBinding()]
param()
. (Join-Path $PSScriptRoot 'common.ps1')
Assert-Setup
$origin = Get-ApiOrigin
Write-Host "Checking $origin"
Invoke-RestMethod -Uri "$origin/api/health" -TimeoutSec 8 | ConvertTo-Json
Invoke-RestMethod -Uri "$origin/api/diagnostics" -TimeoutSec 8 | ConvertTo-Json -Depth 5

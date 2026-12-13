[CmdletBinding()]
param(
    [ValidateRange(1, 65535)][int]$BackendPort = 8000,
    [ValidateRange(1, 65535)][int]$FrontendPort = 5173,
    [string]$RuntimeDir,
    [ValidateRange(1, 300)][int]$Timeout = 35,
    [switch]$NoBrowser
)
& (Join-Path $PSScriptRoot 'start.ps1') -Mode demo @PSBoundParameters
exit $LASTEXITCODE

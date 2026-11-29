<#
.SYNOPSIS
    Exercise the upstream sync conflict resolver before a scheduled sync runs it.
.NOTES
    Copyright 2026 HushGram contributors. GPL-3.0-only.
    https://github.com/SysAdminDoc/HushGram
#>
[CmdletBinding()]
param([string]$Root)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = [IO.Path]::GetFullPath($Root)
. (Join-Path $PSScriptRoot 'script-wiring.ps1')
if (-not (Test-PushGateRunsSuite (Join-Path $Root 'scripts/pre-push.ps1') 'scripts/test-sync-conflicts.ps1')) {
    throw 'The push gate does not dispatch the sync conflict suite.'
}
& py -3.13 -B (Join-Path $Root 'scripts/test-sync-conflicts.py')
if ($LASTEXITCODE -ne 0) { throw "test-sync-conflicts.py failed ($LASTEXITCODE)." }

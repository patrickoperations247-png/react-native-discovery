<#
.SYNOPSIS
    Download every Python package docsbot needs, so a server with no internet can install it.

.DESCRIPTION
    Run on any machine with internet, copy the folder to the server, then run
    .\scripts\setup.ps1 -Wheelhouse <folder>. Exact versions come from constraints.txt.

.EXAMPLE
    .\scripts\build-wheelhouse.ps1                                    # for a Windows server with Python 3.13
    .\scripts\build-wheelhouse.ps1 -PythonVersion 3.14
    .\scripts\build-wheelhouse.ps1 -Platform '' -PythonVersion ''     # for this machine
#>
[CmdletBinding()]
param(
    [string]$Out,
    [string]$Platform = 'win_amd64',
    [string]$PythonVersion = '3.13',
    [string]$Python
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
$Root = Split-Path -Parent $PSScriptRoot
$OnWindows = ($PSVersionTable.PSEdition -eq 'Desktop') -or $IsWindows
if (-not $Out) { $Out = Join-Path $Root 'wheels' }

$pyArgs = @()
if (-not $Python) {
    if ($OnWindows -and (Get-Command py -ErrorAction SilentlyContinue)) { $Python = 'py'; $pyArgs = @('-3') }
    elseif ($OnWindows) { $Python = 'python' }
    else { $Python = 'python3' }
}

# Pins without their environment markers: markers are judged on this machine, not the
# target, so e.g. Windows-only tzdata would otherwise be skipped when building on Linux.
$pins = Get-Content -LiteralPath (Join-Path $Root 'constraints.txt') |
    ForEach-Object { (($_ -replace '#.*$', '') -split ';')[0].Trim() } |
    Where-Object { $_ }

$target = @()
if ($Platform) { $target += @('--platform', $Platform, '--implementation', 'cp') }
if ($PythonVersion) { $target += @('--python-version', $PythonVersion) }

& $Python @pyArgs -m pip download --quiet --disable-pip-version-check --no-deps `
    --only-binary=:all: --dest $Out @target @pins setuptools
if ($LASTEXITCODE -ne 0) { throw 'Downloading packages failed (see the pip output above).' }

$count = @(Get-ChildItem -LiteralPath $Out -Filter *.whl).Count
Write-Host "Saved $count packages to $Out" -ForegroundColor Green
Write-Host 'Copy this folder to the server, then run: .\scripts\setup.ps1 -Wheelhouse <folder>'

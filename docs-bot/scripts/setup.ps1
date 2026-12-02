<#
.SYNOPSIS
    One-time install of docsbot: Python virtual environment, dependencies, docsbot.env.

.EXAMPLE
    .\scripts\setup.ps1            # install, then edit docsbot.env
    .\scripts\setup.ps1 -InitDb    # also create the database tables
    .\scripts\setup.ps1 -Wheelhouse D:\docsbot-wheels   # install with no internet
#>
[CmdletBinding()]
param(
    [string]$Python,
    [string]$Wheelhouse,   # folder made by build-wheelhouse.ps1, for offline installs
    [switch]$InitDb
)
Set-StrictMode -Version 2   # an undefined variable is an error, not a silent $null

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$OnWindows = ($PSVersionTable.PSEdition -eq 'Desktop') -or $IsWindows
$venv = Join-Path $Root '.venv'
if ($OnWindows) { $venvPython = Join-Path $venv 'Scripts\python.exe' } else { $venvPython = Join-Path $venv 'bin/python' }

$pyArgs = @()
if (-not $Python) {
    if ($OnWindows -and (Get-Command py -ErrorAction SilentlyContinue)) { $Python = 'py'; $pyArgs = @('-3') }
    elseif ($OnWindows) { $Python = 'python' }
    else { $Python = 'python3' }
}
if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    throw 'Python was not found. Install Python 3.11 or newer from python.org (tick "Add to PATH").'
}
$version = & $Python @pyArgs -c 'import sys; print(*sys.version_info[:2], sep=chr(46))'
if ($LASTEXITCODE -ne 0 -or [version]$version -lt [version]'3.11') {
    throw "Python 3.11 or newer is required (found $version)."
}

if (-not (Test-Path -LiteralPath $venvPython)) {
    Write-Host "Creating virtual environment in $venv"
    & $Python @pyArgs -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the virtual environment.' }
}
Write-Host 'Installing docsbot and its dependencies'
$pipArgs = @('install', '--quiet', '--disable-pip-version-check', '-c', (Join-Path $Root 'constraints.txt'))
if ($Wheelhouse) {
    if (-not (Test-Path -LiteralPath $Wheelhouse -PathType Container)) { throw "Wheelhouse folder not found: $Wheelhouse" }
    $pipArgs += @('--no-index', '--find-links', $Wheelhouse)   # never contact the internet
}
& $venvPython -m pip @pipArgs -e $Root
if ($LASTEXITCODE -ne 0) { throw 'Installing dependencies failed (see the pip output above).' }

$envFile = Join-Path $Root 'docsbot.env'
if (-not (Test-Path -LiteralPath $envFile)) {
    Copy-Item -LiteralPath (Join-Path $Root 'docsbot.env.example') -Destination $envFile
    Write-Host "Created $envFile. Set the database password and model settings in it." -ForegroundColor Yellow
}
if ($InitDb) {
    & (Join-Path $PSScriptRoot 'docsbot.ps1') init-db
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Write-Host 'Setup complete.' -ForegroundColor Green

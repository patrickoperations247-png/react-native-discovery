<#
.SYNOPSIS
    Run a docsbot command using the settings in docsbot.env.

.EXAMPLE
    .\scripts\docsbot.ps1 init-db
    .\scripts\docsbot.ps1 add-user maria --groups hr,everyone
    .\scripts\docsbot.ps1 ingest '\\fileserver\HR\Policies' --groups hr
    .\scripts\docsbot.ps1 ask --as maria 'How many holiday days do I get?'
    .\scripts\docsbot.ps1 serve --host 0.0.0.0 --port 8000
#>
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
$Root = Split-Path -Parent $PSScriptRoot
$OnWindows = ($PSVersionTable.PSEdition -eq 'Desktop') -or $IsWindows
if ($OnWindows) { $exe = Join-Path $Root '.venv\Scripts\docsbot.exe' } else { $exe = Join-Path $Root '.venv/bin/docsbot' }
if (-not (Test-Path -LiteralPath $exe)) { throw 'docsbot is not installed yet. Run .\scripts\setup.ps1 first.' }

$previous = $env:DOCSBOT_ENV_FILE
if (-not $env:DOCSBOT_ENV_FILE) { $env:DOCSBOT_ENV_FILE = Join-Path $Root 'docsbot.env' }
try {
    & $exe @args
    $code = $LASTEXITCODE
} finally {
    $env:DOCSBOT_ENV_FILE = $previous
}
exit $code

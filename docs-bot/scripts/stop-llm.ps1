<#
.SYNOPSIS
    Stop the model servers started by start-llm.ps1.
#>
[CmdletBinding()]
param([string]$LogDir)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
if (-not $LogDir) { $LogDir = Join-Path (Split-Path -Parent $PSScriptRoot) 'logs' }
$pidFile = Join-Path $LogDir 'llm.pids'
if (-not (Test-Path -LiteralPath $pidFile)) {
    Write-Host 'No model servers are recorded as running.'
    exit 0
}
foreach ($id in Get-Content -LiteralPath $pidFile) {
    $process = Get-Process -Id ([int]$id) -ErrorAction SilentlyContinue
    if ($process) {
        Stop-Process -Id $process.Id -Force
        $process.WaitForExit(10000) | Out-Null
        Write-Host "Stopped model server (process $id)"
    }
}
Remove-Item -LiteralPath $pidFile

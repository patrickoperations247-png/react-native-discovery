<#
.SYNOPSIS
    Windows only: start docsbot (and optionally the model servers) automatically at boot.

.DESCRIPTION
    Registers Task Scheduler tasks that run as SYSTEM at startup and restart on failure.
    -OpenFirewall allows the web port from the local subnet only. Run as Administrator.

.EXAMPLE
    .\scripts\register-startup.ps1 -OpenFirewall `
        -ChatModel D:\models\chat-model.Q6_K_L.gguf -EmbedModel D:\models\nomic-embed-text-v1.5.Q8_0.gguf `
        -LlamaServer C:\llama.cpp\llama-server.exe

.EXAMPLE
    .\scripts\register-startup.ps1 -Unregister
#>
#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$BindAddress = '0.0.0.0',
    [string]$ChatModel,
    [string]$EmbedModel,
    [string]$LlamaServer = 'llama-server',
    [switch]$OpenFirewall,
    [switch]$Unregister
)

$ErrorActionPreference = 'Stop'
$tasks = @('docsbot-web', 'docsbot-models')

if ($Unregister) {
    foreach ($name in $tasks) { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue }
    Remove-NetFirewallRule -DisplayName 'docsbot web' -ErrorAction SilentlyContinue
    Write-Host 'Startup tasks removed.'
    exit 0
}

$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -StartWhenAvailable

function Register-DocsbotTask([string]$Name, [string]$Arguments) {
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
        -Argument "-NoProfile -ExecutionPolicy Bypass $Arguments" -WorkingDirectory (Split-Path -Parent $PSScriptRoot)
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $trigger -Principal $principal `
        -Settings $settings -Force | Out-Null
    Write-Host "Registered startup task '$Name'"
}

if ($ChatModel -and $EmbedModel) {
    $script = Join-Path $PSScriptRoot 'start-llm.ps1'
    Register-DocsbotTask 'docsbot-models' ("-File `"$script`" -ChatModel `"$ChatModel`" " +
        "-EmbedModel `"$EmbedModel`" -LlamaServer `"$LlamaServer`" -Wait")
}
$script = Join-Path $PSScriptRoot 'docsbot.ps1'
Register-DocsbotTask 'docsbot-web' "-File `"$script`" serve --host $BindAddress --port $Port"

if ($OpenFirewall) {
    Remove-NetFirewallRule -DisplayName 'docsbot web' -ErrorAction SilentlyContinue
    New-NetFirewallRule -DisplayName 'docsbot web' -Direction Inbound -Protocol TCP -LocalPort $Port `
        -RemoteAddress LocalSubnet -Action Allow | Out-Null
    Write-Host "Firewall: port $Port open to the local subnet only"
}
Write-Host 'Done. The tasks start at the next boot; run Start-ScheduledTask docsbot-web to start now.' -ForegroundColor Green

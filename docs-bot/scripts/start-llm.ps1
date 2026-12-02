<#
.SYNOPSIS
    Start local llama.cpp model servers for docsbot: one chat model, one embedding model.

.DESCRIPTION
    Works with any GGUF chat model, for example a huihui-ai build in Q6_K_L quality.
    Binds to 127.0.0.1 by default, so the models answer only programs on this server.
    With -UpdateEnvFile it writes the matching settings (URLs, model names, embedding
    size, API key) into docsbot.env.

.EXAMPLE
    .\scripts\start-llm.ps1 -ChatModel D:\models\chat-model.Q6_K_L.gguf `
        -EmbedModel D:\models\nomic-embed-text-v1.5.Q8_0.gguf -UpdateEnvFile

.EXAMPLE
    # Keep running in the foreground (for Task Scheduler); stops both servers on exit.
    .\scripts\start-llm.ps1 -ChatModel ... -EmbedModel ... -Wait
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ChatModel,
    [Parameter(Mandatory = $true)][string]$EmbedModel,
    [string]$LlamaServer = 'llama-server',
    [string]$BindAddress = '127.0.0.1',
    [int]$ChatPort = 8080,
    [int]$EmbedPort = 8081,
    [int]$ContextSize = 16384,   # shared by -Parallel slots
    [int]$Parallel = 4,          # questions answered at the same time
    [int]$GpuLayers = 999,       # 999 = everything on the GPU; 0 = CPU only
    [string]$ApiKey,
    [string]$LogDir,
    [string]$EnvFile,
    [switch]$UpdateEnvFile,
    [switch]$Wait,
    [int]$StartupTimeoutSec = 600
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
$Root = Split-Path -Parent $PSScriptRoot
$OnWindows = ($PSVersionTable.PSEdition -eq 'Desktop') -or $IsWindows
if (-not $LogDir) { $LogDir = Join-Path $Root 'logs' }
if (-not $EnvFile) {
    if ($env:DOCSBOT_ENV_FILE) { $EnvFile = $env:DOCSBOT_ENV_FILE } else { $EnvFile = Join-Path $Root 'docsbot.env' }
}
$EnvFile = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($EnvFile)
$web = @{ UseBasicParsing = $true }
if ($PSVersionTable.PSVersion.Major -ge 7) { $web['NoProxy'] = $true }  # model traffic never uses a proxy

foreach ($model in @($ChatModel, $EmbedModel)) {
    if (-not (Test-Path -LiteralPath $model -PathType Leaf)) { throw "Model file not found: $model" }
}
$server = Get-Command $LlamaServer -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $server) {
    throw "llama-server not found. Download a llama.cpp release for your GPU and pass -LlamaServer C:\path\to\llama-server.exe"
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$pidFile = Join-Path $LogDir 'llm.pids'
if (Test-Path -LiteralPath $pidFile) {
    $alive = Get-Content -LiteralPath $pidFile | ForEach-Object { Get-Process -Id ([int]$_) -ErrorAction SilentlyContinue }
    if ($alive) { throw "Model servers are already running (see $pidFile). Run .\scripts\stop-llm.ps1 first." }
    Remove-Item -LiteralPath $pidFile
}

function Format-Arg([string]$Value) {
    if ($Value -match '[\s"]') { return '"' + ($Value -replace '"', '\"') + '"' }
    return $Value
}

function Start-ModelServer([string]$Name, [string[]]$Arguments) {
    $start = @{
        FilePath               = $server.Source
        ArgumentList           = ($Arguments -join ' ')
        RedirectStandardOutput = (Join-Path $LogDir "$Name.log")
        RedirectStandardError  = (Join-Path $LogDir "$Name.err.log")
        PassThru               = $true
    }
    if ($OnWindows) { $start['WindowStyle'] = 'Hidden' }
    $process = Start-Process @start
    Add-Content -LiteralPath $pidFile -Value $process.Id
    return $process
}

$probeHost = $BindAddress
if (@('0.0.0.0', '::', '*') -contains $BindAddress) { $probeHost = '127.0.0.1' }

function Wait-Healthy($Process, [int]$Port, [string]$Name) {
    $deadline = (Get-Date).AddSeconds($StartupTimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if ($Process.HasExited) {
            $tail = Get-Content -LiteralPath (Join-Path $LogDir "$Name.err.log") -Tail 20 -ErrorAction SilentlyContinue | Out-String
            throw "The $Name model server stopped while starting. Last log lines:`n$tail"
        }
        try {
            $response = Invoke-WebRequest @web -Uri "http://${probeHost}:$Port/health" -TimeoutSec 5
            if ($response.StatusCode -eq 200) { return }
        } catch { }   # 503 while the model loads, or not listening yet
        Start-Sleep -Milliseconds 500
    }
    throw "The $Name model server did not become ready within $StartupTimeoutSec seconds."
}

$common = @('--host', $BindAddress, '-ngl', $GpuLayers)
if ($ApiKey) { $common += @('--api-key', (Format-Arg $ApiKey)) }

try {
    Write-Host "Starting chat model $(Split-Path -Leaf $ChatModel) on port $ChatPort"
    $chat = Start-ModelServer 'llm-chat' (@('-m', (Format-Arg $ChatModel), '--port', $ChatPort,
            '-c', $ContextSize, '-np', $Parallel, '--jinja') + $common)
    Write-Host "Starting embedding model $(Split-Path -Leaf $EmbedModel) on port $EmbedPort"
    $embed = Start-ModelServer 'llm-embed' (@('-m', (Format-Arg $EmbedModel), '--port', $EmbedPort,
            '--embeddings', '-c', 2048) + $common)

    Wait-Healthy $embed $EmbedPort 'llm-embed'
    Wait-Healthy $chat $ChatPort 'llm-chat'

    $headers = @{}
    if ($ApiKey) { $headers['Authorization'] = "Bearer $ApiKey" }
    $probe = @{ model = 'probe'; input = @('dimension probe') } | ConvertTo-Json
    $result = Invoke-RestMethod @web -Method Post -Uri "http://${probeHost}:$EmbedPort/v1/embeddings" `
        -Headers $headers -ContentType 'application/json' -Body $probe
    $dimension = @($result.data[0].embedding).Count
} catch {
    Get-Content -LiteralPath $pidFile -ErrorAction SilentlyContinue |
        ForEach-Object { Stop-Process -Id ([int]$_) -Force -ErrorAction SilentlyContinue }
    Remove-Item -LiteralPath $pidFile -ErrorAction SilentlyContinue
    throw
}

$values = [ordered]@{
    DOCSBOT_LLM_BASE_URL   = "http://${probeHost}:$ChatPort/v1"
    DOCSBOT_EMBED_BASE_URL = "http://${probeHost}:$EmbedPort/v1"
    DOCSBOT_CHAT_MODEL     = [IO.Path]::GetFileNameWithoutExtension($ChatModel)
    DOCSBOT_EMBED_MODEL    = [IO.Path]::GetFileNameWithoutExtension($EmbedModel)
    DOCSBOT_EMBED_DIM      = $dimension
}
if ($ApiKey) { $values['DOCSBOT_LLM_API_KEY'] = $ApiKey }

if ($UpdateEnvFile) {
    $lines = New-Object System.Collections.Generic.List[string]
    if (Test-Path -LiteralPath $EnvFile) { foreach ($l in [IO.File]::ReadAllLines($EnvFile)) { $lines.Add($l) } }
    foreach ($key in $values.Keys) {
        $line = "$key=$($values[$key])"
        $index = -1
        for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match "^\s*$key\s*=") { $index = $i; break } }
        if ($index -ge 0) { $lines[$index] = $line } else { $lines.Add($line) }
    }
    [IO.File]::WriteAllLines($EnvFile, $lines, (New-Object System.Text.UTF8Encoding $false))
    Write-Host "Updated $EnvFile"
} else {
    Write-Host "`nAdd these lines to docsbot.env (or re-run with -UpdateEnvFile):"
    foreach ($key in $values.Keys) { Write-Host "$key=$($values[$key])" }
}
Write-Host "Model servers ready (embedding size $dimension). Logs: $LogDir" -ForegroundColor Green

if ($Wait) {
    try { Wait-Process -Id $chat.Id, $embed.Id -ErrorAction SilentlyContinue }
    finally {
        Stop-Process -Id $chat.Id, $embed.Id -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $pidFile -ErrorAction SilentlyContinue
    }
}

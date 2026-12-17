#requires -Version 5.1
<#
.SYNOPSIS
Start the loopback CampusPilot API with the project's own local model credentials.

.DESCRIPTION
Reads DEEPSEEK_API_KEY from the project .env through the shared reader in
scripts/CampusPilotCredentials.ps1, then injects it into the API child process only.
The value never appears in arguments, JSON output, logs or persisted files, and the
caller's own environment is restored when this script returns.

A port that is already serving CampusPilot is reported as already_running and no second
report writer is started. A port owned by anything else is refused.
Missing or invalid credentials fail before any queue-capable process starts.

Works in Windows PowerShell 5.1 and PowerShell 7.

.PARAMETER Port
Loopback port for the API. Default 8000.

.PARAMETER Wait
Stay in the foreground instead of returning after the child starts.

.PARAMETER Launcher
Internal test seam: a scriptblock that receives the launch plan and starts the child.
Never pass a credential through it; the plan carries only file path, arguments,
working directory and the environment keys to set.
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$ProjectRoot = '',
    [string]$PythonPath = '',
    [switch]$Wait,
    [scriptblock]$Launcher
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:credentialNames = @('DEEPSEEK_API_KEY', 'DEEPSEEK_MODEL')
$script:parentRestored = $null

function Write-StartupResult {
    param([string]$Status, [int]$Port, [string]$Message, [int]$ProcessId = 0, [string]$ErrorCode = '')
    $result = [ordered]@{
        status = $Status
        port = $Port
        pid = $ProcessId
        error_code = $ErrorCode
        message = $Message
    }
    # Boolean only: records that the caller's own environment was restored, never a value.
    if ($null -ne $script:parentRestored) { $result['parent_env_restored'] = [bool]$script:parentRestored }
    [pscustomobject]$result | ConvertTo-Json -Compress
}

function Get-ListeningProcessId {
    param([int]$Port)
    try {
        $connection = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop |
            Select-Object -First 1
        if ($null -ne $connection) { return [int]$connection.OwningProcess }
        return 0
    }
    catch { return 0 }
}

function Test-LoopbackApiHealth {
    param([int]$Port)
    # Returns 'campus_pilot', 'other' or 'none'. A health body alone is not proof that
    # credentials work, only that something answers on this loopback port.
    try {
        $response = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/api/v1/health" -f $Port) -TimeoutSec 3 -UseBasicParsing
        $body = $response.Content | ConvertFrom-Json
        if ($body.service -eq 'CampusPilot') { return 'campus_pilot' }
        return 'other'
    }
    catch {
        if ($null -ne $_.Exception.Response) { return 'other' }
        return 'none'
    }
}

function Stop-SafeExit {
    param([string]$Status, [int]$Port, [string]$Message, [int]$ExitCode, [string]$ErrorCode = '')
    Write-StartupResult -Status $Status -Port $Port -Message $Message -ErrorCode $ErrorCode
    exit $ExitCode
}

if ([string]::IsNullOrWhiteSpace($ProjectRoot)) { $ProjectRoot = Split-Path -Parent $PSScriptRoot }
$ProjectRoot = [IO.Path]::GetFullPath($ProjectRoot)
$backend = Join-Path $ProjectRoot 'backend'
if (-not (Test-Path -LiteralPath (Join-Path $backend 'app/main.py'))) {
    Stop-SafeExit -Status 'failed' -Port $Port -Message '未找到 backend/app/main.py；ProjectRoot 不是 CampusPilot 仓库根目录' -ExitCode 1 -ErrorCode 'project_root_invalid'
}

if ([string]::IsNullOrWhiteSpace($PythonPath)) {
    $PythonPath = Join-Path $backend '.venv/Scripts/python.exe'
    if (-not (Test-Path -LiteralPath $PythonPath)) { $PythonPath = Join-Path $backend '.venv/bin/python' }
}
if (-not (Test-Path -LiteralPath $PythonPath)) {
    Stop-SafeExit -Status 'failed' -Port $Port -Message '未找到后端虚拟环境 Python；先按 backend/README 安装依赖' -ExitCode 1 -ErrorCode 'python_missing'
}

# One writer per report directory: never start beside a healthy instance or an unknown owner.
$owner = Get-ListeningProcessId -Port $Port
if ($owner -gt 0) {
    $health = Test-LoopbackApiHealth -Port $Port
    if ($health -eq 'campus_pilot') {
        Stop-SafeExit -Status 'already_running' -Port $Port -Message '该端口已有 CampusPilot API 在运行；未启动第二个报告写入者' -ExitCode 0
    }
    Stop-SafeExit -Status 'failed' -Port $Port -Message "端口已被其他进程占用（PID $owner）；未接管或终止该进程" -ExitCode 1 -ErrorCode 'port_in_use'
}

# Credentials are resolved before any queue-capable process exists.
try {
    . (Join-Path $PSScriptRoot 'CampusPilotCredentials.ps1')
    $apiKey = Get-CampusPilotLocalApiKey -ProjectRoot $ProjectRoot
    $model = Get-CampusPilotLocalModel -ProjectRoot $ProjectRoot
}
catch {
    Stop-SafeExit -Status 'failed' -Port $Port -Message '本项目 .env 缺少可用的模型凭据；未启动 API，也就不会继续消耗自动任务' -ExitCode 1 -ErrorCode 'credential_invalid'
}
if ([string]::IsNullOrWhiteSpace($apiKey)) {
    Stop-SafeExit -Status 'failed' -Port $Port -Message '本项目 .env 缺少可用的模型凭据；未启动 API，也就不会继续消耗自动任务' -ExitCode 1 -ErrorCode 'credential_invalid'
}

$overrides = [ordered]@{ DEEPSEEK_API_KEY = $apiKey }
if (-not [string]::IsNullOrWhiteSpace($model)) { $overrides['DEEPSEEK_MODEL'] = $model }
$arguments = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', [string]$Port)
$plan = [pscustomobject][ordered]@{
    FilePath = $PythonPath
    Arguments = $arguments
    WorkingDirectory = $backend
    Environment = $overrides
}

$saved = @{}
foreach ($name in $script:credentialNames) {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
$process = $null
try {
    foreach ($name in $overrides.Keys) {
        [Environment]::SetEnvironmentVariable($name, [string]$overrides[$name], 'Process')
    }
    if ($null -ne $Launcher) {
        $process = & $Launcher $plan
    }
    else {
        $process = Start-Process -FilePath $plan.FilePath -ArgumentList $plan.Arguments `
            -WorkingDirectory $plan.WorkingDirectory -PassThru -WindowStyle Hidden
    }
}
catch {
    Stop-SafeExit -Status 'failed' -Port $Port -Message 'API 子进程启动失败；未输出凭据' -ExitCode 1 -ErrorCode 'launch_failed'
}
finally {
    foreach ($name in $script:credentialNames) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
    # Compare against what this process had before any override; report the outcome, not the value.
    $script:parentRestored = [Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY', 'Process') -eq $saved['DEEPSEEK_API_KEY']
    $apiKey = $null
    $overrides = $null
    $plan = $null
}

$pidValue = if ($null -ne $process -and $process.PSObject.Properties['Id']) { [int]$process.Id } else { 0 }

if ($null -ne $Launcher) {
    # Dry run with an injected launcher: no health endpoint is expected from a fake child.
    Write-StartupResult -Status 'launched' -Port $Port -Message '已通过注入的启动器启动；未做健康探测' -ProcessId $pidValue
    exit 0
}

if ($Wait -and $null -ne $process) {
    if ($null -ne $process.PSObject.Properties['WaitForExit']) { $process.WaitForExit() }
    Stop-SafeExit -Status 'exited' -Port $Port -Message 'API 前台进程已退出' -ExitCode 0
}

# Startup is reported as started only after the loopback health endpoint answers.
$deadline = (Get-Date).AddSeconds(30)
$healthy = $false
while ((Get-Date) -lt $deadline) {
    if ((Test-LoopbackApiHealth -Port $Port) -eq 'campus_pilot') { $healthy = $true; break }
    Start-Sleep -Milliseconds 500
}
if (-not $healthy) {
    Stop-SafeExit -Status 'failed' -Port $Port -Message 'API 进程已启动但健康检查未通过；未据此声称模型可用' -ExitCode 1 -ErrorCode 'health_timeout'
}

Write-StartupResult -Status 'started' -Port $Port -Message 'CampusPilot API 已在本机回环启动；凭据只在子进程环境中，健康成功不代表模型可用' -ProcessId $pidValue
exit 0

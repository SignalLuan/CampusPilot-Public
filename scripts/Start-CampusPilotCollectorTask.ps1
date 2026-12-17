<## CampusPilot collector launcher. Runs under Task Scheduler, not attached to any terminal. ##>
<##
  WorkerArguments 默认带 --live：它让 API 队列自动为新公告生成报告，可能产生模型费用。
  本任务里 worker 自身不调模型，DAILY_CALL_LIMIT / CALLS_PER_TICK 也不生效，
  唯一闸门是 meta.live_enabled 与 meta.paid_paused。
  要跑不带付费的实例，显式传 -WorkerArguments @('-m','app.collection.worker','--watch')。
##>
[CmdletBinding()]
param(
    [string]$PythonPath,
    [string[]]$WorkerArguments = @('-m', 'app.collection.worker', '--watch', '--live'),
    [string]$LogPath
)
$ErrorActionPreference = 'Stop'

# 项目根从脚本自身位置推导：<root>\scripts\this-file.ps1
$root = Split-Path -Parent $PSScriptRoot
if (-not $PythonPath) { $PythonPath = Join-Path $root 'backend\.venv\Scripts\python.exe' }
if (-not $LogPath) { $LogPath = Join-Path $root 'runtime_data\collector\task.log' }
$backend = Join-Path $root 'backend'

if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) { throw "python_not_found: $PythonPath" }
if (-not (Test-Path -LiteralPath $backend -PathType Container)) { throw "backend_not_found: $backend" }
$logDirectory = Split-Path -Parent $LogPath
if (-not (Test-Path -LiteralPath $logDirectory -PathType Container)) {
    New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
}

# 逐行追加、写完即关：不用 Add-Content 挂在管道上（那样会整段独占文件，
# 运行期间任何读取都会失败）。只追加，从不清空。
$utf8 = New-Object System.Text.UTF8Encoding($true)
function Write-LogLine([string]$Text) {
    $line = '{0} {1}' -f (Get-Date).ToString('yyyy-MM-dd HH:mm:ss'), $Text
    [IO.File]::AppendAllText($LogPath, $line + [Environment]::NewLine, $utf8)
}

$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
Set-Location -LiteralPath $backend

# Python 输出是 UTF-8，PS 5.1 默认按 GBK 解码子进程 stdout，中文会变乱码。
# 这里只改本进程的解码方式，不动系统区域设置；无控制台时忽略。
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }

Write-LogLine ('[task] launcher start powershell_pid={0} python={1}' -f $PID, $PythonPath)

# 等待 Python 结束，把 stdout/stderr 逐行落盘，并保留真实退出码。
# 注意：PS 5.1 在 ErrorActionPreference=Stop 下会把子进程 stderr 当成终止错误，
# 造成启动器提前退出（Python 仍活着、退出码被写成 1），因此这里临时降为 Continue。
$ErrorActionPreference = 'Continue'
& $PythonPath @WorkerArguments 2>&1 | ForEach-Object { Write-LogLine "$_" }
$ErrorActionPreference = 'Stop'

$exitCode = $LASTEXITCODE
if ($null -eq $exitCode) { $exitCode = 1 }

Write-LogLine ('[task] launcher exit code={0}' -f $exitCode)
exit $exitCode

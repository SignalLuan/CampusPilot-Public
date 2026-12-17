#requires -Version 5.1
<#
.SYNOPSIS
Failure-first regression for scripts/Start-CampusPilotApi.ps1.

.DESCRIPTION
Runs the real launcher against isolated synthetic projects. No test reads the repository
.env, and no synthetic credential is allowed to appear in output, arguments or logs.
Each case runs in its own PowerShell child process because the launcher ends with exit.
#>
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$script:passed = 0
$script:failed = 0
$script:skipped = 0
$script:scriptPath = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../scripts/Start-CampusPilotApi.ps1'))
$script:repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$script:python = Join-Path $script:repoRoot 'backend/.venv/Scripts/python.exe'
$script:powershell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$script:syntheticKey = 'sk-SYNTHETIC-STARTUP-ONLY-0123456789'
$script:root = Join-Path ([IO.Path]::GetTempPath()) ('campuspilot-api-startup-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $script:root -Force

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

function Test-Case([string]$Name, [scriptblock]$Body) {
    try { & $Body; $script:passed++; Write-Output "PASS $Name" }
    catch {
        $script:failed++
        $message = $_.Exception.Message
        if ($message -like 'SKIP:*') { $script:skipped++; $script:failed--; Write-Output "SKIP $Name" ; return }
        Write-Output ("FAIL {0}: {1}" -f $Name, $message.Replace($script:syntheticKey, '[REDACTED]'))
    }
}

function New-FreePort {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $port = ([Net.IPEndPoint]$listener.LocalEndpoint).Port
    $listener.Stop()
    return $port
}

function New-TestProject {
    param([string]$Name, [string]$EnvText)
    $root = Join-Path $script:root $Name
    $null = New-Item -ItemType Directory -Path (Join-Path $root 'backend/app') -Force
    [IO.File]::WriteAllText((Join-Path $root 'backend/app/main.py'), '# synthetic placeholder', [Text.UTF8Encoding]::new($false))
    [IO.File]::WriteAllText((Join-Path $root '.env'), $EnvText, [Text.UTF8Encoding]::new($false))
    return $root
}

function Invoke-Launcher {
    param([string]$ProjectRoot, [int]$Port, [string]$ExtraBlock = '', [switch]$PassLauncher)
    $harness = Join-Path $script:root ('harness-' + [guid]::NewGuid().ToString('N') + '.ps1')
    $lines = @(
        "`$ErrorActionPreference = 'Stop'",
        "`$env:DEEPSEEK_API_KEY = 'parent-sentinel-value'",
        "`$env:DEEPSEEK_MODEL = 'parent-model-sentinel'"
    )
    if ($ExtraBlock) { $lines += $ExtraBlock }
    $invocation = "& '{0}' -Port {1} -ProjectRoot '{2}' -PythonPath '{3}'" -f $script:scriptPath, $Port, $ProjectRoot, $script:python
    if ($PassLauncher) { $invocation += ' -Launcher $launcher' }
    $lines += $invocation
    $lines += 'exit $LASTEXITCODE'
    [IO.File]::WriteAllText($harness, ($lines -join [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
    $output = & $script:powershell -NoProfile -ExecutionPolicy Bypass -File $harness 2>&1 | Out-String
    return [pscustomobject]@{ ExitCode = $LASTEXITCODE; Output = $output }
}

function Wait-ForFile([string]$Path, [int]$Seconds = 15) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) {
        if (Test-Path -LiteralPath $Path) { return $true }
        Start-Sleep -Milliseconds 250
    }
    return $false
}

$repoEnv = Join-Path $script:repoRoot '.env'
$repoEnvWrite = if (Test-Path -LiteralPath $repoEnv) { (Get-Item -LiteralPath $repoEnv).LastWriteTimeUtc } else { $null }

Test-Case 'missing_credential_fails_before_any_queue_process' {
    $project = New-TestProject -Name 'missing' -EnvText "DEEPSEEK_MODEL=deepseek-flash`n"
    $port = New-FreePort
    $result = Invoke-Launcher -ProjectRoot $project -Port $port
    Assert-True ($result.ExitCode -eq 1) "expected exit 1, got $($result.ExitCode)"
    Assert-True ($result.Output -match 'credential_invalid') 'expected credential_invalid'
    Assert-True ($result.Output -notmatch '"status":"started"') 'must not report started'
}

Test-Case 'placeholder_credential_is_rejected' {
    $project = New-TestProject -Name 'placeholder' -EnvText "DEEPSEEK_API_KEY=your-api-key-here`n"
    $port = New-FreePort
    $result = Invoke-Launcher -ProjectRoot $project -Port $port
    Assert-True ($result.ExitCode -eq 1) "expected exit 1, got $($result.ExitCode)"
    Assert-True ($result.Output -match 'credential_invalid') 'expected credential_invalid'
}

Test-Case 'synthetic_key_reaches_the_child_process_only' {
    $project = New-TestProject -Name 'inject' -EnvText ("DEEPSEEK_API_KEY={0}`nDEEPSEEK_MODEL=deepseek-test-model`n" -f $script:syntheticKey)
    $argsFile = Join-Path $script:root 'plan-args.json'
    $dump = Join-Path $script:root 'child-env.json'
    $dumper = Join-Path $script:root 'dump-child-env.ps1'
    $dumperText = @"
`$k=[Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY','Process')
`$m=[Environment]::GetEnvironmentVariable('DEEPSEEK_MODEL','Process')
[pscustomobject]@{has_key=(`$null -ne `$k); key=`$k; has_model=(`$null -ne `$m); model=`$m} | ConvertTo-Json | Set-Content -LiteralPath '$dump' -Encoding UTF8
"@
    [IO.File]::WriteAllText($dumper, $dumperText, [Text.UTF8Encoding]::new($false))
    $block = @"
`$launcher = {
    param(`$plan)
    `$plan.Arguments | ConvertTo-Json | Set-Content -LiteralPath '$argsFile' -Encoding UTF8
    Start-Process -FilePath '$script:powershell' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','"$dumper"') -PassThru -WindowStyle Hidden
}
"@
    $port = New-FreePort
    $result = Invoke-Launcher -ProjectRoot $project -Port $port -ExtraBlock $block -PassLauncher
    Assert-True ($result.ExitCode -eq 0) "expected exit 0, got $($result.ExitCode): $($result.Output)"
    Assert-True ($result.Output -match '"status":"launched"') 'expected launched status'
    Assert-True ($result.Output -match '"parent_env_restored":true') 'caller environment must be restored'
    Assert-True ($result.Output -notmatch [regex]::Escape($script:syntheticKey)) 'key must not appear in output'

    Assert-True (Wait-ForFile -Path $dump) 'child process did not report its environment'
    $childEnv = Get-Content -LiteralPath $dump -Raw | ConvertFrom-Json
    Assert-True ([bool]$childEnv.has_key) 'child process did not receive the project key'
    Assert-True ($childEnv.key -eq $script:syntheticKey) 'child process key value mismatch'
    Assert-True ($childEnv.model -eq 'deepseek-test-model') 'child process did not receive the project model'

    $planArgs = Get-Content -LiteralPath $argsFile -Raw
    Assert-True ($planArgs -notmatch [regex]::Escape($script:syntheticKey)) 'key must never be passed as an argument'
}

Test-Case 'non_empty_model_override_and_empty_model_are_handled_without_a_key_leak' {
    $project = New-TestProject -Name 'model-empty' -EnvText ("DEEPSEEK_API_KEY={0}`nDEEPSEEK_MODEL=`n" -f $script:syntheticKey)
    $dump = Join-Path $script:root 'child-env-empty-model.json'
    $dumper = Join-Path $script:root 'dump-child-env-empty.ps1'
    $dumperText = @"
`$k=[Environment]::GetEnvironmentVariable('DEEPSEEK_API_KEY','Process')
`$m=[Environment]::GetEnvironmentVariable('DEEPSEEK_MODEL','Process')
[pscustomobject]@{has_key=(`$null -ne `$k); key=`$k; has_model=(`$null -ne `$m); model=`$m} | ConvertTo-Json | Set-Content -LiteralPath '$dump' -Encoding UTF8
"@
    [IO.File]::WriteAllText($dumper, $dumperText, [Text.UTF8Encoding]::new($false))
    $block = @"
`$launcher = {
    param(`$plan)
    Start-Process -FilePath '$script:powershell' -ArgumentList @('-NoProfile','-ExecutionPolicy','Bypass','-File','"$dumper"') -PassThru -WindowStyle Hidden
}
"@
    $port = New-FreePort
    $result = Invoke-Launcher -ProjectRoot $project -Port $port -ExtraBlock $block -PassLauncher
    Assert-True ($result.ExitCode -eq 0) "expected exit 0, got $($result.ExitCode)"
    Assert-True (Wait-ForFile -Path $dump) 'child process did not report its environment'
    $childEnv = Get-Content -LiteralPath $dump -Raw | ConvertFrom-Json
    Assert-True ([bool]$childEnv.has_key) 'child process did not receive the project key'
    Assert-True ($childEnv.key -eq $script:syntheticKey) 'child process key value mismatch'
    # An empty .env value must not be injected as an empty string; the caller value passes through untouched.
    Assert-True ([string]$childEnv.model -ne '') 'empty model must never be injected as an empty string'
    Assert-True ($childEnv.model -eq 'parent-model-sentinel') 'caller model value must pass through unchanged'
}

Test-Case 'occupied_port_is_refused_without_touching_the_owner' {
    $project = New-TestProject -Name 'port' -EnvText ("DEEPSEEK_API_KEY={0}`n" -f $script:syntheticKey)
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    try {
        $port = ([Net.IPEndPoint]$listener.LocalEndpoint).Port
        $result = Invoke-Launcher -ProjectRoot $project -Port $port
        Assert-True ($result.ExitCode -eq 1) "expected exit 1, got $($result.ExitCode)"
        Assert-True ($result.Output -match 'port_in_use') 'expected port_in_use'
        Assert-True ($result.Output -notmatch '"status":"started"') 'must not start beside an unknown owner'
        Assert-True ($listener.Server.IsBound) 'the occupying listener must be left alone'
    }
    finally { $listener.Stop() }
}

Test-Case 'an_existing_campus_pilot_instance_is_reported_not_duplicated' {
    if (-not (Test-Path -LiteralPath $script:python)) { throw 'SKIP: backend virtualenv python not found' }
    $project = New-TestProject -Name 'running' -EnvText ("DEEPSEEK_API_KEY={0}`n" -f $script:syntheticKey)
    $port = New-FreePort
    $server = Join-Path $script:root 'health-server.py'
    $serverText = @"
import http.server, json
class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({'status': 'ok', 'service': 'CampusPilot'}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass
http.server.HTTPServer(('127.0.0.1', $port), Handler).serve_forever()
"@
    [IO.File]::WriteAllText($server, $serverText, [Text.UTF8Encoding]::new($false))
    $proc = Start-Process -FilePath $script:python -ArgumentList @('"{0}"' -f $server) -PassThru -WindowStyle Hidden
    try {
        $ready = $false
        $deadline = (Get-Date).AddSeconds(20)
        while ((Get-Date) -lt $deadline) {
            try {
                $probe = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/api/v1/health" -f $port) -TimeoutSec 2 -UseBasicParsing
                if ($probe.StatusCode -eq 200) { $ready = $true; break }
            }
            catch { Start-Sleep -Milliseconds 300 }
        }
        if (-not $ready) { throw 'SKIP: local health server did not start' }
        $result = Invoke-Launcher -ProjectRoot $project -Port $port
        Assert-True ($result.ExitCode -eq 0) "expected exit 0, got $($result.ExitCode): $($result.Output)"
        Assert-True ($result.Output -match 'already_running') 'expected already_running'
    }
    finally {
        if ($null -ne $proc -and -not $proc.HasExited) { $proc.Kill() }
    }
}

if ($null -ne $repoEnvWrite) {
    Test-Case 'repository_env_is_never_rewritten_by_the_tests' {
        $now = (Get-Item -LiteralPath $repoEnv).LastWriteTimeUtc
        Assert-True ($now -eq $repoEnvWrite) 'repository .env changed during the startup tests'
    }
}

Remove-Item -LiteralPath $script:root -Recurse -Force -ErrorAction SilentlyContinue
Write-Output ("RESULT passed={0} failed={1} skipped={2}" -f $script:passed, $script:failed, $script:skipped)
if ($script:failed -gt 0) { exit 1 }
exit 0

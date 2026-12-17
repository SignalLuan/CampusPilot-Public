#requires -Version 7.4
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$runner = Join-Path $PSScriptRoot '../scripts/Invoke-CampusPilotExtraction.ps1'
$fixtures = Join-Path $PSScriptRoot 'fixtures/runner'
$script:passed = 0
$script:failed = 0
$script:testRoot = Join-Path $fixtures ('.tmp-' + [guid]::NewGuid().ToString('N'))
$script:syntheticKey = 'sk-SYNTHETIC-ONLY-1234567890'

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) {
        $lastResult = Get-Variable -Name result -Scope 1 -ValueOnly -ErrorAction SilentlyContinue
        if ($null -ne $lastResult -and $lastResult.PSObject.Properties['error_code']) {
            $Message += (' [runner: {0}/{1}]' -f $lastResult.status, $lastResult.error_code)
        }
        throw $Message
    }
}

function Test-Case([string]$Name, [scriptblock]$Body) {
    try { & $Body; $script:passed++; Write-Output "PASS $Name" }
    catch {
        $script:failed++
        $safeMessage = $_.Exception.Message.Replace($script:syntheticKey, '[REDACTED]')
        Write-Output ("FAIL {0}: {1}" -f $Name, $safeMessage)
    }
}

function New-TestProject {
    $root = Join-Path $script:testRoot ([guid]::NewGuid().ToString('N'))
    foreach ($directory in @('scripts', 'contracts', 'prompts', 'data/samples/001_SYSU_1697')) {
        $null = New-Item -ItemType Directory -Path (Join-Path $root $directory) -Force
    }
    Copy-Item -LiteralPath $runner -Destination (Join-Path $root 'scripts/Invoke-CampusPilotExtraction.ps1')
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot '../scripts/CampusPilotCredentials.ps1') -Destination (Join-Path $root 'scripts/CampusPilotCredentials.ps1')
    Copy-Item -LiteralPath (Join-Path $fixtures 'validator.ps1') -Destination (Join-Path $root 'scripts/Test-CampusPilotExtraction.ps1')
    Copy-Item -LiteralPath (Join-Path $fixtures 'schema.json') -Destination (Join-Path $root 'contracts/opportunity-extraction.schema.json')
    Copy-Item -LiteralPath (Join-Path $fixtures 'system-prompt.txt') -Destination (Join-Path $root 'prompts/opportunity-extraction-v2.txt')
    $sample = Join-Path $root 'data/samples/001_SYSU_1697'
    Copy-Item -LiteralPath (Join-Path $fixtures 'source.txt') -Destination $sample
    Copy-Item -LiteralPath (Join-Path $fixtures 'source.html') -Destination $sample
    $hash = (Get-FileHash -LiteralPath (Join-Path $sample 'source.html') -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText((Join-Path $sample 'source_metadata.json'), (@{ source_url = 'https://example.edu/opportunity/001'; raw_sha256 = $hash } | ConvertTo-Json))
    [IO.File]::WriteAllText((Join-Path $sample 'expected.json'), '{"answer":"MUST_NOT_READ_REFERENCE"}')
    [IO.File]::WriteAllText((Join-Path $root '.gitignore'), "runtime_data/`n.env`n")
    $null = & git -C $root -c init.defaultBranch=main init --quiet 2>&1
    if ($LASTEXITCODE -ne 0) { throw 'Synthetic Git initialization failed.' }
    return $root
}

function Set-TestCredential([string]$Root, [string]$Text) {
    [IO.File]::WriteAllText((Join-Path $Root '.env'), $Text)
}

function Use-RealPublicContract([string]$Root) {
    $repo = Split-Path -Parent $PSScriptRoot
    foreach ($relative in @('.gitignore', 'contracts/opportunity-extraction.schema.json', 'prompts/opportunity-extraction-v2.txt', 'scripts/Test-CampusPilotExtraction.ps1')) {
        Copy-Item -LiteralPath (Join-Path $repo $relative) -Destination (Join-Path $Root $relative) -Force
    }
    foreach ($name in @('source.txt', 'source.html', 'source_metadata.json')) {
        Copy-Item -LiteralPath (Join-Path $repo ('data/samples/001_SYSU_1697/' + $name)) -Destination (Join-Path $Root ('data/samples/001_SYSU_1697/' + $name)) -Force
    }
}

function Read-RunFiles([string]$RunDirectory) {
    return (Get-ChildItem -LiteralPath $RunDirectory -File | ForEach-Object { [IO.File]::ReadAllText($_.FullName) }) -join "`n"
}

try {
    if (-not (Test-Path -LiteralPath $runner -PathType Leaf)) {
        Write-Output 'FAIL runner implementation is missing'
        exit 1
    }
    $null = New-Item -ItemType Directory -Path $script:testRoot
    . $runner
    # Replacing only the external transport guarantees all tests remain offline.
    function Invoke-CampusPilotHttpTransport {
        param([string]$Uri, [hashtable]$Headers, [string]$Body, [int]$TimeoutSec, [int]$MaximumRedirection)
        $script:callCount++
        $script:lastTransport = @{ Uri = $Uri; Body = $Body; TimeoutSec = $TimeoutSec; MaximumRedirection = $MaximumRedirection; HasExpectedAuth = $Headers.Authorization -ceq ('Bearer ' + $script:syntheticKey) }
        if ($script:transportMode -eq 'throw') { throw ('MOCK_SERVER_BODY ' + $script:syntheticKey) }
        if ($script:transportMode -eq 'http_error') { return @{ StatusCode = 401; Content = ('MOCK_SERVER_BODY ' + $script:syntheticKey) } }
        $title = if ($script:transportMode -eq 'invalid_output') { 'Needs manual review' } else { 'Synthetic opportunity' }
        $content = @{ title = $title } | ConvertTo-Json -Compress
        if ($script:transportMode -eq 'secret') { $content = @{ title = $script:syntheticKey } | ConvertTo-Json -Compress }
        if ($script:transportMode -eq 'escaped_secret') { $content = '{"title":"' + (($script:syntheticKey.ToCharArray() | ForEach-Object { '\u{0:x4}' -f [int]$_ }) -join '') + '"}' }
        if ($script:transportMode -eq 'bad_json') { $content = 'not JSON' }
        if ($script:transportMode -eq 'integrated') {
            $content = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'fixtures/extraction/valid-sysu.json'))
        }
        $finishReason = if ($script:transportMode -eq 'truncated') { 'length' } else { 'stop' }
        $raw = @{ id = 'synthetic-response'; model = 'deepseek-flash'; choices = @(@{ finish_reason = $finishReason; message = @{ role = 'assistant'; content = $content } }); usage = @{ prompt_tokens = 10; completion_tokens = 5; total_tokens = 15 } } | ConvertTo-Json -Depth 20 -Compress
        return @{ StatusCode = 200; Content = $raw }
    }

    Test-Case 'default prepares request without opening credentials or transport' {
        $root = New-TestProject
        Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
        $envLock = [IO.File]::Open((Join-Path $root '.env'), 'Open', 'ReadWrite', 'None')
        $answerLock = [IO.File]::Open((Join-Path $root 'data/samples/001_SYSU_1697/expected.json'), 'Open', 'ReadWrite', 'None')
        $script:callCount = 0; $script:transportMode = 'success'
        try { $result = Invoke-CampusPilotExtraction -ProjectRoot $root }
        finally { $envLock.Dispose(); $answerLock.Dispose() }
        Assert-True ($result.exit_code -eq 0 -and $result.status -eq 'prepared') 'Preparation must succeed without opening either locked file.'
        Assert-True ($script:callCount -eq 0) 'Default mode contacted transport.'
        $request = Get-Content -LiteralPath (Join-Path $result.run_directory 'request.json') -Raw | ConvertFrom-Json
        Assert-True ($request.messages.Count -eq 2 -and $request.messages[0].role -eq 'system' -and $request.messages[1].role -eq 'user') 'Wrong prompt roles.'
        Assert-True ($request.messages[0].content.Contains('"required":["title"]') -and -not $request.messages[0].content.Contains('{{SCHEMA_JSON}}')) 'Schema was not injected.'
        Assert-True ($request.messages[1].content.StartsWith("source_url: https://example.edu/opportunity/001`n<source_document>")) 'Wrong public user prompt.'
        Assert-True (-not (Read-RunFiles $result.run_directory).Contains('MUST_NOT_READ_REFERENCE')) 'Expected answers were copied into request.'
    }

    Test-Case 'live request is pinned bounded and preserves safe provenance' {
        $root = New-TestProject
        Set-TestCredential $root ([char]0xfeff + "  DEEPSEEK_API_KEY = '" + $script:syntheticKey + "'  `n")
        $script:callCount = 0; $script:transportMode = 'success'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 0 -and $result.status -eq 'validated') 'Mocked live extraction did not validate.'
        Assert-True ($script:callCount -eq 1 -and $script:lastTransport.HasExpectedAuth) 'Wrong number of calls or credential parsing.'
        Assert-True ($script:lastTransport.Uri -ceq 'https://api.deepseek.com/chat/completions' -and $script:lastTransport.MaximumRedirection -eq 0) 'Endpoint or redirect policy changed.'
        Assert-True ($script:lastTransport.TimeoutSec -gt 0 -and $script:lastTransport.TimeoutSec -le 180) 'Unbounded timeout.'
        $request = $script:lastTransport.Body | ConvertFrom-Json
        Assert-True ($request.model -eq 'deepseek-flash' -and $request.max_tokens -eq 8192 -and $request.thinking.type -eq 'disabled' -and $request.response_format.type -eq 'json_object' -and $request.stream -eq $false) 'Unsafe request options.'
        Assert-True ($null -eq $request.PSObject.Properties['tools']) 'Tools must not be sent.'
        $all = Read-RunFiles $result.run_directory
        Assert-True (-not $all.Contains($script:syntheticKey) -and -not $all.Contains('Authorization')) 'A persisted artifact contains credentials.'
        foreach ($name in @('request.json','raw_response.json','model_output.txt','model_output.json','run_metadata.json','validation_report.json')) {
            Assert-True (Test-Path -LiteralPath (Join-Path $result.run_directory $name)) "Missing $name."
        }
        $metadata = Get-Content -LiteralPath (Join-Path $result.run_directory 'run_metadata.json') -Raw | ConvertFrom-Json
        Assert-True ($metadata.usage.total_tokens -eq 15 -and $metadata.finish_reason -eq 'stop' -and $metadata.hashes.source_sha256.Length -eq 64 -and $metadata.duration_ms -ge 0) 'Missing provenance.'
    }

    Test-Case 'matching double quotes are parsed without preserving quotes' {
        $root = New-TestProject
        Set-TestCredential $root ('DEEPSEEK_API_KEY="' + $script:syntheticKey + '"')
        $script:callCount = 0; $script:transportMode = 'success'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 0 -and $script:lastTransport.HasExpectedAuth) 'Double-quoted value rejected or misread.'
    }

    Test-Case 'real CLI prepares current public contract without opening locked credentials' {
        $root = New-TestProject
        Use-RealPublicContract $root
        Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
        $envLock = [IO.File]::Open((Join-Path $root '.env'), 'Open', 'ReadWrite', 'None')
        $answerLock = [IO.File]::Open((Join-Path $root 'data/samples/001_SYSU_1697/expected.json'), 'Open', 'ReadWrite', 'None')
        try {
            $output = & (Join-Path $PSHOME 'pwsh') -NoProfile -File (Join-Path $root 'scripts/Invoke-CampusPilotExtraction.ps1') -PrepareOnly 2>&1
            $code = $LASTEXITCODE
        }
        finally { $envLock.Dispose(); $answerLock.Dispose() }
        $result = ($output -join "`n") | ConvertFrom-Json
        Assert-True ($code -eq 0 -and $result.status -eq 'prepared') 'Real CLI preparation failed.'
        $request = Get-Content -LiteralPath (Join-Path $result.run_directory 'request.json') -Raw | ConvertFrom-Json
        Assert-True ($request.messages[0].content.Contains('CampusPilot bounded opportunity extraction v2')) 'Real schema was not injected.'
    }

    Test-Case 'real public schema validator and prompt integrate with HTTP-only mocking' {
        $root = New-TestProject
        Use-RealPublicContract $root
        Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
        $script:callCount = 0; $script:transportMode = 'integrated'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 0 -and $result.status -eq 'validated' -and $script:callCount -eq 1) 'Real integrated contract did not validate.'
        $report = Get-Content -LiteralPath (Join-Path $result.run_directory 'validation_report.json') -Raw | ConvertFrom-Json
        Assert-True ($report.passed -and $report.schema_valid -and $report.evidence_checks.Count -gt 5) 'Real validation report was not retained.'
        $original = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'fixtures/extraction/valid-sysu.json'))
        $saved = [IO.File]::ReadAllText((Join-Path $result.run_directory 'model_output.json'))
        Assert-True ($saved -ceq $original) 'Raw JSON including timestamps was mutated.'
    }

    Test-Case 'duplicate keys reject before network including an empty first value' {
        foreach ($newline in @("`n", "`r`n")) {
            $root = New-TestProject
            Set-TestCredential $root ("DEEPSEEK_API_KEY=$newline" + 'DEEPSEEK_API_KEY=' + $script:syntheticKey)
            $script:callCount = 0
            $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
            Assert-True ($result.exit_code -eq 1 -and $result.error_code -eq 'credential_invalid' -and $script:callCount -eq 0) 'Duplicate settings were accepted.'
        }
    }

    Test-Case 'Windows CRLF credentials parse between unrelated settings' {
        $root = New-TestProject
        Set-TestCredential $root ("UNRELATED=public`r`nDEEPSEEK_API_KEY=" + $script:syntheticKey + "`r`n# comment`r`n")
        $script:callCount = 0; $script:transportMode = 'success'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 0 -and $script:callCount -eq 1 -and $script:lastTransport.HasExpectedAuth) 'CRLF setting was not parsed.'
    }

    Test-Case 'empty placeholder inline comment whitespace control and mismatched quotes reject' {
        foreach ($bad in @('', 'your_api_key_here', 'sk-your-key', '<secret>', 'abc # inline', 'ab cd', "abc`tdef", "abc$([char]1)def", "'unmatched", '""', 'abc"def', 'DEEPSEEK_API_KEY')) {
            $root = New-TestProject
            Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $bad)
            $script:callCount = 0
            $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
            Assert-True ($result.exit_code -eq 1 -and $result.error_code -eq 'credential_invalid' -and $script:callCount -eq 0) 'Unsafe setting was accepted.'
        }
    }

    Test-Case 'transport exception and HTTP body are suppressed without retries' {
        foreach ($mode in @('throw','http_error')) {
            $root = New-TestProject
            Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
            $script:callCount = 0; $script:transportMode = $mode
            $captured = @(Invoke-CampusPilotExtraction -ProjectRoot $root -Live *>&1)
            $result = $captured[-1]
            Assert-True ($result.exit_code -eq 1 -and $script:callCount -eq 1) 'Failure retried or returned wrong exit.'
            $visible = ($captured | ConvertTo-Json -Depth 15) + (Read-RunFiles $result.run_directory)
            Assert-True (-not $visible.Contains($script:syntheticKey) -and -not $visible.Contains('MOCK_SERVER_BODY')) 'Raw failure text leaked.'
            if ($mode -eq 'http_error') {
                $metadata = Get-Content -LiteralPath (Join-Path $result.run_directory 'run_metadata.json') -Raw | ConvertFrom-Json
                Assert-True ($metadata.http_status -eq 401) 'Numeric HTTP status was not preserved.'
            }
        }
    }

    Test-Case 'returned credentials including escaped JSON are never persisted' {
        foreach ($mode in @('secret','escaped_secret')) {
            $root = New-TestProject
            Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
            $script:callCount = 0; $script:transportMode = $mode
            $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
            Assert-True ($result.exit_code -eq 1 -and $result.error_code -eq 'sensitive_response_blocked') 'Sensitive response accepted.'
            Assert-True (-not (Test-Path -LiteralPath (Join-Path $result.run_directory 'raw_response.json')) -and -not (Test-Path -LiteralPath (Join-Path $result.run_directory 'model_output.txt'))) 'Sensitive response was saved.'
            Assert-True (-not (Read-RunFiles $result.run_directory).Contains($script:syntheticKey)) 'Key was persisted.'
        }
    }

    Test-Case 'validator failure preserves report and needs_review exit two' {
        $root = New-TestProject
        Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
        $script:callCount = 0; $script:transportMode = 'invalid_output'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 2 -and $result.status -eq 'needs_review') 'Invalid extraction was reported as success.'
        $report = Get-Content -LiteralPath (Join-Path $result.run_directory 'validation_report.json') -Raw | ConvertFrom-Json
        Assert-True ($report.passed -eq $false) 'Failure report missing.'
    }

    Test-Case 'missing validator is an operational failure with a retained review report' {
        $root = New-TestProject
        Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
        Remove-Item -LiteralPath (Join-Path $root 'scripts/Test-CampusPilotExtraction.ps1')
        $script:callCount = 0; $script:transportMode = 'success'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 1 -and $result.status -eq 'needs_review') 'Missing validator passed.'
        $report = Get-Content -LiteralPath (Join-Path $result.run_directory 'validation_report.json') -Raw | ConvertFrom-Json
        Assert-True ($report.passed -eq $false -and $report.manual_review_required -eq $true -and $report.errors -contains 'validator_unavailable') 'Missing validator review report was not retained.'
    }

    Test-Case 'validator exit two cannot be overridden by a contradictory success report' {
        $root = New-TestProject
        Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
        $validator = Join-Path $root 'scripts/Test-CampusPilotExtraction.ps1'
        [IO.File]::WriteAllText($validator, @'
param([string]$ExtractionPath, [string]$SourcePath, [string]$SchemaPath, [string]$ReportPath)
$report = '{"passed":true,"schema_valid":true,"evidence_checks":[],"errors":[]}'
[IO.File]::WriteAllText($ReportPath, $report)
$report
exit 2
'@)
        $script:callCount = 0; $script:transportMode = 'success'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
        Assert-True ($result.exit_code -eq 2 -and $result.status -eq 'needs_review') 'Contradictory validator status passed.'
        $report = Get-Content -LiteralPath (Join-Path $result.run_directory 'validation_report.json') -Raw | ConvertFrom-Json
        Assert-True ($report.passed -eq $false) 'Contradictory success was preserved as passed.'
    }

    Test-Case 'malformed or truncated output requires review' {
        foreach ($mode in @('bad_json','truncated')) {
            $root = New-TestProject
            Set-TestCredential $root ('DEEPSEEK_API_KEY=' + $script:syntheticKey)
            $script:callCount = 0; $script:transportMode = $mode
            $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live
            Assert-True ($result.exit_code -eq 2 -and $result.status -eq 'needs_review') 'Malformed or incomplete output passed.'
            Assert-True (Test-Path -LiteralPath (Join-Path $result.run_directory 'validation_report.json')) 'Missing review report.'
            $report = Get-Content -LiteralPath (Join-Path $result.run_directory 'validation_report.json') -Raw | ConvertFrom-Json
            Assert-True ($report.manual_review_required -eq $true) 'Review flag missing for incomplete output.'
        }
    }

    Test-Case 'sample traversal and mismatched archived HTML stop preflight' {
        $root = New-TestProject
        $script:callCount = 0
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -SampleDirectory (Join-Path $root 'docs')
        Assert-True ($result.exit_code -eq 1 -and $script:callCount -eq 0) 'Outside sample directory accepted.'
        Add-Content -LiteralPath (Join-Path $root 'data/samples/001_SYSU_1697/source.html') -Value 'tampered'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root
        Assert-True ($result.exit_code -eq 1 -and $script:callCount -eq 0) 'HTML hash mismatch accepted.'
    }

    Test-Case 'a linked runtime directory cannot redirect output outside the project' {
        $root = New-TestProject
        $script:linkedPath = Join-Path $root 'runtime_data'
        $null = New-Item -ItemType Directory -Path $script:linkedPath
        # Windows app sandbox forbids creating junctions. Mock only the OS attribute
        # query for this boundary; all containment logic and writes remain real.
        function Get-Item {
            param([string]$LiteralPath, [switch]$Force, [object]$ErrorAction)
            if ($LiteralPath -ceq $script:linkedPath) { return [pscustomobject]@{ Attributes = [IO.FileAttributes]::Directory -bor [IO.FileAttributes]::ReparsePoint } }
            Microsoft.PowerShell.Management\Get-Item -LiteralPath $LiteralPath -Force:$Force -ErrorAction Stop
        }
        try { $result = Invoke-CampusPilotExtraction -ProjectRoot $root }
        finally { Remove-Item -LiteralPath 'function:Get-Item' }
        Assert-True ($result.exit_code -eq 1 -and $result.error_code -eq 'path_not_allowed' -and @(Get-ChildItem -LiteralPath $script:linkedPath -Force).Count -eq 0) 'Output followed a junction.'
    }

    Test-Case 'missing ignore protection and conflicting switches fail closed' {
        $root = New-TestProject
        [IO.File]::WriteAllText((Join-Path $root '.gitignore'), '')
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root
        Assert-True ($result.exit_code -eq 1) 'Unignored output directory accepted.'
        $result = Invoke-CampusPilotExtraction -ProjectRoot $root -Live -PrepareOnly
        Assert-True ($result.exit_code -eq 1) 'Conflicting modes accepted.'
    }

    Test-Case 'runtime negation still rejects an output directory that could become tracked' {
        foreach ($pattern in @('!runtime_data/', '!r*/', '!*/', '!**/')) {
            $root = New-TestProject
            [IO.File]::WriteAllText((Join-Path $root '.gitignore'), ("runtime_data/`n" + $pattern + "`n"))
            $result = Invoke-CampusPilotExtraction -ProjectRoot $root
            Assert-True ($result.exit_code -eq 1 -and $result.error_code -eq 'output_not_ignored') 'Runtime was re-included by a negation rule.'
            Assert-True (-not (Test-Path -LiteralPath (Join-Path $root 'runtime_data'))) 'Unignored runtime directory was created.'
        }
    }
}
finally {
    # This harness only owns its freshly created, absolute temporary tree.
    $resolvedTemp = [IO.Path]::GetFullPath($fixtures).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
    $resolvedTest = [IO.Path]::GetFullPath($script:testRoot)
    if ($resolvedTest.StartsWith($resolvedTemp, [StringComparison]::OrdinalIgnoreCase) -and (Split-Path -Leaf $resolvedTest).StartsWith('.tmp-') -and (Test-Path -LiteralPath $resolvedTest)) {
        for ($attempt = 0; $attempt -lt 10; $attempt++) {
            try { Remove-Item -LiteralPath $resolvedTest -Recurse -Force -ErrorAction Stop; break }
            catch {
                if ($attempt -eq 9) { throw 'Synthetic test tree cleanup failed.' }
                Start-Sleep -Milliseconds 200
            }
        }
    }
}
Write-Output ("Runner tests: {0} passed, {1} failed." -f $script:passed, $script:failed)
if ($script:failed -gt 0) { exit 1 }
exit 0

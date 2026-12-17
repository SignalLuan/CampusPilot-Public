#requires -Version 7.4
<#
.SYNOPSIS
Prepare a public-sample extraction; use -Live explicitly for one DeepSeek request.
.DESCRIPTION
Requires PowerShell 7.4+. Default and -PrepareOnly never open .env or contact HTTP.
The command emits one safe JSON summary and exits 0 (prepared/validated),
1 (preflight/API/operational failure), or 2 (output requires review).
Dot-sourcing defines functions only and never exits the importing host.
#>
[CmdletBinding()]
param(
    [string]$SampleDirectory,
    [switch]$Live,
    [switch]$PrepareOnly
)

# The credential/path readers live in one shared file so the API launcher can reuse them
# without a second parser or a PowerShell 7-only #requires gate.
. (Join-Path $PSScriptRoot 'CampusPilotCredentials.ps1')

function Read-CampusPilotPublicText {
    param([string]$Path, [int]$MaximumBytes = 1048576)
    Assert-CampusPilotRegularPath -Path $Path
    $item = Get-Item -LiteralPath $Path -Force -ErrorAction Stop
    if ($item.PSIsContainer -or $item.Length -gt $MaximumBytes) { throw 'public_input_invalid' }
    return [IO.File]::ReadAllText($item.FullName, [Text.UTF8Encoding]::new($false, $true))
}

function Assert-CampusPilotSafeText {
    param([AllowEmptyString()][string]$Text, [AllowNull()][string]$Secret)
    # Reject likely credentials even in prepare mode, which deliberately cannot read .env.
    if ($Text -match '(?i)\bsk-[a-z0-9_-]{16,}' -or
        $Text -match '(?i)DEEPSEEK_API_KEY\s*=' -or
        $Text -match '(?i)Authorization\s*[:=]\s*Bearer\s+') {
        throw 'sensitive_response_blocked'
    }
    if (-not [string]::IsNullOrEmpty($Secret)) {
        $variants = @(
            $Secret,
            [uri]::EscapeDataString($Secret),
            [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Secret)),
            (($Secret.ToCharArray() | ForEach-Object { '\u{0:x4}' -f [int]$_ }) -join '')
        )
        foreach ($variant in $variants) {
            if ($Text.IndexOf($variant, [StringComparison]::OrdinalIgnoreCase) -ge 0) { throw 'sensitive_response_blocked' }
        }
    }
}

function Assert-CampusPilotSafeJsonValue {
    param([AllowNull()][object]$Value, [AllowNull()][string]$Secret, [int]$Depth = 0)
    if ($Depth -gt 100) { throw 'response_invalid' }
    if ($null -eq $Value) { return }
    if ($Value -is [string]) {
        Assert-CampusPilotSafeText -Text $Value -Secret $Secret
    }
    elseif ($Value -is [Collections.IDictionary]) {
        foreach ($key in $Value.Keys) {
            Assert-CampusPilotSafeText -Text ([string]$key) -Secret $Secret
            Assert-CampusPilotSafeJsonValue -Value $Value[$key] -Secret $Secret -Depth ($Depth + 1)
        }
    }
    elseif ($Value -is [Collections.IEnumerable]) {
        foreach ($entry in $Value) { Assert-CampusPilotSafeJsonValue -Value $entry -Secret $Secret -Depth ($Depth + 1) }
    }
}

function Invoke-CampusPilotHttpTransport {
    param([string]$Uri, [hashtable]$Headers, [string]$Body, [int]$TimeoutSec, [int]$MaximumRedirection)
    # This is the only network boundary. No redirects, retries, tools or endpoint overrides.
    if ($Uri -cne 'https://api.deepseek.com/chat/completions' -or $MaximumRedirection -ne 0 -or $TimeoutSec -gt 180 -or $TimeoutSec -lt 1) {
        throw 'transport_policy_invalid'
    }
    $ProgressPreference = 'SilentlyContinue'
    Invoke-WebRequest -Uri $Uri -Method Post -Headers $Headers -Body $Body `
        -ContentType 'application/json; charset=utf-8' -TimeoutSec $TimeoutSec `
        -MaximumRedirection 0 -MaximumRetryCount 0 -SkipHttpErrorCheck `
        -ErrorAction Stop -Verbose:$false -Debug:$false
}

function Write-CampusPilotSafeArtifact {
    param([string]$RunDirectory, [string]$Name, [string]$Text, [AllowNull()][string]$Secret)
    if ($Name -notmatch '^[a-z_]+\.(json|txt)$') { throw 'path_not_allowed' }
    Assert-CampusPilotRegularPath -Path $RunDirectory
    Assert-CampusPilotSafeText -Text $Text -Secret $Secret
    $path = Join-Path $RunDirectory $Name
    Assert-CampusPilotRegularPath -Path $path
    [IO.File]::WriteAllText($path, $Text, [Text.UTF8Encoding]::new($false))
}

function Assert-CampusPilotOutputIgnored {
    param([string]$ProjectRoot, [string]$RunDirectory)
    $paths = @('request.json', 'raw_response.json', 'model_output.txt', 'model_output.json', 'validation_report.json', 'run_metadata.json') |
        ForEach-Object { Join-Path $RunDirectory $_ }
    $process = [Diagnostics.Process]::new()
    try {
        $git = Get-Command git -CommandType Application -ErrorAction Stop | Select-Object -First 1
        $start = [Diagnostics.ProcessStartInfo]::new($git.Source)
        $start.UseShellExecute = $false
        $start.CreateNoWindow = $true
        $start.RedirectStandardInput = $true
        $start.RedirectStandardOutput = $true
        $start.RedirectStandardError = $true
        $start.StandardInputEncoding = [Text.UTF8Encoding]::new($false)
        $start.StandardOutputEncoding = [Text.UTF8Encoding]::new($false)
        $start.Environment['GIT_CONFIG_NOSYSTEM'] = '1'
        $start.Environment['GIT_CONFIG_GLOBAL'] = $(if ($IsWindows) { 'NUL' } else { '/dev/null' })
        $start.Environment['GIT_OPTIONAL_LOCKS'] = '0'
        $start.Environment['GIT_TERMINAL_PROMPT'] = '0'
        foreach ($argument in @('-C', $ProjectRoot, 'check-ignore', '--no-index', '-z', '--stdin')) { $start.ArgumentList.Add($argument) }
        $process.StartInfo = $start
        $null = $process.Start()
        $outputTask = $process.StandardOutput.ReadToEndAsync()
        $errorTask = $process.StandardError.ReadToEndAsync()
        $process.StandardInput.Write(($paths -join [char]0) + [char]0)
        $process.StandardInput.Close()
        if (-not $process.WaitForExit(15000)) { $process.Kill($true); throw 'output_not_ignored' }
        $output = $outputTask.GetAwaiter().GetResult()
        $null = $errorTask.GetAwaiter().GetResult()
        $ignored = @($output.Split([char]0, [StringSplitOptions]::RemoveEmptyEntries))
        if ($process.ExitCode -ne 0 -or $ignored.Count -ne $paths.Count) { throw 'output_not_ignored' }
        foreach ($path in $paths) { if ($path -cnotin $ignored) { throw 'output_not_ignored' } }
    }
    catch { throw 'output_not_ignored' }
    finally { $process.Dispose() }
}

function Invoke-CampusPilotExtraction {
    [CmdletBinding()]
    param(
        [string]$SampleDirectory,
        [switch]$Live,
        [switch]$PrepareOnly,
        # Internal function seam for isolated synthetic projects in the test harness.
        # The script command does not expose a project root or credential-path override.
        [string]$ProjectRoot = ([IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..')))
    )
    $ErrorActionPreference = 'Stop'
    $VerbosePreference = 'SilentlyContinue'
    $DebugPreference = 'SilentlyContinue'
    $timer = [Diagnostics.Stopwatch]::StartNew()
    $runDirectory = $null
    $apiKey = $null
    $metadata = $null
    $exitCode = 1
    $status = 'failed'
    $errorCode = 'operation_failed'
    try {
        if ($Live -and $PrepareOnly) { throw 'mode_invalid' }
        $root = [IO.Path]::GetFullPath($ProjectRoot)
        if ($root.StartsWith('\\')) { throw 'path_not_allowed' }
        Assert-CampusPilotRegularPath -Path $root
        $samplesRoot = [IO.Path]::GetFullPath((Join-Path $root 'data/samples'))
        if ([string]::IsNullOrWhiteSpace($SampleDirectory)) {
            $SampleDirectory = Join-Path $samplesRoot '001_SYSU_1697'
        }
        $sample = [IO.Path]::GetFullPath($SampleDirectory)
        $slug = [IO.Path]::GetFileName($sample.TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar))
        if (-not [string]::Equals([IO.Path]::GetDirectoryName($sample), $samplesRoot, [StringComparison]::OrdinalIgnoreCase) -or
            $slug -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$') { throw 'path_not_allowed' }
        Assert-CampusPilotRegularPath -Path $sample
        $sourcePath = Join-Path $sample 'source.txt'
        $sourceMetadataPath = Join-Path $sample 'source_metadata.json'
        $htmlPath = Join-Path $sample 'source.html'
        $schemaPath = Join-Path $root 'contracts/opportunity-extraction.schema.json'
        $promptPath = Join-Path $root 'prompts/opportunity-extraction-v2.txt'
        $source = Read-CampusPilotPublicText -Path $sourcePath
        $sourceMetadataText = Read-CampusPilotPublicText -Path $sourceMetadataPath -MaximumBytes 65536
        $sourceMetadata = ConvertFrom-Json -InputObject $sourceMetadataText -AsHashtable -Depth 100
        if ([string]::IsNullOrWhiteSpace($source) -or -not $sourceMetadata.Contains('source_url')) { throw 'public_input_invalid' }
        $sourceUrl = [uri]$sourceMetadata.source_url
        if (-not $sourceUrl.IsAbsoluteUri -or $sourceUrl.Scheme -cne 'https' -or $sourceUrl.UserInfo -or
            [string]$sourceMetadata.source_url -match '[\s\x00-\x1f<>]') { throw 'public_input_invalid' }
        $htmlHash = $null
        if (Test-Path -LiteralPath $htmlPath) {
            Assert-CampusPilotRegularPath -Path $htmlPath
            if (-not $sourceMetadata.Contains('raw_sha256') -or [string]$sourceMetadata.raw_sha256 -notmatch '^[a-fA-F0-9]{64}$') { throw 'source_hash_invalid' }
            $htmlHash = (Get-FileHash -LiteralPath $htmlPath -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($htmlHash -cne ([string]$sourceMetadata.raw_sha256).ToLowerInvariant()) { throw 'source_hash_invalid' }
        }
        $schemaText = Read-CampusPilotPublicText -Path $schemaPath -MaximumBytes 262144
        $null = ConvertFrom-Json -InputObject $schemaText -AsHashtable -Depth 100
        $promptText = Read-CampusPilotPublicText -Path $promptPath -MaximumBytes 262144
        if (-not $promptText.Contains('{{SCHEMA_JSON}}')) { throw 'prompt_invalid' }
        $request = [ordered]@{
            model = 'deepseek-flash'
            messages = @(
                [ordered]@{ role = 'system'; content = $promptText.Replace('{{SCHEMA_JSON}}', $schemaText) },
                [ordered]@{ role = 'user'; content = "source_url: $($sourceMetadata.source_url)`n<source_document>$source</source_document>" }
            )
            thinking = @{ type = 'disabled' }
            response_format = @{ type = 'json_object' }
            stream = $false
            max_tokens = 8192
        }
        $body = $request | ConvertTo-Json -Depth 100
        Assert-CampusPilotSafeText -Text $body -Secret $null
        if ($Live) {
            $apiKey = Get-CampusPilotLocalApiKey -ProjectRoot $root
            Assert-CampusPilotSafeText -Text $body -Secret $apiKey
        }
        $runtimeRoot = [IO.Path]::GetFullPath((Join-Path $root 'runtime_data'))
        $runDirectory = [IO.Path]::GetFullPath((Join-Path $runtimeRoot ("deepseek/{0}/{1}-{2}" -f $slug, [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ'), [guid]::NewGuid().ToString('N'))))
        $runtimePrefix = $runtimeRoot.TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar
        if (-not $runDirectory.StartsWith($runtimePrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'path_not_allowed' }
        Assert-CampusPilotRegularPath -Path $runDirectory
        # Ask Git about every prospective artifact, including local/nested exceptions.
        Assert-CampusPilotOutputIgnored -ProjectRoot $root -RunDirectory $runDirectory
        $null = New-Item -ItemType Directory -Path $runDirectory -ErrorAction Stop
        Assert-CampusPilotRegularPath -Path $runDirectory
        $metadata = [ordered]@{
            runner_version = 2
            sample = $slug
            model = 'deepseek-flash'
            endpoint = 'https://api.deepseek.com/chat/completions'
            started_at = [DateTime]::UtcNow.ToString('o')
            completed_at = $null
            duration_ms = 0
            mode = $(if ($Live) { 'live' } else { 'prepare' })
            status = 'prepared'
            request_count = 0
            http_status = $null
            usage = $null
            finish_reason = $null
            error_code = $null
            hashes = [ordered]@{
                source_sha256 = (Get-FileHash -LiteralPath $sourcePath -Algorithm SHA256).Hash.ToLowerInvariant()
                source_metadata_sha256 = (Get-FileHash -LiteralPath $sourceMetadataPath -Algorithm SHA256).Hash.ToLowerInvariant()
                source_html_sha256 = $htmlHash
                schema_sha256 = (Get-FileHash -LiteralPath $schemaPath -Algorithm SHA256).Hash.ToLowerInvariant()
                prompt_sha256 = (Get-FileHash -LiteralPath $promptPath -Algorithm SHA256).Hash.ToLowerInvariant()
                request_sha256 = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData([Text.Encoding]::UTF8.GetBytes($body))).ToLowerInvariant()
            }
        }
        Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'request.json' -Text $body -Secret $apiKey
        if (-not $Live) {
            $exitCode = 0; $status = 'prepared'; $errorCode = $null
        }
        else {
            $metadata.request_count = 1
            try {
                $response = Invoke-CampusPilotHttpTransport -Uri 'https://api.deepseek.com/chat/completions' `
                    -Headers @{ Authorization = 'Bearer ' + $apiKey } -Body $body -TimeoutSec 180 -MaximumRedirection 0
            }
            catch { throw 'transport_failed' }
            $httpStatus = [int]$response.StatusCode
            $metadata.http_status = $httpStatus
            if ($httpStatus -lt 200 -or $httpStatus -ge 300) { throw 'http_failed' }
            $rawResponse = [string]$response.Content
            if ($rawResponse.Length -gt 2097152) { throw 'response_invalid' }
            Assert-CampusPilotSafeText -Text $rawResponse -Secret $apiKey
            try { $envelope = ConvertFrom-Json -InputObject $rawResponse -AsHashtable -Depth 100 }
            catch { throw 'response_invalid' }
            Assert-CampusPilotSafeJsonValue -Value $envelope -Secret $apiKey
            if ($envelope -isnot [Collections.IDictionary] -or -not $envelope.Contains('choices') -or
                @($envelope.choices).Count -ne 1 -or -not $envelope.choices[0].Contains('message') -or
                -not $envelope.choices[0].message.Contains('content') -or $envelope.choices[0].message.content -isnot [string]) { throw 'response_invalid' }
            $content = $envelope.choices[0].message.content
            Assert-CampusPilotSafeText -Text $content -Secret $apiKey
            $isJson = Test-Json -Json $content -ErrorAction SilentlyContinue
            if ($isJson) {
                $outputValue = ConvertFrom-Json -InputObject $content -AsHashtable -Depth 100
                Assert-CampusPilotSafeJsonValue -Value $outputValue -Secret $apiKey
            }
            if ($envelope.Contains('usage')) { $metadata.usage = $envelope.usage }
            if ($envelope.Contains('model')) { $metadata.model = $envelope.model }
            if ($envelope.choices[0].Contains('finish_reason')) { $metadata.finish_reason = $envelope.choices[0].finish_reason }
            # All raw and decoded content is screened before any response artifact is saved.
            Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'raw_response.json' -Text $rawResponse -Secret $apiKey
            Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'model_output.txt' -Text $content -Secret $apiKey
            $reportPath = Join-Path $runDirectory 'validation_report.json'
            if (-not $isJson) {
                $report = [ordered]@{ passed = $false; schema_valid = $false; manual_review_required = $true; evidence_checks = @(); errors = @('invalid_json') }
            }
            else {
                Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'model_output.json' -Text $content -Secret $apiKey
                $validator = Join-Path $root 'scripts/Test-CampusPilotExtraction.ps1'
                Assert-CampusPilotRegularPath -Path $validator
                if (-not (Test-Path -LiteralPath $validator -PathType Leaf)) { throw 'validator_unavailable' }
                try {
                    # A script's `exit` updates global LASTEXITCODE; a local reset masks it.
                    # Preserve the importing host's state and capture the actual child status.
                    $previousExitVariable = Get-Variable -Name LASTEXITCODE -Scope Global -ErrorAction SilentlyContinue
                    $hadExitVariable = $null -ne $previousExitVariable
                    $previousExitValue = if ($hadExitVariable) { $previousExitVariable.Value } else { $null }
                    try {
                        $global:LASTEXITCODE = 0
                        $validatorOutput = @(& $validator -ExtractionPath (Join-Path $runDirectory 'model_output.json') `
                            -SourcePath $sourcePath -SchemaPath $schemaPath -ReportPath $reportPath *>&1)
                        $validatorExit = $global:LASTEXITCODE
                    }
                    finally {
                        if ($hadExitVariable) { $global:LASTEXITCODE = $previousExitValue }
                        else { Remove-Variable -Name LASTEXITCODE -Scope Global -ErrorAction SilentlyContinue }
                    }
                    $reportText = Read-CampusPilotPublicText -Path $reportPath -MaximumBytes 1048576
                    Assert-CampusPilotSafeText -Text $reportText -Secret $apiKey
                    $report = ConvertFrom-Json -InputObject $reportText -AsHashtable -Depth 100
                    Assert-CampusPilotSafeJsonValue -Value $report -Secret $apiKey
                    if ($validatorExit -notin @(0, 2) -or -not $report.Contains('passed') -or $report.passed -isnot [bool]) { throw 'validator_failed' }
                    if ($validatorExit -eq 2) {
                        $report.passed = $false
                        $report.manual_review_required = $true
                        $report.errors = @($report.errors) + @('validator_exit_two')
                    }
                }
                catch { throw 'validator_failed' }
            }
            if ($metadata.finish_reason -cne 'stop') {
                $report.passed = $false
                $report.manual_review_required = $true
                $report.errors = @($report.errors) + @('finish_reason_not_stop')
            }
            Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'validation_report.json' -Text ($report | ConvertTo-Json -Depth 100) -Secret $apiKey
            if ($report.passed) { $exitCode = 0; $status = 'validated'; $errorCode = $null }
            else { $exitCode = 2; $status = 'needs_review'; $errorCode = 'output_validation_failed' }
        }
    }
    catch {
        # Only known internal codes leave this scope. Never print exception text or an HTTP body.
        $allowed = @('mode_invalid', 'path_not_allowed', 'public_input_invalid', 'source_hash_invalid', 'prompt_invalid', 'output_not_ignored', 'credential_invalid', 'sensitive_response_blocked', 'transport_failed', 'http_failed', 'response_invalid', 'validator_unavailable', 'validator_failed')
        $candidate = $_.Exception.Message
        $errorCode = if ($candidate -cin $allowed) { $candidate } else { 'operation_failed' }
        $exitCode = 1
        $status = if ($errorCode -in @('validator_unavailable', 'validator_failed')) { 'needs_review' } else { 'failed' }
        if ($null -ne $metadata -and $status -eq 'needs_review') {
            $fallbackReport = [ordered]@{ passed = $false; schema_valid = $false; manual_review_required = $true; evidence_checks = @(); errors = @($errorCode) }
            try {
                Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'validation_report.json' -Text ($fallbackReport | ConvertTo-Json -Depth 100) -Secret $apiKey
            }
            catch { $exitCode = 1; $status = 'failed'; $errorCode = 'artifact_write_failed' }
        }
    }
    finally {
        $timer.Stop()
        if ($null -ne $metadata) {
            $metadata.status = $status
            $metadata.error_code = $errorCode
            $metadata.completed_at = [DateTime]::UtcNow.ToString('o')
            $metadata.duration_ms = $timer.ElapsedMilliseconds
            try { Write-CampusPilotSafeArtifact -RunDirectory $runDirectory -Name 'run_metadata.json' -Text ($metadata | ConvertTo-Json -Depth 100) -Secret $apiKey }
            catch { $exitCode = 1; $status = 'failed'; $errorCode = 'artifact_write_failed' }
        }
        $apiKey = $null
        $response = $null
        $rawResponse = $null
        $content = $null
        $validatorOutput = $null
    }
    return [pscustomobject][ordered]@{ exit_code = $exitCode; status = $status; run_directory = $runDirectory; error_code = $errorCode }
}

if ($MyInvocation.InvocationName -ne '.') {
    $result = Invoke-CampusPilotExtraction -SampleDirectory $SampleDirectory -Live:$Live -PrepareOnly:$PrepareOnly
    $result | ConvertTo-Json -Compress
    exit $result.exit_code
}

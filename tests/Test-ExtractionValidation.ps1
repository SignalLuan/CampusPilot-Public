#requires -Version 7.4
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot
$validator = Join-Path $repoRoot 'scripts/Test-CampusPilotExtraction.ps1'
$fixtureRoot = Join-Path $PSScriptRoot 'fixtures/extraction'
$publicSource = Join-Path $repoRoot 'data/samples/001_SYSU_1697/source.txt'
$failures = [System.Collections.Generic.List[string]]::new()
$testCount = 0
$testRoot = Join-Path ([System.IO.Path]::GetTempPath()) ('campuspilot-extraction-tests-' + [guid]::NewGuid().ToString('N'))
[void](New-Item -ItemType Directory -Path $testRoot)

function Assert-True([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw $Message }
}

function Invoke-Validation([object]$Document, [string]$SourcePath = $publicSource, [string]$SchemaPath = '') {
    $casePath = Join-Path $testRoot ([guid]::NewGuid().ToString('N') + '.json')
    $reportPath = $casePath + '.report.json'
    $Document | ConvertTo-Json -Depth 50 | Set-Content -LiteralPath $casePath -Encoding utf8NoBOM
    $arguments = @('-NoProfile', '-File', $validator, '-ExtractionPath', $casePath, '-SourcePath', $SourcePath, '-ReportPath', $reportPath)
    if ($SchemaPath) { $arguments += @('-SchemaPath', $SchemaPath) }
    $output = & (Join-Path $PSHOME 'pwsh') @arguments 2>&1
    $code = $LASTEXITCODE
    $joined = $output -join "`n"
    $report = $joined | ConvertFrom-Json -AsHashtable
    Assert-True (Test-Path -LiteralPath $reportPath) 'optional report file was not written'
    Assert-True ((Get-Content -LiteralPath $reportPath -Raw).Trim() -eq $joined.Trim()) 'stdout and report file differ'
    return @{ exit_code = $code; report = $report }
}

function Read-Fixture([string]$Name) {
    $text = Get-Content -LiteralPath (Join-Path $fixtureRoot $Name) -Raw
    # Avoid PowerShell's implicit timestamp conversion in the test input builder.
    if ((Get-Command ConvertFrom-Json).Parameters.ContainsKey('DateKind')) { return $text | ConvertFrom-Json -AsHashtable -DateKind String }
    $json = [System.Text.Json.JsonDocument]::Parse($text)
    function Convert-FixtureElement([System.Text.Json.JsonElement]$Element) {
        switch ($Element.ValueKind.ToString()) {
            'Object' { $value = [ordered]@{}; foreach ($p in $Element.EnumerateObject()) { $value[$p.Name] = Convert-FixtureElement $p.Value }; return $value }
            'Array' { $value = [Collections.Generic.List[object]]::new(); foreach ($i in $Element.EnumerateArray()) { $value.Add((Convert-FixtureElement $i)) }; return ,@($value.ToArray()) }
            'String' { return $Element.GetString() }
            'Number' { return $Element.GetDouble() }
            'True' { return $true }
            'False' { return $false }
            'Null' { return $null }
        }
    }
    try { return Convert-FixtureElement $json.RootElement } finally { $json.Dispose() }
}

function Run-Test([string]$Name, [scriptblock]$Body) {
    $script:testCount++
    try { & $Body; Write-Output "PASS $Name" }
    catch { $script:failures.Add($Name + ': ' + $_.Exception.Message); Write-Output "FAIL $Name`: $($_.Exception.Message)" }
}

try {
    Run-Test 'report write failure cannot leave core mechanical success true' {
        $output=& (Join-Path $PSHOME 'pwsh') -NoProfile -File $validator -ExtractionPath (Join-Path $fixtureRoot 'valid-sysu.json') -SourcePath $publicSource -ReportPath $testRoot
        $code=$LASTEXITCODE;$report=($output -join "`n") | ConvertFrom-Json -AsHashtable
        Assert-True ($code -eq 1 -and -not $report.core_validation.mechanical_passed) 'operational report failure must block core success'
    }
    Run-Test 'unsupported half and quarter hours cannot validate a fabricated whole hour' {
        foreach ($clock in @('下午3点半','下午3点一刻')) {
            $document=Read-Fixture 'synthetic-unknown.json';$document.title=$null
            $raw="活动于北京时间2025年1月24日$clock 举行。"
            $path=Join-Path $testRoot 'half-hour.txt';Set-Content -LiteralPath $path -Value $raw -NoNewline -Encoding utf8NoBOM
            $document.event_period=@{start_date='2025-01-24';end_date=$null;start_at='2025-01-24T15:00:00+08:00';end_at=$null;timezone='Asia/Shanghai';timezone_basis='source_explicit';evidence=@(@{excerpt=$raw})}
            $result=Invoke-Validation $document $path
            Assert-True ($result.exit_code -eq 2) 'partial Chinese clock match must not invent zero minutes'
        }
    }
    Run-Test 'auxiliary expiry errors remain detail findings while an unknown application cutoff stays unknown' {
        $document=Read-Fixture 'synthetic-unknown.json';$document.title=$null
        $raw='群码10月2日前有效。'
        $path=Join-Path $testRoot 'auxiliary.txt';Set-Content -LiteralPath $path -Value $raw -NoNewline -Encoding utf8NoBOM
        $document.deadlines=@(@{kind='other';raw_text=$raw;date='2025-10-02';normalized_at=$null;timezone=$null;timezone_basis='unknown';applies_to='群码有效期';evidence=@(@{excerpt=$raw})})
        $result=Invoke-Validation $document $path
        Assert-True ($result.exit_code -eq 2) 'unfounded expiry year must still fail strict validation'
        Assert-True $result.report.core_validation.mechanical_passed 'auxiliary expiry must not be treated as application cutoff'
        Assert-True ('application_deadline' -in $result.report.core_validation.unknown_fields) 'unknown cutoff must not be hidden by an auxiliary date'
    }
    Run-Test 'CRLF and LF match without deleting paragraph boundaries' {
        $document = Read-Fixture 'synthetic-unknown.json'
        $document.title = $null
        $path = Join-Path $testRoot 'crlf.txt'
        [IO.File]::WriteAllText($path,"第一段公开句子。`r`n`r`n第二段公开句子。",[Text.UTF8Encoding]::new($false))
        $document.application.evidence = @(@{excerpt="第一段公开句子。`n`n第二段公开句子。"})
        $result = Invoke-Validation $document $path
        Assert-True ($result.exit_code -eq 0) 'newline encoding must not reject a continuous quotation'
        $document.application.evidence = @(@{excerpt='第一段公开句子。 第二段公开句子。'})
        $result = Invoke-Validation $document $path
        Assert-True ($result.exit_code -eq 2) 'paragraph joining must remain rejected'
    }
    Run-Test 'same-year omitted-year range and Chinese hour preserve supported times' {
        $document = Read-Fixture 'synthetic-unknown.json'
        $document.title = $null
        $path = Join-Path $testRoot 'clock.txt'
        $raw='活动于北京时间2025年1月24日上午6点至1月28日上午9点举行。'
        Set-Content -LiteralPath $path -Value $raw -NoNewline -Encoding utf8NoBOM
        $document.event_period=@{start_date='2025-01-24';end_date='2025-01-28';start_at='2025-01-24T06:00:00+08:00';end_at='2025-01-28T09:00:00+08:00';timezone='Asia/Shanghai';timezone_basis='source_explicit';evidence=@(@{excerpt=$raw})}
        $result = Invoke-Validation $document $path
        Assert-True ($result.exit_code -eq 0) 'explicit hour and same-year range must be recognized'
        $document.event_period.end_at='2025-01-28T09:01:00+08:00'
        $result = Invoke-Validation $document $path
        Assert-True ($result.exit_code -eq 2) 'an unsupported minute must be rejected'
    }
    Run-Test 'detail errors do not masquerade as core errors or complete coverage' {
        $document = Read-Fixture 'synthetic-unknown.json'
        $document.required_materials=@(@{name='表格';raw_requirement='错误要求';count=$null;signature=$null;certification=$null;accepted_examples=@();mandatory_for_all_applicants=$null;note=$null;evidence=@(@{excerpt='不存在的材料段落'})})
        $result = Invoke-Validation $document (Join-Path $fixtureRoot 'synthetic-unknown-source.txt')
        Assert-True ($result.exit_code -eq 2 -and -not $result.report.passed) 'strict legacy result must remain failed'
        Assert-True $result.report.core_validation.mechanical_passed 'detail error must not fail core mechanical checks'
        Assert-True (-not $result.report.detail_validation.mechanical_passed) 'detail checks must retain their failure'
        Assert-True ($result.report.detail_validation.coverage_status -eq 'not_assessed') 'absence of errors is not proof of full coverage'
        Assert-True $result.report.core_validation.semantic_review_required 'mechanical support must not claim semantic truth'
    }
    Run-Test 'validator exists' { Assert-True (Test-Path -LiteralPath $validator) 'offline validator implementation is missing' }
    if (-not (Test-Path -LiteralPath $validator)) { throw 'Cannot run validator behavior tests before implementation exists.' }

    Run-Test 'full public sample passes schema and numbered qualification coverage' {
        $result = Invoke-Validation (Read-Fixture 'valid-sysu.json')
        Assert-True ($result.exit_code -eq 0 -and $result.report.passed -and $result.report.schema_valid) 'complete public fixture should pass'
        Assert-True (@($result.report.evidence_checks | Where-Object { $_.status -eq 'qualification_covered' }).Count -eq 5) 'all five source-numbered conditions must be covered'
        Assert-True ($result.report.caveat -match 'semantic completeness') 'report must state the semantic completeness limit'
    }
    Run-Test 'omitting subjective research intent from a numbered condition fails' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.eligibility[1].raw_requirement = '遥感、测绘、地理学、海洋科学、海洋工程、人工智能、生态学、大气科学、计算机技术、数学、物理等相关专业'
        $document.eligibility[1].evidence = @(@{ excerpt = $document.eligibility[1].raw_requirement })
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and -not $result.report.passed) 'missing qualification must fail'
        Assert-True (@($result.report.errors | Where-Object { $_.code -eq 'QUALIFICATION_OMITTED' -and $_.path -eq '/eligibility/source_number/2' }).Count -eq 1) 'missing source condition 2 must be identified'
    }
    Run-Test 'a wholly omitted numbered condition fails' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.eligibility = @($document.eligibility | Where-Object { $_.source_number -ne 3 })
        $result = Invoke-Validation $document
        Assert-True (@($result.report.errors | Where-Object { $_.code -eq 'QUALIFICATION_OMITTED' -and $_.path -eq '/eligibility/source_number/3' }).Count -eq 1) 'ranking exception condition must remain covered'
    }
    Run-Test 'copied synthesis cannot masquerade as evidence' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.capacity.evidence = @(@{ excerpt = '招收60名优秀本科生，英语良好且全部免住宿餐饮费。' })
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and @($result.report.errors | Where-Object code -eq 'EVIDENCE_NOT_FOUND').Count -gt 0) 'synthesized evidence must fail'
    }
    Run-Test 'joining adjacent paragraphs with a space is rejected' {
        $document = Read-Fixture 'synthetic-unknown.json'
        $document.capacity.evidence = @(@{ excerpt = '第一段公开句子。 第二段公开句子。' })
        $result = Invoke-Validation $document (Join-Path $fixtureRoot 'synthetic-unknown-source.txt')
        Assert-True ($result.exit_code -eq 2 -and @($result.report.errors | Where-Object code -eq 'EVIDENCE_NOT_FOUND').Count -gt 0) 'paragraph concatenation must fail'
    }
    Run-Test 'whitespace changes inside one original line are accepted' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.capacity.evidence = @(@{ excerpt = '确定 不超过60名的 学员资格' })
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 0 -and @($result.report.evidence_checks | Where-Object status -eq 'valid_whitespace_normalized').Count -gt 0) 'single-line whitespace normalization should work'
    }
    Run-Test 'breadcrumb category is rejected' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.category_label = '招生信息'
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and -not $result.report.schema_valid) 'navigation breadcrumb must not be a valid opportunity category'
    }
    Run-Test 'nested evidence string type drift is rejected' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.deadlines[0].evidence = '在2026年6月29日中午12:00前发送至电子邮箱sample3xxxxxx@example.org。'
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and -not $result.report.schema_valid) 'string evidence must fail the stable nested contract'
    }
    Run-Test 'unknown values remain valid and unsupported source layouts require manual review' {
        $result = Invoke-Validation (Read-Fixture 'synthetic-unknown.json') (Join-Path $fixtureRoot 'synthetic-unknown-source.txt')
        Assert-True ($result.exit_code -eq 0 -and $result.report.passed) 'explicit unknowns must be accepted'
        Assert-True (@($result.report.evidence_checks | Where-Object status -eq 'needs_manual_review').Count -gt 0) 'unrecognized qualification layouts must not claim complete coverage'
        Assert-True $result.report.manual_review_required 'unrecognized layouts must expose manual_review_required'
    }
    Run-Test 'invented publication time is rejected' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.published_at = '2026-06-17T00:00:00+08:00'
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and @($result.report.errors | Where-Object code -eq 'TIME_NOT_IN_SOURCE').Count -gt 0) 'date-only publication must not get a midnight time'
    }
    Run-Test 'invented event time is rejected' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.event_period.start_at = '2026-07-11T09:00:00+08:00'
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and @($result.report.errors | Where-Object code -eq 'TIME_NOT_IN_SOURCE').Count -gt 0) 'date-only event must not get a start time'
    }
    Run-Test 'a contradictory deadline clock is rejected' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.deadlines[0].normalized_at = '2026-06-29T23:59:00+08:00'
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and @($result.report.errors | Where-Object code -eq 'TIME_CONTRADICTION').Count -gt 0) 'deadline normalization must preserve source clock'
    }
    Run-Test 'an approximate announcement date cannot be an exact timestamp' {
        $document = Read-Fixture 'valid-sysu.json'
        $document.admission_announcement.normalized_at = '2026-07-01T00:00:00+08:00'
        $document.admission_announcement.timezone = 'Asia/Shanghai'
        $document.admission_announcement.timezone_basis = 'context_inferred'
        $result = Invoke-Validation $document
        Assert-True ($result.exit_code -eq 2 -and @($result.report.errors | Where-Object code -eq 'TIME_NOT_IN_SOURCE').Count -gt 0) 'early July must stay approximate'
    }
    Run-Test 'unavailable schema is an operational error with compact JSON' {
        $result = Invoke-Validation (Read-Fixture 'valid-sysu.json') $publicSource (Join-Path $testRoot 'missing-schema.json')
        Assert-True ($result.exit_code -eq 1 -and -not $result.report.passed -and @($result.report.errors | Where-Object code -eq 'OPERATIONAL_ERROR').Count -gt 0) 'missing schema must exit 1'
    }
    Run-Test 'invalid schema configuration is an operational error' {
        $invalidSchema = Join-Path $testRoot 'invalid-schema.json'
        Set-Content -LiteralPath $invalidSchema -Value '{"type":"incorrect"}' -NoNewline -Encoding utf8NoBOM
        $result = Invoke-Validation (Read-Fixture 'valid-sysu.json') $publicSource $invalidSchema
        Assert-True ($result.exit_code -eq 1 -and -not $result.report.passed) 'invalid schema configuration must exit 1 rather than blame extracted content'
    }
    Run-Test 'external schema references are refused before schema evaluation' {
        $externalSchema = Join-Path $testRoot 'external-schema.json'
        Set-Content -LiteralPath $externalSchema -Value '{"$ref":"https://example.invalid/never-fetch.json"}' -NoNewline -Encoding utf8NoBOM
        $result = Invoke-Validation (Read-Fixture 'valid-sysu.json') $publicSource $externalSchema
        Assert-True ($result.exit_code -eq 1 -and -not $result.report.passed -and -not $result.report.schema_valid) 'offline validator must refuse external references'
    }
    Run-Test 'report path cannot overwrite a validator input' {
        $temporarySource = Join-Path $testRoot 'synthetic-source-copy.txt'
        $originalSource = Get-Content -LiteralPath (Join-Path $fixtureRoot 'synthetic-unknown-source.txt') -Raw
        Set-Content -LiteralPath $temporarySource -Value $originalSource -NoNewline -Encoding utf8NoBOM
        $output = & (Join-Path $PSHOME 'pwsh') -NoProfile -File $validator -ExtractionPath (Join-Path $fixtureRoot 'synthetic-unknown.json') -SourcePath $temporarySource -ReportPath $temporarySource
        $exitCode = $LASTEXITCODE
        $report = ($output -join "`n") | ConvertFrom-Json -AsHashtable
        Assert-True ($exitCode -eq 1 -and -not $report.passed) 'overlapping report and input must be an operational error'
        Assert-True ((Get-Content -LiteralPath $temporarySource -Raw) -ceq $originalSource) 'operational error must not overwrite its source'
    }
} catch {
    if ($failures.Count -eq 0) { $failures.Add($_.Exception.Message) }
} finally {
    # The resolved cleanup path is verified to remain under the OS temporary directory.
    $resolvedTestRoot = [System.IO.Path]::GetFullPath($testRoot)
    $resolvedTempRoot = [System.IO.Path]::GetFullPath([System.IO.Path]::GetTempPath()).TrimEnd([System.IO.Path]::DirectorySeparatorChar) + [System.IO.Path]::DirectorySeparatorChar
    if ($resolvedTestRoot.StartsWith($resolvedTempRoot, [System.StringComparison]::OrdinalIgnoreCase) -and (Split-Path $resolvedTestRoot -Leaf).StartsWith('campuspilot-extraction-tests-')) {
        Remove-Item -LiteralPath $resolvedTestRoot -Recurse -Force
    }
}
Write-Output ("Tests: {0}; failures: {1}" -f $testCount, $failures.Count)
if ($failures.Count -gt 0) { exit 1 }
exit 0

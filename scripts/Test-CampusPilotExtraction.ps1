#requires -Version 7.4
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$ExtractionPath,
    [Parameter(Mandatory)][string]$SourcePath,
    [string]$SchemaPath = (Join-Path $PSScriptRoot '../contracts/opportunity-extraction.schema.json'),
    [string]$ReportPath
)

# Offline only: local files, PowerShell's built-in Test-Json, and .NET text/date APIs.
$ErrorActionPreference = 'Stop'
$issues = [System.Collections.Generic.List[object]]::new()
$checks = [System.Collections.Generic.List[object]]::new()
$reportPathSafe = $true
$report = [ordered]@{
    passed = $false
    schema_valid = $false
    manual_review_required = $true
    evidence_checks = @()
    errors = @()
    caveat = 'Schema, literal evidence, bounded numbered-clause coverage and date checks do not guarantee semantic completeness, correctness of every extracted meaning, or personal eligibility.'
}

function Add-Issue([string]$Code, [string]$Path) {
    $issues.Add([ordered]@{ code = $Code; path = $Path })
}

function Complete-Report([int]$ExitCode) {
    $report.errors = @($issues.ToArray())
    $report.evidence_checks = @($checks.ToArray())
    $report.passed = ($ExitCode -eq 0 -and $issues.Count -eq 0)
    $coreErrors = @($issues.ToArray() | Where-Object {
        if ($_.path -match '^/deadlines/(?<index>\d+)(/|$)' -and $report.schema_valid) {
            $document.deadlines[[int]$Matches.index].kind -in @('application_registration','application_materials_submission')
        } else {
            $_.code -in @('SCHEMA_INVALID','OPERATIONAL_ERROR','EXTRACTION_JSON_INVALID') -or $_.path -match '^/(title|publisher|location|published_date|published_at|event_period|eligibility)(/|$)'
        }
    })
    $detailErrors = @($issues.ToArray() | Where-Object { $_ -notin $coreErrors })
    $unknown = @()
    if ($report.schema_valid) {
        $unknown = @(@('title','publisher','location') | Where-Object { $null -eq $document[$_] })
        $knownApplicationDates = @($document.deadlines | Where-Object { $_.kind -in @('application_registration','application_materials_submission') -and ($null -ne $_.date -or $null -ne $_.normalized_at) })
        if ($knownApplicationDates.Count -eq 0) { $unknown += 'application_deadline' }
        if ($null -eq $document.event_period.start_date -and $null -eq $document.event_period.end_date) { $unknown += 'event_dates' }
    }
    $report.core_validation = [ordered]@{ mechanical_passed = ($report.schema_valid -and $coreErrors.Count -eq 0); semantic_review_required = $true; unknown_fields = $unknown; errors = $coreErrors }
    $report.detail_validation = [ordered]@{ mechanical_passed = ($report.schema_valid -and $detailErrors.Count -eq 0); coverage_status = 'not_assessed'; errors = $detailErrors }
    $json = $report | ConvertTo-Json -Depth 20 -Compress
    if ($ReportPath -and $reportPathSafe) {
        try { Set-Content -LiteralPath $ReportPath -Value $json -NoNewline -Encoding utf8NoBOM }
        catch {
            Add-Issue 'OPERATIONAL_ERROR' '/ReportPath'
            $report.errors = @($issues.ToArray())
            $report.passed = $false
            $report.core_validation.mechanical_passed = $false
            $report.core_validation.errors = @($coreErrors) + @([ordered]@{code='OPERATIONAL_ERROR';path='/ReportPath'})
            $report.detail_validation.mechanical_passed = $false
            $json = $report | ConvertTo-Json -Depth 20 -Compress
            $ExitCode = 1
        }
    }
    Write-Output $json
    exit $ExitCode
}

function Assert-LocalReferences($Node) {
    if ($Node -is [System.Collections.IDictionary]) {
        foreach ($key in $Node.Keys) {
            if ($key -eq '$ref' -and $Node[$key] -is [string] -and -not $Node[$key].StartsWith('#', [StringComparison]::Ordinal)) {
                throw 'Only local JSON Schema references are allowed.'
            }
            Assert-LocalReferences $Node[$key]
        }
    } elseif ($Node -is [System.Collections.IEnumerable] -and $Node -isnot [string]) {
        foreach ($item in $Node) { Assert-LocalReferences $item }
    }
}

function Convert-JsonElement([System.Text.Json.JsonElement]$Element) {
    # ConvertFrom-Json can coerce ISO strings to DateTime, changing offsets on
    # reserialization. JsonElement preserves JSON scalar types on PS 7.4 too.
    switch ($Element.ValueKind.ToString()) {
        'Object' {
            $object = [ordered]@{}
            foreach ($property in $Element.EnumerateObject()) { $object[$property.Name] = Convert-JsonElement $property.Value }
            return $object
        }
        'Array' {
            $array = [System.Collections.Generic.List[object]]::new()
            foreach ($item in $Element.EnumerateArray()) { $array.Add((Convert-JsonElement $item)) }
            return ,@($array.ToArray())
        }
        'String' { return $Element.GetString() }
        'Number' {
            $integer = [long]0
            if ($Element.TryGetInt64([ref]$integer)) { return $integer }
            return $Element.GetDouble()
        }
        'True' { return $true }
        'False' { return $false }
        'Null' { return $null }
        default { throw 'Unsupported JSON scalar.' }
    }
}

function Read-JsonValue([string]$Text) {
    $parsedJson = [System.Text.Json.JsonDocument]::Parse($Text)
    try { return Convert-JsonElement $parsedJson.RootElement }
    finally { $parsedJson.Dispose() }
}

function Normalize-Whitespace([string]$Text) { return [regex]::Replace($Text, '\s+', '') }

function Find-Literal([string]$Text) {
    if ($sourceText.Contains($Text, [StringComparison]::Ordinal)) { return 'valid_exact' }
    $lineEndingsOnly = $Text.Replace("`r`n", "`n").Replace("`r", "`n")
    if ($lineEndingsOnly.Length -gt 0 -and $lfSourceText.Contains($lineEndingsOnly, [StringComparison]::Ordinal)) { return 'valid_line_endings_normalized' }
    $normalized = Normalize-Whitespace $Text
    if ($normalized.Length -gt 0) {
        # Never erase a source paragraph boundary to manufacture a contiguous quote.
        foreach ($line in $normalizedSourceLines) {
            if ($line.Contains($normalized, [StringComparison]::Ordinal)) { return 'valid_whitespace_normalized' }
        }
    }
    return 'not_found'
}

function Escape-Pointer([string]$Token) { return $Token.Replace('~', '~0').Replace('/', '~1') }

function Visit-Evidence($Node, [string]$Path = '') {
    if ($Node -is [System.Collections.IDictionary]) {
        foreach ($key in $Node.Keys) {
            $childPath = $Path + '/' + (Escape-Pointer $key)
            if ($key -eq 'evidence') {
                for ($index = 0; $index -lt $Node[$key].Count; $index++) {
                    $status = Find-Literal $Node[$key][$index].excerpt
                    $excerptPath = "$childPath/$index/excerpt"
                    $checks.Add([ordered]@{ path = $excerptPath; status = $status; passed = ($status -ne 'not_found') })
                    if ($status -eq 'not_found') { Add-Issue 'EVIDENCE_NOT_FOUND' $excerptPath }
                }
            } else { Visit-Evidence $Node[$key] $childPath }
        }
    } elseif ($Node -is [System.Collections.IEnumerable] -and $Node -isnot [string]) {
        $index = 0
        foreach ($item in $Node) { Visit-Evidence $item "$Path/$index"; $index++ }
    }
}

function Get-EvidenceText($Node) { return (@($Node.evidence | ForEach-Object { $_.excerpt }) -join "`n") }

function Check-RawRequirement($Entry, [string]$Path) {
    $raw = Normalize-Whitespace $Entry.raw_requirement
    $supported = $false
    foreach ($item in $Entry.evidence) {
        if ((Normalize-Whitespace $item.excerpt).Contains($raw, [StringComparison]::Ordinal)) { $supported = $true }
    }
    if (-not $supported) { Add-Issue 'RAW_REQUIREMENT_NOT_EVIDENCED' "$Path/raw_requirement" }
}

function Get-NumberedQualifications {
    $recognized = $false
    $numbered = [System.Collections.Generic.List[object]]::new()
    $current = $null
    foreach ($line in $sourceLines) {
        if (-not $recognized) {
            if ($line -match '^\s*(?:[一二三四五六七八九十]+[、.．]\s*)?(?:申请对象及人数|申请对象|申请条件|报名条件|资格条件)\s*[:：]?\s*$') { $recognized = $true }
            continue
        }
        if ($line -match '^\s*[一二三四五六七八九十]+[、.．]\s*\S') { break }
        if ($line -match '^\s*(?<number>\d+)\s*[、.．)）]\s*(?<body>.+?)\s*$') {
            if ($null -ne $current) { $numbered.Add($current) }
            $current = [ordered]@{ number = [int]$Matches.number; raw = $Matches.body }
        } elseif ($null -ne $current -and -not [string]::IsNullOrWhiteSpace($line)) {
            $current.raw += "`n" + $line.Trim()
        }
    }
    if ($null -ne $current) { $numbered.Add($current) }
    return ,@($numbered.ToArray())
}

function Get-DateTokens([string]$Raw) {
    $tokens = [System.Collections.Generic.List[string]]::new()
    foreach ($match in [regex]::Matches($Raw, '(?<!\d)(?<y>\d{4})年(?<m>\d{1,2})月(?<d>\d{1,2})(?:[-—–至](?<end>\d{1,2}))?日')) {
        $tokens.Add(('{0:D4}-{1:D2}-{2:D2}' -f [int]$match.Groups['y'].Value, [int]$match.Groups['m'].Value, [int]$match.Groups['d'].Value))
        if ($match.Groups['end'].Success) { $tokens.Add(('{0:D4}-{1:D2}-{2:D2}' -f [int]$match.Groups['y'].Value, [int]$match.Groups['m'].Value, [int]$match.Groups['end'].Value)) }
    }
    # Inherit a year only within an explicit range and only without an ambiguous year rollover.
    $rangePattern = '(?<y>\d{4})年(?<m>\d{1,2})月\d{1,2}日(?:[（(][^）)\r\n]{0,12}[）)])?\s*(?:(?:上午|下午|晚上|早上|中午)?\s*\d{1,2}(?:[:：]\d{2}(?::\d{2})?|点(?:\d{1,2}分?)?))?\s*[-—–至]\s*(?<endm>\d{1,2})月(?<endd>\d{1,2})日'
    foreach ($match in [regex]::Matches($Raw,$rangePattern)) {
        if ([int]$match.Groups['endm'].Value -ge [int]$match.Groups['m'].Value) {
            $tokens.Add(('{0:D4}-{1:D2}-{2:D2}' -f [int]$match.Groups['y'].Value,[int]$match.Groups['endm'].Value,[int]$match.Groups['endd'].Value))
        }
    }
    foreach ($match in [regex]::Matches($Raw, '(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)')) { $tokens.Add($match.Value) }
    return ,@($tokens.ToArray())
}

function Get-ClockTokens([string]$Raw) {
    $tokens = [System.Collections.Generic.List[string]]::new()
    foreach ($match in [regex]::Matches($Raw, '(?<![\d+\-])(?<h>[01]?\d|2[0-3])[:：](?<m>[0-5]\d)(?:[:：](?<s>[0-5]\d))?')) {
        $hour = [int]$match.Groups['h'].Value
        $prefix = $Raw.Substring([Math]::Max(0, $match.Index - 3), [Math]::Min(3, $match.Index))
        if ($hour -lt 12 -and $prefix -match '下午|晚上|傍晚') { $hour += 12 }
        $second = 0
        if ($match.Groups['s'].Success) { $second = [int]$match.Groups['s'].Value }
        $tokens.Add(('{0:D2}:{1:D2}:{2:D2}' -f $hour, [int]$match.Groups['m'].Value, $second))
    }
    foreach ($match in [regex]::Matches($Raw,'(?<period>上午|早上|凌晨|中午|下午|晚上|傍晚)?\s*(?<h>\d{1,2})点(?:(?<m>\d{1,2})分?)?(?:(?<s>\d{1,2})秒)?(?![半一二三四五六七八九十两〇零\d刻过许多]|左右|前后)')) {
        $hour=[int]$match.Groups['h'].Value; $minute=0; $second=0
        if ($match.Groups['m'].Success) { $minute=[int]$match.Groups['m'].Value }
        if ($match.Groups['s'].Success) { $second=[int]$match.Groups['s'].Value }
        if ($hour -lt 12 -and $match.Groups['period'].Value -match '中午|下午|晚上|傍晚') { $hour+=12 }
        if ($hour -le 23 -and $minute -le 59 -and $second -le 59) { $tokens.Add(('{0:D2}:{1:D2}:{2:D2}' -f $hour,$minute,$second)) }
    }
    return ,@($tokens.ToArray())
}

function Check-Date([string]$Value, [string]$Raw, [string]$Path) {
    if (-not $Value) { return }
    $parsedDate = [datetime]::MinValue
    if (-not [datetime]::TryParseExact($Value, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$parsedDate)) {
        Add-Issue 'INVALID_DATE' $Path
        return
    }
    $dates = Get-DateTokens $Raw
    if ($dates.Count -eq 0) { Add-Issue 'DATE_NOT_IN_SOURCE' $Path }
    elseif ($Value -notin $dates) { Add-Issue 'DATE_CONTRADICTION' $Path }
}

function Check-Timestamp([string]$Value, [string]$Raw, [string]$Path) {
    if (-not $Value) { return }
    $parsed = [datetimeoffset]::MinValue
    if (-not [datetimeoffset]::TryParse($Value, [Globalization.CultureInfo]::InvariantCulture, [Globalization.DateTimeStyles]::None, [ref]$parsed)) {
        Add-Issue 'INVALID_DATETIME' $Path
        return
    }
    Check-Date ($parsed.ToString('yyyy-MM-dd')) $Raw $Path
    $clocks = Get-ClockTokens $Raw
    if ($clocks.Count -eq 0) { Add-Issue 'TIME_NOT_IN_SOURCE' $Path }
    elseif ($parsed.ToString('HH:mm:ss') -notin $clocks) { Add-Issue 'TIME_CONTRADICTION' $Path }
}

function Check-Timezone($Node, [string]$Raw, [string]$Path, [string[]]$TimestampFields) {
    $hasTimestamp = @($TimestampFields | Where-Object { $null -ne $Node[$_] }).Count -gt 0
    if ($hasTimestamp -and ($null -eq $Node.timezone -or $Node.timezone_basis -eq 'unknown')) { Add-Issue 'TIMEZONE_MISSING' "$Path/timezone" }
    if ($Node.timezone_basis -eq 'source_explicit' -and $null -ne $Node.timezone) {
        $explicit = $Raw.Contains($Node.timezone, [StringComparison]::Ordinal) -or $Raw -match '北京时间|中国标准时间|\b(?:UTC|GMT)\b|[+-]\d{2}:\d{2}'
        if (-not $explicit) { Add-Issue 'TIMEZONE_BASIS_UNSUPPORTED' "$Path/timezone_basis" }
    }
    if ($null -ne $Node.timezone) {
        try {
            $zone = [TimeZoneInfo]::FindSystemTimeZoneById($Node.timezone)
            foreach ($field in $TimestampFields) {
                if ($null -ne $Node[$field]) {
                    $value = [datetimeoffset]::Parse($Node[$field], [Globalization.CultureInfo]::InvariantCulture)
                    if ($zone.GetUtcOffset($value) -ne $value.Offset) { Add-Issue 'TIMEZONE_OFFSET_CONTRADICTION' "$Path/$field" }
                }
            }
        } catch { Add-Issue 'TIMEZONE_INVALID' "$Path/timezone" }
    }
}

try {
    if ($ReportPath) {
        $reportAbsolute = [IO.Path]::GetFullPath($ReportPath)
        foreach ($inputPath in @($ExtractionPath, $SourcePath, $SchemaPath)) {
            if ($reportAbsolute.Equals([IO.Path]::GetFullPath($inputPath), [StringComparison]::OrdinalIgnoreCase)) {
                $reportPathSafe = $false
                throw 'Report must not overwrite an input.'
            }
        }
    }
    $schemaText = Get-Content -LiteralPath $SchemaPath -Raw
    $schema = Read-JsonValue $schemaText
    Assert-LocalReferences $schema
    $sourceText = Get-Content -LiteralPath $SourcePath -Raw
    $lfSourceText = $sourceText.Replace("`r`n", "`n").Replace("`r", "`n")
    $sourceLines = $sourceText -split '\r?\n'
    $normalizedSourceLines = @($sourceLines | ForEach-Object { Normalize-Whitespace $_ })
    $extractionText = Get-Content -LiteralPath $ExtractionPath -Raw
    try { $document = Read-JsonValue $extractionText }
    catch { Add-Issue 'EXTRACTION_JSON_INVALID' '/'; Complete-Report 2 }
    $schemaValidationErrors = @()
    $report.schema_valid = [bool]($extractionText | Test-Json -Schema $schemaText -ErrorAction SilentlyContinue -ErrorVariable schemaValidationErrors)
    # Test-Json may return True while emitting InvalidJsonSchema. A malformed
    # validator configuration is an operational error, never a passing contract.
    if (@($schemaValidationErrors | Where-Object { $_.FullyQualifiedErrorId -like 'InvalidJsonSchema*' }).Count -gt 0) {
        $report.schema_valid = $false
        Add-Issue 'OPERATIONAL_ERROR' '/SchemaPath'
        Complete-Report 1
    }
    if (-not $report.schema_valid) { Add-Issue 'SCHEMA_INVALID' '/'; Complete-Report 2 }
    $report.manual_review_required = $false
    Visit-Evidence $document

    foreach ($field in @('title','publisher','location')) {
        if ($null -ne $document[$field] -and (Find-Literal $document[$field]) -eq 'not_found') { Add-Issue 'VALUE_NOT_IN_SOURCE' "/$field" }
    }
    foreach ($field in @('capacity','event_period','admission_announcement','application','costs','contact')) {
        $node = $document[$field]
        $known = @($node.Keys | Where-Object { $_ -notin @('evidence','timezone_basis') -and $null -ne $node[$_] }).Count -gt 0
        if ($known -and $node.evidence.Count -eq 0) { Add-Issue 'MISSING_EVIDENCE' "/$field/evidence" }
    }
    foreach ($collection in @('eligibility','required_materials','other_listed_materials')) {
        for ($index = 0; $index -lt $document[$collection].Count; $index++) { Check-RawRequirement $document[$collection][$index] "/$collection/$index" }
    }
    $numberedQualifications = Get-NumberedQualifications
    if ($numberedQualifications.Count -eq 0) {
        $report.manual_review_required = $true
        $checks.Add([ordered]@{ path = '/eligibility'; status = 'needs_manual_review'; passed = $null })
    } else {
        foreach ($condition in $numberedQualifications) {
            $covered = $false
            foreach ($entry in $document.eligibility) {
                if ($entry.source_number -eq $condition.number -and (Normalize-Whitespace $entry.raw_requirement).Contains((Normalize-Whitespace $condition.raw), [StringComparison]::Ordinal)) { $covered = $true }
            }
            $path = '/eligibility/source_number/' + $condition.number
            $checks.Add([ordered]@{ path = $path; status = $(if ($covered) { 'qualification_covered' } else { 'qualification_omitted' }); passed = $covered })
            if (-not $covered) { Add-Issue 'QUALIFICATION_OMITTED' $path }
        }
    }
    if ($document.eligibility.Count -gt 0) { $report.manual_review_required = $true }

    $publicationLines = @($sourceLines | Where-Object { $_ -match '(?:发布日期|发布时间|发布于|Published)' })
    $publicationRaw = $publicationLines -join "`n"
    if ($publicationLines.Count -eq 0 -and ($null -ne $document.published_date -or $null -ne $document.published_at)) {
        $report.manual_review_required = $true
        $checks.Add([ordered]@{ path = '/published_date'; status = 'needs_manual_review'; passed = $null })
        $publicationRaw = $sourceText
    }
    Check-Date $document.published_date $publicationRaw '/published_date'
    Check-Timestamp $document.published_at $publicationRaw '/published_at'
    if ($null -ne $document.published_at -and $null -ne $document.published_date -and -not $document.published_at.StartsWith($document.published_date, [StringComparison]::Ordinal)) { Add-Issue 'DATE_CONTRADICTION' '/published_at' }
    for ($index = 0; $index -lt $document.deadlines.Count; $index++) {
        $deadline = $document.deadlines[$index]
        $path = "/deadlines/$index"
        if ((Find-Literal $deadline.raw_text) -eq 'not_found') { Add-Issue 'VALUE_NOT_IN_SOURCE' "$path/raw_text" }
        Check-Date $deadline.date $deadline.raw_text "$path/date"
        Check-Timestamp $deadline.normalized_at $deadline.raw_text "$path/normalized_at"
        Check-Timezone $deadline (Get-EvidenceText $deadline) $path @('normalized_at')
        if ($null -ne $deadline.normalized_at -and $null -ne $deadline.date -and -not $deadline.normalized_at.StartsWith($deadline.date, [StringComparison]::Ordinal)) { Add-Issue 'DATE_CONTRADICTION' "$path/normalized_at" }
    }
    $eventRaw = Get-EvidenceText $document.event_period
    Check-Date $document.event_period.start_date $eventRaw '/event_period/start_date'
    Check-Date $document.event_period.end_date $eventRaw '/event_period/end_date'
    Check-Timestamp $document.event_period.start_at $eventRaw '/event_period/start_at'
    Check-Timestamp $document.event_period.end_at $eventRaw '/event_period/end_at'
    Check-Timezone $document.event_period $eventRaw '/event_period' @('start_at','end_at')
    if ($null -ne $document.event_period.start_date -and $null -ne $document.event_period.end_date -and $document.event_period.start_date -gt $document.event_period.end_date) { Add-Issue 'DATE_ORDER_CONTRADICTION' '/event_period' }
    Check-Timestamp $document.admission_announcement.normalized_at $document.admission_announcement.raw_text '/admission_announcement/normalized_at'
    Check-Timezone $document.admission_announcement (Get-EvidenceText $document.admission_announcement) '/admission_announcement' @('normalized_at')
    if ($issues.Count -gt 0) { Complete-Report 2 }
    Complete-Report 0
} catch {
    Add-Issue 'OPERATIONAL_ERROR' '/'
    Complete-Report 1
}

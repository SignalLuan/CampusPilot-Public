param([string]$ExtractionPath, [string]$SourcePath, [string]$SchemaPath, [string]$ReportPath)
$value = Get-Content -LiteralPath $ExtractionPath -Raw | ConvertFrom-Json
$passed = $value.title -eq 'Synthetic opportunity'
$report = @{ passed = $passed; schema_valid = $passed; evidence_checks = @(); errors = @() } | ConvertTo-Json -Compress
[IO.File]::WriteAllText($ReportPath, $report)
$report
if ($passed) { exit 0 }
exit 2

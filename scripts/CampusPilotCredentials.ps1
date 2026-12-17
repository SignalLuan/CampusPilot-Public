# Shared local-credential reader. Dot-source only; defines functions and never exits the host.
# Deliberately free of #requires and of PowerShell 7-only syntax so both Windows PowerShell 5.1
# and PowerShell 7 can load it. The value is returned to the caller only; nothing is written here.

function Assert-CampusPilotRegularPath {
    param([Parameter(Mandatory)][string]$Path)
    $current = [IO.Path]::GetFullPath($Path)
    while ($current) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force -ErrorAction Stop
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw 'path_not_allowed'
            }
        }
        $parent = [IO.Path]::GetDirectoryName($current)
        if ($parent -eq $current) { break }
        $current = $parent
    }
}

function Get-CampusPilotLocalApiKey {
    param([string]$ProjectRoot)
    $path = Join-Path $ProjectRoot '.env'
    Assert-CampusPilotRegularPath -Path $path
    try {
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if ($item.PSIsContainer -or $item.Length -gt 65536) { throw 'credential_invalid' }
        $text = [IO.File]::ReadAllText($path, [Text.UTF8Encoding]::new($false, $true)).TrimStart([char]0xfeff)
        $settings = [Collections.Generic.List[string]]::new()
        foreach ($line in ($text -split '\r\n|\n|\r')) {
            if ($line -match '^\s*DEEPSEEK_API_KEY\s*=(.*)$') { $settings.Add($Matches[1]) }
        }
        # Count all settings before inspecting values; an empty first duplicate is invalid too.
        if ($settings.Count -ne 1) { throw 'credential_invalid' }
        $value = $settings[0].Trim()
        if ($value.StartsWith("'") -or $value.StartsWith('"')) {
            if ($value.Length -lt 2 -or $value[$value.Length - 1] -cne $value[0]) { throw 'credential_invalid' }
            $value = $value.Substring(1, $value.Length - 2)
        }
        if ($value -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{15,255}$' -or
            $value -match '(?i)(your[_-]?(?:api[_-]?)?key|replace[_-]?me|placeholder|example|changeme|dummy|^DEEPSEEK_API_KEY$)') {
            throw 'credential_invalid'
        }
        return $value
    }
    catch { throw 'credential_invalid' }
    finally { $text = $null; $settings = $null; $value = $null }
}

function Get-CampusPilotLocalModel {
    param([string]$ProjectRoot)
    # Optional override. Empty is treated as absent so the service default stays in effect.
    $path = Join-Path $ProjectRoot '.env'
    Assert-CampusPilotRegularPath -Path $path
    try {
        $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
        if ($item.PSIsContainer -or $item.Length -gt 65536) { return $null }
        $text = [IO.File]::ReadAllText($path, [Text.UTF8Encoding]::new($false, $true)).TrimStart([char]0xfeff)
        $value = $null
        foreach ($line in ($text -split '\r\n|\n|\r')) {
            if ($line -match '^\s*DEEPSEEK_MODEL\s*=(.*)$') { $value = $Matches[1].Trim().Trim('"').Trim("'") }
        }
        if ([string]::IsNullOrWhiteSpace($value)) { return $null }
        if ($value -notmatch '^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$') { return $null }
        return $value
    }
    catch { return $null }
    finally { $text = $null; $value = $null }
}

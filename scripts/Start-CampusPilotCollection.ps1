#requires -Version 7.4
<## Project-local background process. No OS service, scheduled task or global setting. ##>
[CmdletBinding()]
param([switch]$Live,[switch]$Stop)
$ErrorActionPreference='Stop'
$projectRoot=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$pythonPath=Join-Path $projectRoot 'backend/.venv/Scripts/python.exe'
$runtimePath=Join-Path $projectRoot 'runtime_data/collector'
foreach($target in @($runtimePath,$pythonPath)) {
    $candidate=$target
    while($candidate) {
        if(Test-Path -LiteralPath $candidate) {
            if(((Get-Item -LiteralPath $candidate -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'path_not_allowed'}
        }
        $candidate=[IO.Path]::GetDirectoryName($candidate)
    }
}
$null=New-Item -ItemType Directory -Path $runtimePath -Force
if($Stop){
    [IO.File]::WriteAllText((Join-Path $runtimePath 'stop.request'),'stop',[Text.UTF8Encoding]::new($false))
    Write-Output 'Stop requested. The project collector will stop after its current operation.'
    return
}
$arguments=@('-m','app.collection.worker','--watch')
if($Live){$arguments+='--live'}
$runId=[DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ')
$env:PYTHONIOENCODING='utf-8'
$process=Start-Process -FilePath $pythonPath -ArgumentList $arguments -WorkingDirectory (Join-Path $projectRoot 'backend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtimePath "$runId.out.log") -RedirectStandardError (Join-Path $runtimePath "$runId.err.log") -PassThru
Write-Output ([PSCustomObject]@{pid=$process.Id;live=[bool]$Live;interval_seconds=3600;mode='project_background_process'}|ConvertTo-Json -Compress)

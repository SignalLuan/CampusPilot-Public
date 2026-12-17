# Offline system OCR; PowerShell 5.1. InputPath always names an opaque data file.
param([Parameter(Mandatory=$true)][string]$InputPath)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$MaxBytes = 12582912
$MaxPixels = 24000000
$MaxText = 50000
$stream = $null
$bitmap = $null

function Result([string]$Status, [string]$Text = '', [string]$Reason = '') {
    $value = @{status=$Status; text=$Text}
    if ($Reason) { $value.reason = $Reason }
    [Console]::WriteLine(($value | ConvertTo-Json -Compress))
}

function Await($Operation, [Type]$ResultType) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
    $task = $method.MakeGenericMethod($ResultType).Invoke($null, @($Operation))
    $task.Wait()
    return $task.Result
}

try {
    if ((Get-Item -LiteralPath $InputPath).Length -gt $MaxBytes) {
        Result 'failed' '' 'image_byte_limit'; exit 0
    }
    try {
        Add-Type -AssemblyName System.Runtime.WindowsRuntime
        [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
        [Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
        # Probe the recognizer before loading image/storage components. Server
        # hosts without this language should return unavailable during startup.
        $language = [Windows.Globalization.Language]::new('zh-Hans-CN')
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
        if ($null -eq $engine) { Result 'unavailable' '' 'chinese_ocr_unavailable'; exit 0 }
        [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
        [Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
        [Windows.Storage.Streams.IRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
        [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
        [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
        [Windows.Graphics.Imaging.BitmapPixelFormat, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
        [Windows.Graphics.Imaging.BitmapAlphaMode, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
        [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
    } catch {
        Result 'unavailable' '' 'windows_ocr_unavailable'; exit 0
    }
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($InputPath)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $width = [long]$decoder.PixelWidth
    $height = [long]$decoder.PixelHeight
    $maxDimension = [Windows.Media.Ocr.OcrEngine]::MaxImageDimension
    if ($width -le 0 -or $height -le 0 -or $width -gt $maxDimension -or $height -gt $maxDimension -or
        $width * $height -gt $MaxPixels) {
        Result 'failed' '' 'image_pixel_limit'; exit 0
    }
    # Check decoder metadata above before allocating a full software bitmap.
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync([Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
                                                     [Windows.Graphics.Imaging.BitmapAlphaMode]::Ignore)) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $recognized = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    # Preserve line order for dates, tables and requirement paragraphs.
    $text = (($recognized.Lines | ForEach-Object { $_.Text }) -join "`n").Trim()
    if ($text.Length -gt $MaxText) { Result 'failed' '' 'ocr_text_limit'; exit 0 }
    if ($text) { Result 'text' $text } else { Result 'no_text' }
} catch {
    Result 'failed' '' 'image_decode_or_ocr_failed'
} finally {
    if ($null -ne $bitmap) { $bitmap.Dispose() }
    if ($null -ne $stream) { $stream.Dispose() }
}

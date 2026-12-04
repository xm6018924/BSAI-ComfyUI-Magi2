# NVFP4 文本编码器: 断点续传版 (签名直链 1 小时过期, 每次重新取 302 再 -C - 续)
# 用法: powershell -File _fetch_nvfp4_te2.ps1 [-Parts 6]

param(
    [int]$Parts = 6,
    [string]$Dir = "C:\models\magi2\nvfp4_test",
    [string]$Name = "qwen3.5-27b-magi2-preview-nvfp4.safetensors"
)

$ErrorActionPreference = "Stop"
$url = "https://hf-mirror.com/NeuralDreamer/MAGI-2-Preview-NVFP4-Comfy/resolve/main/comfyui/text_encoders/$Name"
$size = 16245589888
$log = "C:\BSAI\_upgrade_tmp\nvfp4_te_fetch2.log"
$curl = "$env:SystemRoot\System32\curl.exe"
if (-not (Test-Path $Dir)) { New-Item -ItemType Directory -Path $Dir -Force | Out-Null }

function Write-Log([string]$m) {
    $line = "{0}  {1}" -f (Get-Date -Format "HH:mm:ss"), $m
    Add-Content -Path $log -Value $line -Encoding UTF8
}

$chunk = [math]::Ceiling($size / $Parts)
$jobs = @()

for ($i = 0; $i -lt $Parts; $i++) {
    $from = [int64]($i * $chunk)
    $to = [math]::Min([int64](($i + 1) * $chunk - 1), [int64]($size - 1))
    $dst = Join-Path $Dir ("part{0:d2}" -f $i)
    $want = $to - $from + 1
    $script = {
        param($url, $dst, $want, $curl, $idx)
        if (-not (Test-Path $dst)) { New-Item -ItemType File -Path $dst | Out-Null }
        $deadline = (Get-Date).AddHours(2)
        while ((Get-Item $dst).Length -lt $want -and (Get-Date) -lt $deadline) {
            & $curl -L -C - --retry 3 --retry-delay 3 --speed-time 90 --speed-limit 2000 `
                --connect-timeout 15 -o $dst $url 2>> "$dst.err" | Out-Null
            $have = (Get-Item $dst).Length
            if ($have -ge $want) { break }
            Start-Sleep -Seconds 4
        }
        "{0}: {1}/{2}" -f $idx, (Get-Item $dst).Length, $want
    }
    $jobs += Start-Job -ScriptBlock $script -ArgumentList $url, $dst, $want, $curl, $i
}

Write-Log ("start {0} parts, chunk={1} B" -f $Parts, $chunk)

while ($true) {
    $done = @($jobs | Where-Object { $_.State -eq "Completed" })
    $sum = (Get-ChildItem $Dir -Filter "part*" | Where-Object { $_.Extension -eq "" } | Measure-Object Length -Sum).Sum
    Write-Log ("progress {0:P1}  ({1} MB)  jobs {2}/{3} done" -f ($sum / $size), [math]::Round($sum / 1MB, 1), $done.Count, $Parts)
    if ($done.Count -eq $Parts) { break }
    Start-Sleep -Seconds 60
}

$jobs | Receive-Job | ForEach-Object { Write-Log $_ }
$jobs | Remove-Job

$sum = (Get-ChildItem $Dir -Filter "part*" | Where-Object { $_.Extension -eq "" } | Measure-Object Length -Sum).Sum
if ($sum -ne $size) {
    Set-Content -Path (Join-Path $Dir "_status.txt") -Value "DOWNLOAD_INCOMPLETE $sum / $size" -Encoding UTF8
    Write-Log ("INCOMPLETE {0} / {1}" -f $sum, $size)
    exit 2
}

$out = Join-Path $Dir $Name
if (Test-Path $out) { Remove-Item $out -Force }
$fileList = @(Get-ChildItem $Dir -Filter "part*" | Where-Object { $_.Extension -eq "" } | Sort-Object Name | Select-Object -ExpandProperty FullName)
& cmd /c "copy /b $($fileList -join '+') `"$out`"" | Out-Null
$final = (Get-Item $out).Length
if ($final -ne $size) {
    Set-Content -Path (Join-Path $Dir "_status.txt") -Value "CONCAT_BAD $final / $size" -Encoding UTF8
    Write-Log ("CONCAT_BAD {0} / {1}" -f $final, $size)
    exit 3
}
Set-Content -Path (Join-Path $Dir "_status.txt") -Value "DONE $final" -Encoding UTF8
Write-Log ("DONE {0} bytes -> {1}" -f $final, $out)

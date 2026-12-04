# 多线程分段下载 NVFP4 文本编码器 + 自动键名比对
# 8 段并行拉 xet 直链(单连接约 1MB/s, 并行后快一个量级), 逐段校验后拼接
# 日志: C:\BSAI\_upgrade_tmp\nvfp4_te_fetch.log

$ErrorActionPreference = "Continue"
$Dst    = "C:\models\magi2\nvfp4_test"
$File   = Join-Path $Dst "qwen3.5-27b-magi2-preview-nvfp4.safetensors"
$Total  = 16245589888
$SrcUrl = "https://hf-mirror.com/NeuralDreamer/MAGI-2-Preview-NVFP4-Comfy/resolve/main/comfyui/text_encoders/qwen3.5-27b-magi2-preview-nvfp4.safetensors"
$Log    = "C:\BSAI\_upgrade_tmp\nvfp4_te_fetch.log"
$Curl   = "C:\Windows\System32\curl.exe"
$Py     = "C:\BSAI\ComfyUI-BSAI_pro_v36_lig\python\python.exe"
$Compare= "C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\tools\_compare_te_keys.py"
$BaseTE = "C:\models\magi2\ckpts\Qwen3.5-27B\qwen3_5_27b_text_int8_convrot.safetensors"
$Parts  = 4

function Log($m) { ("[{0}] {1}" -f (Get-Date -Format "MM-dd HH:mm:ss"), $m) | Out-File -FilePath $Log -Append -Encoding utf8 }

New-Item -ItemType Directory -Path $Dst -Force | Out-Null

if ((Test-Path $File) -and ((Get-Item $File).Length -eq $Total)) {
    Log "already complete, skip download"
} else {
    $chunk = [math]::Ceiling($Total / $Parts)
    Log "start parallel download: $Parts parts x $chunk bytes"

    # 每次重试都用新签发的直链(签名 1 小时过期)
    $done = $false
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        $direct = (& $Curl -sS -o NUL -w "%{redirect_url}" --connect-timeout 20 -I $SrcUrl)
        if (-not $direct) { Log ("attempt {0}: 拿不到直链, 重试" -f $attempt); Start-Sleep -Seconds 10; continue }
        Log ("attempt {0}: got direct link" -f $attempt)

        $procs = @()
        for ($i = 0; $i -lt $Parts; $i++) {
            $from = $i * $chunk
            $to   = [math]::Min($from + $chunk - 1, $Total - 1)
            $part = Join-Path $Dst ("part{0:D2}" -f $i)
            if ((Test-Path $part) -and ((Get-Item $part).Length -eq ($to - $from + 1))) { continue }
            $args = @("-sS", "-o", $part, "--connect-timeout", "20", "--speed-time", "90", "--speed-limit", "2048",
                      "-r", "$from-$to", $direct)
            $procs += Start-Process -FilePath $Curl -ArgumentList $args -WindowStyle Hidden -PassThru
        }
        Log ("waiting {0} part processes" -f $procs.Count)
        $procs | ForEach-Object { $_.WaitForExit() }

        $got = 0
        for ($i = 0; $i -lt $Parts; $i++) {
            $part = Join-Path $Dst ("part{0:D2}" -f $i)
            if (Test-Path $part) { $got += (Get-Item $part).Length }
        }
        Log ("attempt {0} got {1} / {2} bytes" -f $attempt, $got, $Total)
        if ($got -eq $Total) { $done = $true; break }
        Start-Sleep -Seconds 8
    }

    if (-not $done) {
        Log "download incomplete, 停止(保留分段可续)"
        "DOWNLOAD_INCOMPLETE" | Out-File (Join-Path $Dst "_status.txt") -Encoding utf8
        exit 1
    }

    Log "concatenating parts"
    $tmpAll = Join-Path $Dst "_all.bin"
    if (Test-Path $tmpAll) { Remove-Item $tmpAll -Force }
    $out = & cmd.exe /c "copy /b `"$Dst\part00`" + `"$Dst\part01`" + `"$Dst\part02`" + `"$Dst\part03`" + `"$Dst\part04`" + `"$Dst\part05`" + `"$Dst\part06`" + `"$Dst\part07`" `"$tmpAll`"" 2>&1
    Log ($out -join " ")
    if (-not (Test-Path $tmpAll) -or (Get-Item $tmpAll).Length -ne $Total) {
        Log "拼接后大小不符, 停止"
        "CONCAT_BAD" | Out-File (Join-Path $Dst "_status.txt") -Encoding utf8
        exit 1
    }
    Move-Item $tmpAll $File -Force
    Get-ChildItem $Dst -Filter "part0*" | Remove-Item -Force
    Log ("root file size = {0}" -f (Get-Item $File).Length)
}

Log "comparing keys"
$out2 = & $Py $Compare $BaseTE $File *>&1
$out2 | Out-File -FilePath $Log -Append -Encoding utf8
Log "done"
"DONE" | Out-File (Join-Path $Dst "_status.txt") -Encoding utf8

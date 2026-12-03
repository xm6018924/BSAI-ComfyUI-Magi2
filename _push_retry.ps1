$repo = "C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"
$log = Join-Path $repo "_push_retry.log"
Set-Location $repo

function Note($m) {
    $line = "[{0}] {1}" -f (Get-Date -Format "HH:mm:ss"), $m
    Add-Content -Path $log -Value $line -Encoding utf8
}

for ($i = 1; $i -le 60; $i++) {
    $out = git -c http.version=HTTP/1.1 -c http.postBuffer=524288000 push origin main 2>&1
    if ($LASTEXITCODE -eq 0) {
        Note "PUSH OK (try $i)"
        $out | Add-Content -Path $log -Encoding utf8
        break
    }
    Note ("try {0} failed: {1}" -f $i, ($out -join " | "))
    Start-Sleep -Seconds 60
}

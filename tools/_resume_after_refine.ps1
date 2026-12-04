# 等 backlog 精修跑完 -> 重排剩余分镜 -> 拉起守护
# 用途: 精修占用 GPU 期间不能让守护把 preview 任务排进来抢显存

$ErrorActionPreference = "Continue"
$Plugin    = "C:\BSAI\ComfyUI-BSAI_pro_v36_lig\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2"
$Py        = "C:\BSAI\ComfyUI-BSAI_pro_v36_lig\python\python.exe"
$RefineLog = "C:\BSAI\_upgrade_tmp\refine_backlog.log"
$QueuePy   = Join-Path $Plugin "_queue_remaining.py"
$Watchdog  = Join-Path $Plugin "tools\magi2_watchdog.ps1"
$Log       = "C:\BSAI\_upgrade_tmp\resume_after_refine.log"

function Log($m) {
    ("[{0}] {1}" -f (Get-Date -Format "MM-dd HH:mm:ss"), $m) | Out-File -FilePath $Log -Append -Encoding utf8
}

Log "waiting for refine backlog"

$idle = 0
while ($true) {
    $busy = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
              Where-Object { $_.CommandLine -match "_refine_backlog\.py" }).Count
    $tail = ""
    if (Test-Path $RefineLog) { $tail = (Get-Content $RefineLog -Tail 6 -ErrorAction SilentlyContinue) -join "`n" }
    if ($tail -match "elapsed\s+\d+s") { Log "refine finished"; break }
    if ($busy -eq 0) {
        $idle++
        if ($idle -ge 3) { Log "refine process gone without elapsed marker, continue anyway"; break }
    } else { $idle = 0 }
    Start-Sleep -Seconds 60
}

Log "queueing remaining segments"
& $Py $QueuePy *>> $Log
Log "queue submit done, starting watchdog"
Start-Process -FilePath "C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe" `
    -ArgumentList "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", $Watchdog `
    -WindowStyle Hidden
Log "watchdog started"

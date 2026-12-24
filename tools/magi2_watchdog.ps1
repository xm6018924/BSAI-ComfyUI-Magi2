# Magi-2 分镜渲染守护
# ================
#
# 开机/登录后自动跑, 每 3 分钟看一次现场, 负责四件事:
# 1. 8181 没起来 -> 用正确工作目录拉起 ComfyUI (bat 里是相对路径, 不设工作目录会秒退)
# 2. 8181 起来了但队列空、成品没出齐 -> 重新排队(skip_existing 自动跳过已完成块)
# 3. 有任务在跑但 WanGP 日志 30 分钟没动 -> 判定卡死, 杀掉 wgp 让当前块失败, 下一轮重排
# 4. 某分镜 A/B 两块都在 -> 自动拼 15 秒; 20 块全齐 -> 自动拼 150 秒成片
#
# 日志: ComfyUI\user\magi2_watchdog.log

$ErrorActionPreference = "Continue"

# 相对定位：本脚本位于 <Root>\ComfyUI\custom_nodes\BSAI-ComfyUI-Magi2\tools
$Tools  = $PSScriptRoot
$Plugin = Split-Path $Tools -Parent
$Comfy  = Split-Path $Plugin -Parent
$Root   = Split-Path $Comfy -Parent

$Bat       = Join-Path $Root "BSAI-Python3.13.12+pytorch2.11+Cu130-8181.bat"
$Py        = Join-Path $Root "python\python.exe"
$OutDir    = Join-Path $Comfy "output\magi2"
$WanOut    = Join-Path $Root "WanGP\outputs"
$QueuePy   = Join-Path $Plugin "_queue_remaining.py"
$AssemblePy= Join-Path $Plugin "_assemble_storyboards.py"
$CompassPy = Join-Path $Plugin "tools\_compass.py"
$DeghostPy = Join-Path $Plugin "tools\deghost.py"
$UserDir   = Join-Path $Comfy "user"
if (-not (Test-Path $UserDir)) { New-Item -ItemType Directory -Force -Path $UserDir | Out-Null }
$LogFile   = Join-Path $UserDir "magi2_watchdog.log"
$ArmFile   = Join-Path $UserDir "shutdown_armed.txt"
$NoShutFlag= Join-Path $UserDir "no_auto_shutdown.flag"
$PauseFlag = Join-Path $UserDir "magi2_pause_queue.flag"
$LockFile  = Join-Path $UserDir "magi2_watchdog.lock"
$Base      = "http://127.0.0.1:8181"
$FinalMp4  = Join-Path $OutDir "storyboard10_full_150s.mp4"
$ShutdownDelaySec = 1200   # 全部渲染+拼片完成后 20 分钟关机(要求: 半小时内)

function Log($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format "MM-dd HH:mm:ss"), $msg
    $line | Out-File -FilePath $LogFile -Append -Encoding utf8
}

function ComfyUp {
    try {
        $r = Invoke-WebRequest -Uri "$Base/system_stats" -TimeoutSec 6 -UseBasicParsing
        return ($r.StatusCode -eq 200)
    } catch { return $false }
}

function QueueCount {
    try {
        $q = (Invoke-WebRequest -Uri "$Base/queue" -TimeoutSec 8 -UseBasicParsing).Content | ConvertFrom-Json
        return @($q.queue_running).Count + @($q.queue_pending).Count
    } catch { return -1 }
}

function StartComfy {
    if (-not (Test-Path $Bat)) { Log "找不到启动脚本 $Bat"; return }
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$Bat`"" -WorkingDirectory $Root -WindowStyle Minimized
    Log "已拉起 ComfyUI(工作目录=$Root)"
}

function StopWgp {
    $killed = 0
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -match "wgp\.py" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $killed++ }
    Log "杀掉 $killed 个 wgp 进程"
}

function FinalsCount {
    if (-not (Test-Path $OutDir)) { return 0 }
    return @(Get-ChildItem $OutDir -Filter "batch_ST*.mp4" -ErrorAction SilentlyContinue |
             Where-Object { $_.Name -notlike "*__dg.mp4" }).Count
}

function DeghostReady {
    # 每块精修片先过一遍"去叠影"后处理(deghost.py), 产出 *__dg.mp4;
    # 拼片只用 __dg 版, 保证 15 秒片段/150 秒总片里没有半透明重边。
    if (-not (Test-Path $DeghostPy)) { return }
    $raw = @(Get-ChildItem $OutDir -Filter "batch_ST*.mp4" -ErrorAction SilentlyContinue |
             Where-Object { $_.Name -notlike "*__dg.mp4" -and ((Get-Date) - $_.LastWriteTime).TotalSeconds -gt 90 })
    if ($raw.Count -eq 0) { return }
    foreach ($f in $raw) {
        $dg = Join-Path $OutDir ($f.BaseName + "__dg.mp4")
        if (Test-Path $dg) { continue }
        Log ("去叠影 " + $f.Name)
        & $Py $DeghostPy $f.FullName *>> $LogFile
    }
}

function NewestWanLogAge {
    try {
        $f = Get-ChildItem $WanOut -Filter "comfy_magi2_*.log" -ErrorAction SilentlyContinue |
             Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $f) { return -1 }
        return ((Get-Date) - $f.LastWriteTime).TotalMinutes
    } catch { return -1 }
}

function AssembleReady {
    if (-not (Test-Path $OutDir)) { return }
    for ($i = 1; $i -le 10; $i++) {
        $nn = "ST{0:D2}" -f $i
        $sb = Join-Path $OutDir ("storyboard{0:D2}_15s.mp4" -f $i)
        if (Test-Path $sb) { continue }
        $a = @(Get-ChildItem $OutDir -Filter "batch_${nn}_A_*.mp4" -ErrorAction SilentlyContinue)
        $b = @(Get-ChildItem $OutDir -Filter "batch_${nn}_B_*.mp4" -ErrorAction SilentlyContinue)
        if ($a.Count -gt 0 -and $b.Count -gt 0) {
            & $Py $AssemblePy $nn *>> $LogFile
            Log ("拼片 {0} -> {1}" -f $nn, (Split-Path $sb -Leaf))
        }
    }
    $final = Join-Path $OutDir "storyboard10_full_150s.mp4"
    if (-not (Test-Path $final) -and (FinalsCount) -ge 20) {
        & $Py $AssemblePy *>> $LogFile
        Log "20 块全齐, 已拼 150 秒成片"
    }
}

# ---- 单实例(文件独占锁, 比扫命令行可靠) ----
try {
    $script:LockFs = [System.IO.File]::Open($LockFile, 'OpenOrCreate', 'ReadWrite', 'None')
} catch {
    Log "已有守护在跑, 退出"
    exit
}

Log "守护启动 pid=$PID"

$StallMinutes = 30
$BootWaitLoop = 0

while ($true) {
    try {
        $finals = FinalsCount
        DeghostReady    # 新落盘的块先去掉叠影帧, 再拼
        AssembleReady   # 先把已经齐的拼掉

        if ($finals -ge 20) {
            $storyDone = 0
            for ($i = 1; $i -le 10; $i++) {
                if (Test-Path (Join-Path $OutDir ("storyboard{0:D2}_15s.mp4" -f $i))) { $storyDone++ }
            }
            $hasFinal = Test-Path $FinalMp4
            $busy = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
                      Where-Object { $_.CommandLine -match "wgp\.py|_quicktest|_refine_one" }).Count
            if ($storyDone -ge 10 -and $hasFinal -and $busy -eq 0) {
                if (Test-Path $NoShutFlag) {
                    Log "20 块+10 片段+总片齐全, 但存在免关机标志 -> 不关机"
                    break
                }
                if (-not (Test-Path $ArmFile)) {
                    & shutdown.exe /s /t $ShutdownDelaySec /c "Magi-2 全部渲染完成, $([int]($ShutdownDelaySec/60)) 分钟后关机"
                    Set-Content -Path $ArmFile -Value (Get-Date -Format "yyyy-MM-dd HH:mm:ss") -Encoding utf8
                    Log "全部渲染完成(20 块 + 10 片段 + 150 秒总片) -> 已排定 $([int]($ShutdownDelaySec/60)) 分钟后关机; 需要取消就 shutdown /a"
                } else {
                    Log "关机此前已排定, 保持"
                }
                break
            }
            Log ("20 块齐, 但收尾未完成(15秒片段 {0}/10, 总片 {1}, 渲染进程 {2}), 等待拼片" -f $storyDone, $hasFinal, $busy)
            Start-Sleep -Seconds 180
            continue
        }

        if (-not (ComfyUp)) {
            $BootWaitLoop++
            if ($BootWaitLoop -eq 1) {
                Log "8181 不通, 拉起 ComfyUI (成品 $finals/20)"
                StartComfy
            } elseif ($BootWaitLoop -ge 12) {
                # 12 轮(~36 分钟)还没起来, 再拉一次
                Log "等了 ~36 分钟仍不通, 再拉一次"
                StartComfy
                $BootWaitLoop = 0
            }
            Start-Sleep -Seconds 180
            continue
        }
        $BootWaitLoop = 0

        $qc = QueueCount
        if ($qc -lt 0) {
            Log "队列读取失败, 下一轮再试"
        } elseif ($qc -eq 0) {
            if (Test-Path $PauseFlag) {
                # 人工暂停(改稿/验证渲染期间不自动排队)
            } else {
                Log "队列空, 重新排队 (成品 $finals/20)"
                & $Py $QueuePy *>> $LogFile
            }
        } else {
            $age = NewestWanLogAge
            if ($age -ge $StallMinutes) {
                Log ("WanGP 日志 {0:N0} 分钟没动, 判定卡死 -> 杀 wgp" -f $age)
                StopWgp
            } elseif ($age -ge 0) {
                # 正常推进, 不刷屏
            }
        }
    } catch {
        Log ("异常: " + $_.Exception.Message)
    }
    try { & $Py $CompassPy *>> $LogFile } catch { }
    Start-Sleep -Seconds 180
}


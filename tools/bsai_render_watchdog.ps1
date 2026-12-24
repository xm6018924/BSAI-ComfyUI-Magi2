# -*- coding: utf-8 -*-
# BSAI 渲染通用看门狗
# ==================
# 项目无关，只做三件事，不含旧项目的自动重排 / 去叠影 / 拼片 / 自动关机:
#   1. 探活 8181 /system_stats；连续 N 轮不通就脱离控制台重拉 ComfyUI。
#   2. 队列有任务在跑、但 WanGP worker 日志超过 StallMinutes 没动 -> 判卡死，杀 wgp 让当前块失败，下一轮由人工/批次节点按 skip_existing 续跑。
#   3. 队列空时不动作，不自动排队。
#
# 自启: 启动文件夹 BSAI-Magi2-Watchdog.cmd 登录后拉起本脚本（单实例锁）。
# 日志: ComfyUI\user\bsai_render_watchdog.log

$ErrorActionPreference = "Continue"

$Tools  = $PSScriptRoot
$Plugin = Split-Path $Tools -Parent
$Comfy  = Split-Path $Plugin -Parent
$Root   = Split-Path $Comfy -Parent
$Relaunch   = Join-Path $Root "BSAI-8181-relaunch.cmd"
$WanOut     = Join-Path $Root "WanGP\outputs"
$UserDir    = Join-Path $Comfy "user"
if (-not (Test-Path $UserDir)) { New-Item -ItemType Directory -Force -Path $UserDir | Out-Null }
$LogFile    = Join-Path $UserDir "bsai_render_watchdog.log"
$LockFile   = Join-Path $UserDir "bsai_render_watchdog.lock"
$Base       = "http://127.0.0.1:8181"

$PollSeconds    = 120    # 每轮间隔
$DownThreshold  = 2       # 连续不通几轮才重拉
$RelaunchCooldown = 600  # 两次重拉最小间隔(秒)，避免刷屏式重启
$StallMinutes  = 25      # 队列忙但日志停滞超过该分钟数 -> 杀 wgp

function Log($msg) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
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

function NewestWorkerLogAge {
    try {
        $f = Get-ChildItem $WanOut -Filter "comfy_magi2_*.log" -ErrorAction SilentlyContinue |
             Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if (-not $f) { return -1 }
        return ((Get-Date) - $f.LastWriteTime).TotalMinutes
    } catch { return -1 }
}

function StartComfy {
    if (-not (Test-Path $Relaunch)) { Log "找不到重拉脚本 $Relaunch"; return }
    Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "`"$Relaunch`"" `
                  -WorkingDirectory $Root -WindowStyle Minimized
    Log "已脱离控制台重拉 ComfyUI (工作目录=$Root)"
}

function StopWgp {
    $killed = 0
    Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -match "wgp\.py" } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; $killed++ }
    Log "杀掉 $killed 个 wgp 进程(当前块判失败，待续跑)"
}

# ---- 单实例(文件独占锁) ----
try {
    $script:LockFs = [System.IO.File]::Open($LockFile, 'OpenOrCreate', 'ReadWrite', 'None')
} catch {
    Log "已有看门狗在跑，退出"
    exit
}

Log "看门狗启动 pid=$PID (poll=${PollSeconds}s, down=${DownThreshold}, stall=${StallMinutes}min)"

$downStreak = 0
$lastRelaunch = [DateTime]::MinValue

while ($true) {
    try {
        if (-not (ComfyUp)) {
            $downStreak++
            if ($downStreak -ge $DownThreshold) {
                $since = ((Get-Date) - $lastRelaunch).TotalSeconds
                if ($since -ge $RelaunchCooldown) {
                    StartComfy
                    $lastRelaunch = Get-Date
                } else {
                    Log ("8181 不通，距上次重拉 {0:N0}s，冷却中" -f $since)
                }
            } else {
                Log ("8181 不通(第 $downStreak/$DownThreshold 轮)")
            }
            Start-Sleep -Seconds $PollSeconds
            continue
        }
        $downStreak = 0

        $qc = QueueCount
        if ($qc -lt 0) {
            Log "队列读取失败，下一轮再试"
        } elseif ($qc -eq 0) {
            # 队列空：不自动排队，等待人工/批次提交
        } else {
            $age = NewestWorkerLogAge
            if ($age -ge 0 -and $age -ge $StallMinutes) {
                Log ("worker 日志 {0:N0} 分钟没动(队列 {1})，判定卡死 -> 杀 wgp" -f $age, $qc)
                StopWgp
            }
        }
    } catch {
        Log ("异常: " + $_.Exception.Message)
    }
    Start-Sleep -Seconds $PollSeconds
}

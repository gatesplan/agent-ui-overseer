# Overseer 서버를 다시 띄운다. 패널 탭 안의 에이전트도 쓸 수 있다
#   pwsh scripts/restart_server.ps1           서버만 다시 띄운다. 탭의 claude 는 보관 프로세스에서 하던 일을 이어 가고 새 서버가 다시 붙는다. 기다리지 않는다
#   pwsh scripts/restart_server.ps1 -Tabs     서버만 다시 띄운 뒤 탭마다 쉴 때 하나씩 이어서 다시 띄운다. 패널 도구(MCP)나 세션 시작 때 넣는 규약을 고쳤을 때
#   pwsh scripts/restart_server.ps1 -Full     보관 프로세스까지 다시 띄운다. 모든 탭과 치프·태스크 세션이 쉴 때까지 기다렸다가 멈추고, 떠 있던 탭을 이어서 띄운다
#                                             보관 프로세스 쪽 코드(l2/pty_host, l1/pty_session, l0/pty_wire), pywinpty, 파이썬 판을 바꿨을 때
#   pwsh scripts/restart_server.ps1 -DryRun   멈추지 않고 탭, 서버와 보관 프로세스, 시작 방식만 점검해 기록한다
#   pwsh scripts/restart_server.ps1 -WhileStopped scripts/migrate_item_ids.py   서버가 멈춘 동안 그 파이썬 스크립트를 돌린다(DB 이전 등). 상대 경로는 저장소 기준
#                                             .venv 를 다시 만드는 일(파이썬 판 바꾸기)은 보관 프로세스도 멈춰야 하니 -Full 과 함께 쓴다
# 진행은 ~/.overseer/logs/restart.log. 예약하고 바로 끝난다
#
# 패널 탭 안에서 부른 프로세스는 서버를 멈출 때 같이 죽는다. 그래서 WMI 로 서버와 무관한 프로세스를 띄워 거기서 한다(-Detached)
# 서버만: 멈춘다(보관 프로세스와 그 아래 claude 는 건드리지 않는다) → 다시 띄운다 → 다시 붙지 못한 탭만 이어서 띄운다
# 전체: 치프·태스크에 새 세션과 글 넣기를 멈추게 하고(/api/work/hold), 모든 탭이 working/attention 이 아니고 치프·태스크 세션도 턴을 돌지 않는 상태가
#       -Quiet 초(기본 5) 이어질 때까지 기다린다(최대 30분) → 서버와 보관 프로세스를 멈춘다 → 다시 띄운다 → 떠 있던 탭을 이어서 띄운다
#       치프·태스크 세션은 다시 띄운 서버가 넣을 글이 생길 때 같은 대화로 이어서 띄운다
# 지금 서버가 보관 프로세스를 쓰지 않는 판(/api/health 에 host 가 없다)이면 -Full 로 한다. 그 서버는 claude 터미널을 직접 쥐고 있어 멈추면 같이 꺼진다
# 작업 스케줄러에 Overseer 작업이 있으면 그것으로 멈추고 띄운다. 없으면 프로세스를 끝내고 `uv run overseer` 를 창 없이 띄운다
# WMI 로 띄운 프로세스에서는 CIM 호출이 실패하므로 그쪽에서는 CIM 을 쓰지 않는다(netstat, Get-Process, schtasks)
# PowerShell 7 이 필요하다. Windows PowerShell 5.1 의 Get-Process 에는 Parent 가 없어 서버 프로세스 트리를 못 찾는다
#Requires -Version 7.0
param([switch]$DryRun, [switch]$Detached, [switch]$Full, [switch]$Tabs, [int]$Port = 47310, [string]$WhileStopped = '', [int]$Quiet = 5)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
# 이 컴퓨터의 패널 기록 폴더. 서버 기본값과 같다(OVERSEER_DATA, 없으면 ~/.overseer). WMI 로 띄운 쪽은 환경변수를 물려받지 않아 ~/.overseer
$data = if ($env:OVERSEER_DATA) { $env:OVERSEER_DATA } else { Join-Path $HOME '.overseer' }
New-Item -ItemType Directory -Force (Join-Path $data 'logs') | Out-Null
$log = Join-Path $data 'logs\restart.log'
$api = "http://127.0.0.1:$Port/api/tabs"
$task = 'Overseer'

if (-not $Detached) {
    $pwsh = (Get-Process -Id $PID).Path
    $run = if ($WhileStopped) { " -WhileStopped `"$WhileStopped`"" } else { '' }
    $cmd = "`"$pwsh`" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" -Detached -Port $Port -Quiet $Quiet$(if ($DryRun) { ' -DryRun' })$(if ($Full) { ' -Full' })$(if ($Tabs) { ' -Tabs' })$run"
    # 기본 터미널이 Windows Terminal 이면 콘솔이 그쪽 창으로 넘어가 -WindowStyle Hidden 이 듣지 않는다. 숨김(SW_HIDE)으로 시작하면 넘기지 않고 숨은 콘솔에서 돈다
    $startup = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }
    $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd; CurrentDirectory = $root; ProcessStartupInformation = $startup }
    if ($r.ReturnValue -ne 0) { Write-Error "재시작 프로세스를 띄우지 못함: $($r.ReturnValue)"; exit 1 }
    Write-Output "$(if ($DryRun) { '점검' } else { '재시작' }) 예약됨(PID $($r.ProcessId)). 진행: $log"
    exit 0
}

function Log($m) { Add-Content -Path $log -Value "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $(if ($DryRun) { '[점검] ' })$m" -Encoding utf8 }

function Health {
    try { return (Invoke-WebRequest "http://127.0.0.1:$Port/api/health" -UseBasicParsing -TimeoutSec 5).Content | ConvertFrom-Json } catch { return $null }
}

# 보관 프로세스(탭의 claude 터미널을 서버와 따로 열어 두는 프로세스). 연결 정보 파일의 프로세스가 살아 있으면 그 번호
function HostPid {
    $f = Join-Path $data 'pty_host.json'
    if (-not (Test-Path $f)) { return $null }
    try { $id = [int](Get-Content $f -Raw | ConvertFrom-Json).pid } catch { return $null }
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) { return $id }
    return $null
}

function Tabs {
    $raw = (Invoke-WebRequest $api -UseBasicParsing -TimeoutSec 5).Content
    $list = @($raw | ConvertFrom-Json)
    if ($list.Count -and -not $list[0].id) { throw "탭 목록을 읽지 못함: $($raw.Substring(0, [Math]::Min(200, $raw.Length)))" }
    return $list
}

# 치프·태스크 세션 가운데 턴을 도는 것이 있으면 true. 그 경로가 없는 예전 서버면 false
function WorkBusy {
    try { return [bool]((Invoke-WebRequest "http://127.0.0.1:$Port/api/work" -UseBasicParsing -TimeoutSec 10).Content | ConvertFrom-Json).busy } catch { return $false }
}

# 치프·태스크에 새 세션과 글 넣기를 멈추거나 푼다. 그 경로가 없는 예전 서버면 넘어간다
function WorkHold($on) {
    try { Invoke-WebRequest -Method Post "http://127.0.0.1:$Port/api/work/hold" -ContentType 'application/json' -Body (@{ hold = $on } | ConvertTo-Json) -UseBasicParsing -TimeoutSec 10 | Out-Null; return $true } catch { return $false }
}

function Up { try { Invoke-WebRequest $api -UseBasicParsing -TimeoutSec 3 | Out-Null; return $true } catch { return $false } }

function ServerPid {
    $line = netstat -ano | Select-String "127\.0\.0\.1:$Port\s+\S+\s+LISTENING\s+(\d+)" | Select-Object -First 1
    if ($line) { return [int]$line.Matches[0].Groups[1].Value }
}

# 서버를 띄운 맨 위 프로세스. uv run 이면 uv → overseer → python, 작업 스케줄러면 pythonw → pythonw
function ServerRoot($id) {
    $p = Get-Process -Id $id
    while ($p.Parent -and $p.Parent.ProcessName -match '^(python|pythonw|overseer|uv)$') { $p = $p.Parent }
    return $p.Id
}

function Descendants($top) {
    $all = Get-Process | ForEach-Object { [pscustomobject]@{ Id = $_.Id; Parent = $_.Parent.Id } }
    $ids = @($top); $i = 0
    while ($i -lt $ids.Count) { $ids += @($all | Where-Object { $_.Parent -eq $ids[$i] } | ForEach-Object Id); $i++ }
    return $ids
}

function HasTask { schtasks /Query /TN $task 2>$null | Out-Null; return $LASTEXITCODE -eq 0 }

function StartServer {
    if (HasTask) { schtasks /Run /TN $task | Out-Null }
    else { Start-Process -FilePath 'uv' -ArgumentList 'run', 'overseer', '--port', $Port -WorkingDirectory $root -WindowStyle Hidden }
}

try {
    $hosted = [bool](Health).host
    $all = $Full -or -not $hosted
    if (-not $Full -and -not $hosted) { Log '지금 서버는 보관 프로세스를 쓰지 않는 판이라 전체로 다시 띄운다' }
    Log "재시작 시작: $(if ($all) { '전체' } else { '서버만' })$(if ($Tabs) { ', 탭은 쉴 때 다시 띄움' })"
    $deadline = (Get-Date).AddMinutes(30)
    # 모든 탭이 Quiet 초 동안 이어서 쉬어야 멈춘다. 한 탭이 끝나자마자 다른 탭이 다음 입력을 받는 틈에 멈추지 않게
    $idleSince = $null
    if ($all -and -not $DryRun -and (WorkHold $true)) { Log '치프·태스크에 새 세션과 글 넣기를 멈춤' }
    while ($all -and -not $DryRun) {
        Start-Sleep 1
        $busy = @(Tabs | Where-Object { $_.status -in 'working', 'attention' })
        $work = WorkBusy
        if ($busy.Count -or $work) { $idleSince = $null }
        elseif (-not $idleSince) { $idleSince = Get-Date }
        if ($idleSince -and ((Get-Date) - $idleSince).TotalSeconds -ge $Quiet) { break }
        if ((Get-Date) -gt $deadline) {
            Log "작업 중인 탭이나 치프·태스크가 있어 그만둠: $(($busy | ForEach-Object { $_.id }) -join ',')$(if ($work) { ' 치프·태스크' })"
            WorkHold $false | Out-Null
            exit 1
        }
    }
    if ($all -and -not $DryRun) {
        Log "모든 탭이 $Quiet 초 동안 쉼"
        # 부른 에이전트의 마지막 응답 카드가 화면에 그려질 틈
        Start-Sleep 5
    }
    $list = Tabs
    $alive = @($list | Where-Object { $_.alive } | ForEach-Object { $_.id })
    Log "탭: $(($list | ForEach-Object { "$($_.id)=$($_.status)" }) -join ', ') / 떠 있던 탭: $($alive -join ',')"

    $server = ServerPid
    if (-not $server) { throw "포트 $Port 에 서버가 없다" }
    $top = ServerRoot $server
    $tree = Descendants $top
    $hostPid = HostPid
    $hostTree = if ($hostPid) { @(Descendants $hostPid) } else { @() }
    # 서버만 다시 띄울 때는 보관 프로세스와 그 아래 claude 를 정리 대상에서 뺀다. 서버가 띄운 보관 프로세스가 서버 아래에 잡혀 있을 수 있다
    if (-not $all) { $tree = @($tree | Where-Object { $_ -notin $hostTree }) }
    $byTask = HasTask
    Log "서버 $server, 맨 위 프로세스 $top, 정리 대상 $($tree.Count)개, 보관 프로세스 $(if ($hostPid) { "$hostPid (아래 $($hostTree.Count - 1)개)" } else { '없음' }), 시작 방식 $(if ($byTask) { "작업 스케줄러 $task" } else { 'uv run overseer' })"
    if ($DryRun) { Log '점검 끝'; exit 0 }

    if ($byTask) { schtasks /End /TN $task | Out-Null; Start-Sleep 3 }
    foreach ($id in $tree) { if (Get-Process -Id $id -ErrorAction SilentlyContinue) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue } }
    for ($i = 0; $i -lt 15 -and (ServerPid); $i++) { Start-Sleep 1 }
    if ($all -and $hostPid) {
        foreach ($id in $hostTree) { if (Get-Process -Id $id -ErrorAction SilentlyContinue) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue } }
        Log '보관 프로세스 멈춤'
    }
    Log '멈춤'
    # 실패해도 서버는 다시 띄운다. 결과는 로그로 본다
    if ($WhileStopped) {
        # uv run 이라 .python-version 이 바뀌었으면 여기서 .venv 를 그 판으로 다시 만든다. 서버가 멈춰 있어 파일이 잠겨 있지 않다
        $script = if ([IO.Path]::IsPathRooted($WhileStopped)) { $WhileStopped } else { Join-Path $root $WhileStopped }
        $out = (& uv run --project $root python $script 2>&1 | Out-String).Trim()
        Log "$WhileStopped 실행(종료코드 $LASTEXITCODE): $out"
    }

    for ($try = 1; $try -le 3; $try++) {
        StartServer
        for ($i = 0; $i -lt 30 -and -not (Up); $i++) { Start-Sleep 2 }
        if (Up) { break }
        Log "시작 응답 없음 ($try)"
        if ($byTask) { schtasks /End /TN $task | Out-Null }
        Start-Sleep 3
    }
    if (-not (Up)) { Log '시작 실패'; exit 2 }
    Log "시작됨 (서버 $(ServerPid), 보관 프로세스 $((Health).hostPid))"

    # 전체면 떠 있던 탭을 모두, 서버만이면 다시 붙지 못한 탭만 이어서 띄운다
    $resume = $alive
    if (-not $all) {
        $back = @(Tabs | Where-Object { $_.alive } | ForEach-Object { $_.id })
        $resume = @($alive | Where-Object { $_ -notin $back })
        Log "다시 붙은 탭: $(($alive | Where-Object { $_ -in $back }) -join ',') / 다시 붙지 못한 탭: $(if ($resume.Count) { $resume -join ',' } else { '없음' })"
    }
    # 탭마다 2초씩 띄워 띄운다. 같은 1초 안에 뜬 cmd 는 %RANDOM% 이 같아 conda activate 의 임시 파일(__conda_tmp_%RANDOM%.txt)이 겹쳐 실패한다
    $first = $true
    foreach ($id in $resume) {
        if (-not $first) { Start-Sleep 2 }
        $first = $false
        try { Invoke-WebRequest -Method Post "$api/$id/resume" -ContentType 'application/json' -Body '{}' -UseBasicParsing -TimeoutSec 30 | Out-Null; Log "이어서 띄움: $id" }
        catch { Log "이어서 띄우기 실패: $id $_" }
    }
    # 방금 이어서 띄운 탭은 새로 뜬 것이라 다시 띄우지 않는다
    if ($Tabs -and -not $all) {
        foreach ($id in @($alive | Where-Object { $_ -notin $resume })) {
            try { Invoke-WebRequest -Method Post "$api/$id/relaunch" -UseBasicParsing -TimeoutSec 10 | Out-Null; Log "쉴 때 다시 띄우기 요청: $id" }
            catch { Log "다시 띄우기 요청 실패: $id $_" }
        }
        try { Invoke-WebRequest -Method Post "http://127.0.0.1:$Port/api/work/relaunch" -UseBasicParsing -TimeoutSec 10 | Out-Null; Log '치프·태스크 세션도 쉴 때 다시 띄우기 요청' }
        catch { Log "치프·태스크 다시 띄우기 요청 실패: $_" }
    }
    Log '완료'
} catch {
    Log "오류: $_"
    # 멈춘 뒤 오류가 났으면 서버만이라도 다시 띄운다
    if (-not $DryRun -and -not (Up)) { StartServer; Log '오류 뒤 시작 시도' }
}

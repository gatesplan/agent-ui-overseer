# 설치 안내 (에이전트용)

이 문서를 읽은 에이전트가 사용자의 Windows 컴퓨터에 Overseer 를 설치하고 실행할 수 있게 쓴다. 순서대로 따른다.

## 0. 요구 사항

- Windows 10/11. macOS, Linux 는 지원하지 않는다(PTY 가 pywinpty/ConPTY 기반)
- Claude Code CLI: `claude` 명령이 PATH 에 있고 로그인되어 있어야 한다
- Gemini 모델을 쓸 때만: Antigravity CLI(`agy` 명령)가 PATH 에 있고 로그인되어 있어야 한다. 없으면 모델 메뉴에 Gemini 묶음이 안 나올 뿐이다
- [uv](https://docs.astral.sh/uv/), git
- 저장소에서 쓸 때: PowerShell 7 이상(`pwsh` 명령). 서버 재시작 스크립트 `scripts/restart_server.ps1` 이 쓴다. Windows 기본 PowerShell 5.1 로는 돌지 않는다. 없으면 `winget install Microsoft.PowerShell`
- 인터넷: 화면이 xterm.js 와 글꼴을 CDN 에서 받는다
- 모듈 패널은 ln 구조 프로젝트의 모듈 지도를 `lnt map --json` 으로 받는다. `lnt`(ff-lntools)는 의존성이라 `uv sync` 로 같은 환경에 설치되고, 패널은 그것을 먼저 쓴다. 없으면 `OVERSEER_LNT`, 그다음 PATH 의 `lnt`

## 1. 설치

쓰기만 할 때는 도구로 설치한다.

```bash
uv tool install git+https://github.com/gatesplan/agent-ui-overseer
overseer-setup
```

고치면서 쓸 때는 저장소를 받는다. 명령은 `uv run` 을 붙여 같다(`uv run overseer-setup`, 또는 `uv run python scripts/setup.py`).

```bash
git clone https://github.com/gatesplan/agent-ui-overseer
cd agent-ui-overseer
uv sync
uv run overseer-setup
```

`overseer-setup` 은 Claude Code 전역 설정(`~/.claude/settings.json`)에 훅 5개(SessionStart, UserPromptSubmit, Stop, StopFailure, Notification)를 등록하고 점검한다. 예전에 건 PermissionRequest 훅은 지운다. 권한 확인은 터미널에서 답하고, 패널은 확인을 기다린다는 알림만 띄운다.
StopFailure(API 오류로 끝난 턴)는 Claude Code 2.1.78 이상에만 건다. 그 전 판은 모르는 훅 이름이 있으면 설정 파일 전체를 무시한다.
설치를 갱신(`uv tool upgrade project-overseer` 나 git pull)한 뒤에도 다시 실행한다. 훅이 늘었을 수 있다.
agy 는 전역 설정에 걸 것이 없다. 패널 훅과 MCP 는 agy 탭을 띄울 때마다 그 실행에만 붙인다. `overseer-setup` 은 `agy` 명령이 있는지와 판만 점검하고, 없어도 실패로 치지 않는다.
마지막 줄이 `준비 완료` 면 끝이다. `실패` 가 있으면 아래 문제 해결을 본다. 점검만: `overseer-setup --check`

사용자에게 알린다.
- 전역 설정에 훅을 등록했다. 훅은 Overseer 가 띄운 세션에서만 동작하고 다른 Claude Code 세션에서는 바로 끝난다(수십 ms)
- 원래 설정은 `~/.claude/settings.json.bak-overseer` 에 남겼다
- 훅은 설치한 환경의 python 과 훅 스크립트를 절대 경로로 가리킨다. 저장소 폴더를 옮기거나 다른 방식으로 다시 설치하면 `overseer-setup` 을 다시 실행한다
- 서버를 켜면 디렉터 세션(오버시어 페이지에서 다루는 claude 세션)이 하나 더 뜬다. 쓰지 않으려면 `overseer --no-director` 로 켠다
- agy 탭을 쓰면 그 프로젝트에 `AGENTS.md`(git 제외 목록에 넣는다), 사용자 폴더에 `~/.gemini/GEMINI.md` 가 생긴다. 각각 `CLAUDE.md` 의 사본이다

## 2. 실행

```bash
overseer          # 저장소에서는 uv run overseer
```

서버다. 끝나지 않으니 별도 터미널이나 백그라운드로 띄우고 브라우저에서 http://127.0.0.1:47310/ 을 연다.

| 옵션 | 뜻 |
|---|---|
| `--port N` | 포트 (기본 47310) |
| `--projects DIR` | 새 세션 창에 보일 프로젝트 루트. 여러 번 줄 수 있다. 환경변수 `OVERSEER_PROJECTS`(`;` 구분)로도 된다. 없으면 드라이브마다 루트의 `Projects` 폴더(`C:\Projects` 등) |
| `--work-root DIR` | 치프 세션을 띄울 폴더(프로젝트들이 모인 폴더). 환경변수 `OVERSEER_WORK_ROOT` 로도 된다. 없으면 위 프로젝트 루트의 첫 폴더 |
| `--claude-args "..."` | 새 탭의 CLI 에 붙일 인자. 나중에 agy 로 바꾼 탭에도 그대로 붙으니 agy 탭을 쓸 때는 두 CLI 가 함께 받는 인자만 쓴다 |
| `--no-director` | 디렉터 세션을 띄우지 않는다 |
| `--data DIR` | 이 컴퓨터의 패널 기록 폴더. 기본은 환경변수 `OVERSEER_DATA`, 없으면 `~/.overseer` |

- Overseer 가 띄우는 세션(claude, agy)은 서버를 띄운 셸의 환경(PATH, conda 등)을 물려받는다. 사용자가 평소 claude 를 쓰는 셸에서 띄운다
- 프로젝트마다 다른 환경이 필요하면 실행 환경 한 줄(예: `conda activate py314`)을 정한다. 탭을 열 때 CLI 보다 먼저 실행된다. 새 세션 창이나 터미널 머리줄의 `환경` 단추에서 정하고, 프로젝트의 `.overseer/launch.json` 에 남는다
- 탭의 세션은 보관 프로세스(탭들의 터미널과 치프·태스크 세션을 서버와 따로 열어 두는 작은 프로세스)에서 돈다. 서버가 켜질 때 없으면 띄우고, 서버를 꺼도 남는다. 서버를 다시 켜면 탭이 떠 있던 세션에 다시 붙는다
  - 보관 프로세스까지 꺼지면(컴퓨터를 다시 켰을 때 등) 탭이 "세션 꺼짐" 으로 돌아오고 `이어서 띄우기` 로 마지막 대화를 잇는다(claude 는 `--resume`, agy 는 `--conversation`)
  - 연결 정보는 `~/.overseer/pty_host.json`, 로그는 `~/.overseer/logs/pty_host.log`
- 다시 띄우기: `pwsh scripts/restart_server.ps1`. 서버와 무관한 프로세스에서 돌아 패널 탭 안의 에이전트가 불러도 된다. 작업 스케줄러에 `Overseer` 작업이 있으면 그것으로 띄우고, 없으면 `uv run overseer` 를 창 없이 띄운다. 진행은 `~/.overseer/logs/restart.log`, 멈추지 않고 점검만 할 때는 `-DryRun`

  | 옵션 | 다시 띄우는 것 | 쓸 때 |
  |---|---|---|
  | (없음) | 서버만. 기다리지 않고, 일하던 탭도 끊기지 않는다 | 서버 코드를 고쳤을 때 |
  | `-Tabs` | 서버, 그리고 탭마다 쉴 때 하나씩 이어서 다시 띄운다 | 패널 도구(MCP)나 세션 시작 때 넣는 규약을 고쳤을 때 |
  | `-Full` | 서버와 보관 프로세스. 모든 탭이 5초 동안 이어서 쉴 때까지 기다리고(`-Quiet <초>`), 떠 있던 탭을 이어서 띄운다 | 보관 프로세스 쪽 코드(`l2/pty_host`, `l1/pty_session`, `l0/pty_wire`), pywinpty, 파이썬 판을 바꿨을 때 |

  - 화면 파일(`web/`)은 새로고침, 훅은 다음 사건부터 바로 바뀌어 다시 띄우지 않아도 된다
  - 지금 떠 있는 서버가 보관 프로세스를 쓰지 않는 예전 판이면 옵션과 상관없이 `-Full` 로 한다
- 프로젝트 기록(사안, 결정, 보존 기록, 책임 이력)은 각 프로젝트의 `.overseer/` 에 쌓인다. 폴더 안 `.gitignore` 로 git 에서 스스로 빠진다
- 이 컴퓨터의 패널 상태는 `~/.overseer/` 에 쌓인다(훅 기록 JSONL, `overseer.db`, 로그). 예전 판처럼 저장소의 `data/` 에 있으면 `pwsh scripts/restart_server.ps1 -WhileStopped scripts/move_data_home.py` 로 옮긴다

## 3. 사용 요령 (사용자에게 전할 것)

- `+` 로 폴더를 고른다. 검색, 목록에 없는 이름은 새 폴더 만들기, 드라이브 문자로 시작하는 전체 경로는 그 경로 열기
- `--dangerously-skip-permissions` 는 새 세션 창에서 고른다(기본 켬). 켜도 Claude 는 위험한 명령은 확인을 받는다. 나중에 agy 로 바꾼 탭에도 그대로 적용되고, agy 는 켜면 도구를 쓸 때 묻지 않는다
- 권한 확인처럼 터미널에서 응답해야 하는 확인이 뜨면 흐름 위에 `터미널 확인 필요` 띠가 뜨고 탭 점이 바뀐다. 띠의 `터미널 열기` 로 터미널 창을 열어 응답하면 사라진다. 패널에서 허용·거부하지 않는다
- 시작 확인 창(폴더 신뢰 등)은 터미널 창에서 한다. 새 탭은 터미널 창을 펼친 채 뜨고, 정상으로 시작하면 접힌다. 첫 입력은 패널의 지시 칸에서 해도 된다
- 모델 교체: 커맨드 패널 머리줄의 모델 단추. Claude Code 와 Antigravity(agy) 모델이 묶음으로 나온다
  - 고른 모델은 그 탭에 남고, 떠 있는 세션은 쉴 때 그 모델로 이어서 다시 띄운다
  - 같은 묶음 안에서 바꾸면 대화가 이어진다. 다른 묶음의 모델을 고르면 그 탭이 그 CLI 로 바뀌어 새 대화로 뜨고, 그 뒤로도 그 CLI 로 뜬다
  - 새 탭은 늘 claude 로 뜬다. Gemini 를 쓰려면 탭을 연 뒤 모델 메뉴에서 고른다
- agy 탭
  - 프로젝트의 `CLAUDE.md` 를 `AGENTS.md` 로, 사용자 `~/.claude/CLAUDE.md` 를 `~/.gemini/GEMINI.md` 로 복사해 읽는다. 띄울 때마다 원본과 맞추고, 패널이 만들지 않은 파일은 건드리지 않는다. 프로젝트의 `AGENTS.md` 는 그 저장소의 git 제외 목록(`.git/info/exclude`)에 넣는다
  - `터미널 확인 필요` 띠는 agy 가 터미널 창 제목에 붙이는 `needs you` 표시로 띄우고, 터미널에서 답해 표시가 빠지면 내린다(agy 에는 알림 훅이 없다)
  - 패널에서 연 폴더는 agy 가 신뢰 확인을 묻지 않는다. 그 실행에만 넘기고 agy 설정에는 남기지 않는다
  - 에포트는 모델 이름 끝의 단계(Low~XHigh)로 고른다. agy 묶음의 Claude 모델은 Antigravity 한도로 돈다
- 오버시어 페이지: 헤더의 `OVERSEER` 라벨을 누르면 열리고, 탭을 누르면 돌아간다. 디렉터 카드 아래의 커맨드 패널에서 디렉터의 응답 카드를 처리한다. 디렉터 카드의 아이콘 단추로 기억과 경험, 치프 목록을 펼치고, `DIRECTOR` 라벨을 누르면 목표가 뜬다
  - 디렉터에게 맡겨 두는 일을 시키면 디렉터가 치프를 만들어 맡기고, 치프는 프로젝트마다 태스크 세션(화면 없는 `claude -p`)을 열어 맡긴 뒤 보고한다. 치프는 `--work-root` 폴더에서, 태스크는 그 프로젝트 폴더에서 돈다
  - 디렉터는 작업도 입력도 없이 5분이 지나면 남긴 경험을 정리하고 맥락을 비운다
  - 디렉터, 치프, 태스크는 권한 확인 없이 돈다. 지금은 claude 로만 돈다
  - 스케쥴러와 팩토리 카드는 아직 예시다
- 신경망 패널: 좌측 패널을 `신경망` 으로 바꾸면 프로젝트의 `nnview/` 에 남긴 PyTorch 모델 도면을 그린다. 탭의 에이전트에게 모델 도면을 남기라고 하면 나타난다
- 응답이 사안 카드로 나오면 카드마다 처리(숫자키)와 의견을 고르고 Ctrl+Shift+Enter 로 보낸다. 카드 입력칸에서 Ctrl+Enter 는 다음 카드로
- Overseer 자신을 Overseer 안에서 고칠 때는 서버 코드를 고친 뒤 `scripts/restart_server.ps1` 로 다시 띄운다. 화면과 터미널 창만 잠깐 끊겼다가 다시 붙고, 그 세션은 하던 일을 이어 간다

## 4. 문제 해결

| 증상 | 조치 |
|---|---|
| `claude 명령` 실패 | Claude Code 를 설치하고 새 셸에서 다시 `overseer-setup --check` |
| 모델 메뉴에 Gemini 묶음이 없다 | 서버가 `agy` 를 찾지 못한다. agy 를 설치한 뒤 새 셸에서 서버를 다시 켠다 |
| `pwsh` 명령 실패, `#Requires` 오류 | PowerShell 7 이 없다. `winget install Microsoft.PowerShell` 후 새 셸에서 다시 |
| `uv sync` 가 `overseer.exe` 접근 거부 | Overseer 서버가 떠 있다. 서버를 끄고 다시 |
| `포트 47310` 실패 | 다른 프로그램이 쓰는 중. `uv run overseer --port 47320` |
| 터미널 창이 비어 있다 | CDN(cdn.jsdelivr.net) 접속 확인 |
| 터미널에 확인 창이 떴는데 `터미널 확인 필요` 띠가 안 뜬다 | 그 세션이 훅 등록 전에 떴거나 예전 서버가 띄운 것이다. `overseer-setup` 을 다시 실행하고 서버를 다시 켠 뒤 `이어서 띄우기` |
| 턴이 끝나도 카드가 안 생긴다 | `overseer-setup --check` 로 훅 확인. 로그 `~/.overseer/logs/capture_hook.log`. 응답이 규약(`### [질문] 제목`) 을 안 지키면 종합 의견 카드만 생긴다 |
| 세션 안에서 python 등이 엉뚱하게 잡힌다 | 서버를 띄운 셸의 환경을 물려받는다. 원하는 환경이 켜진 셸에서 서버를 다시 띄운다 |
| 새 세션 창에 폴더가 없다 | 드라이브 루트에 `Projects` 폴더가 없다. `--projects <폴더>` 로 정하거나, 이름을 입력해 만든다 |

로그: `~/.overseer/logs/overseer.log`(서버), `~/.overseer/logs/capture_hook.log`(훅)

## 5. 제거

```bash
overseer-setup --uninstall
uv tool uninstall project-overseer   # 도구로 설치했을 때
```

전역 설정에서 Overseer 훅만 지운다. 다른 훅과 설정은 그대로 둔다. 패널 기록은 `~/.overseer/`, 프로젝트 기록은 각 프로젝트의 `.overseer/` 에 남는다. 필요 없으면 지운다.

## 6. 개발할 때

- 코드 구조와 규칙은 `CLAUDE.md`, 방향은 `개발계획.md`, 패널의 동작과 기록 위치는 `docs/dev-guide.md`
- `.claude/settings.json` 의 훅은 Ln 구조 검사 도구(`lntools`, ff-lntools)를 부른다. 없으면 이 저장소를 고칠 때 훅 오류가 보인다. 도구를 설치하거나 그 훅을 지운다
- 테스트: `uv run pytest`
- 화면만 볼 때: `python scripts/serve_mock.py` → http://127.0.0.1:47311/ (목업 데이터)

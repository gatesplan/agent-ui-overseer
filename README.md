# agent-ui-overseer

CLI 코딩 에이전트(Claude Code, Antigravity CLI) 세션을 탭으로 다루고, 에이전트 응답을 사안 단위 카드로 쪼개 답변·보류·기각으로 처리하는 개인용 UI.

공식 CLI 바이너리를 그대로 띄우고 훅, 대화 기록, 터미널 출력만 읽는다. 구독 토큰을 꺼내거나 바이너리를 고치지 않는다.

## 설치와 실행

Windows 전용. Claude Code CLI, [uv](https://docs.astral.sh/uv/) 가 있어야 한다. Gemini 모델을 쓰려면 Antigravity CLI(`agy`)도 설치하고 로그인해 둔다. 자세한 절차, 옵션, 문제 해결, 제거는 [INSTALL.md](INSTALL.md).
에이전트에게 설치를 맡길 때는 이 저장소 주소와 함께 `INSTALL.md 를 따라 설치해 줘` 라고 하면 된다.

```bash
uv tool install git+https://github.com/gatesplan/agent-ui-overseer
overseer-setup   # 전역 훅 등록과 점검. 처음 한 번, 그리고 갱신할 때마다
overseer         # http://127.0.0.1:47310/
```

저장소에서 고치면서 쓸 때는 `uv sync` 뒤 `uv run overseer-setup`, `uv run overseer`.

## 쓰는 법

### 프로젝트 탭

- `+` 로 작업 폴더를 고르면 그 폴더에서 `claude` 가 뜬다. 목록은 드라이브 루트의 `Projects` 폴더(`--projects` 로 바꿀 수 있다)
- 턴이 끝나면 응답이 사안 카드로 나온다. 카드마다 처리를 고르고 `승인 및 작업`(Ctrl+Shift+Enter)을 누르면 전송 시안이 에이전트 입력으로 들어간다
- 시작 확인 창과 첫 입력은 오른쪽 터미널 창에서 한다
- 권한 확인을 비롯해 터미널에서 답할 확인이 뜨면 흐름 위에 `터미널 확인 필요` 띠가 뜬다. 답은 터미널 창에서 한다. 패널에서 허용·거부하지 않는다
- 응답의 `[D]`(결정 기록), `[W]`(용어) 사안을 승인하면 프로젝트별로 보존되고, 다음 세션 시작 때 에이전트에게 들어간다. 흐름 막대의 `기록` 에서 본다
- 패널 세션에는 MCP 서버 `overseer` 가 붙는다. 에이전트가 기록 이력, 근거, 지난 결정과 기각 사유를 찾아보고, 프로젝트 스펙을 읽고 고친다
- 탭의 세션은 서버와 따로 도는 보관 프로세스에 있다. 서버를 다시 켜도 세션이 끊기지 않는다. 컴퓨터를 다시 켜 세션이 꺼졌으면 `이어서 띄우기` 로 마지막 세션을 잇는다
- 턴마다 토큰 사용량을 훅 기록에 남긴다. 비교: `python scripts/token_report.py --days 7 --turns 5`

### 모델과 CLI 바꾸기

- 커맨드 패널 머리줄의 모델 단추를 누르면 Claude Code 모델과 Antigravity(agy) 모델이 묶음으로 나온다. 고른 모델은 그 탭에 남고, 세션이 쉴 때 그 모델로 다시 띄운다
- 같은 묶음 안에서 바꾸면 대화가 이어진다. 다른 묶음의 모델을 고르면 그 탭이 그 CLI 로 바뀌어 새 대화로 뜨고, 그 뒤로도 그 CLI 로 뜬다
- 탭 이름 옆에 그 탭이 쓰는 CLI(`claude`, `agy`)가 보인다. 헤더 맨 아래의 사용량 막대도 지금 탭이 쓰는 CLI 의 한도를 보인다

### Gemini(agy) 탭

- 쓰는 법은 Claude 탭과 같다. 사안 카드, 처리 보내기, 결정 기록, `overseer` MCP 가 그대로 된다
- 지침: 프로젝트의 `CLAUDE.md` 를 `AGENTS.md` 로, 사용자 `~/.claude/CLAUDE.md` 를 `~/.gemini/GEMINI.md` 로 복사해 agy 가 읽게 한다. 띄울 때마다 원본과 맞춘다. 패널이 만들지 않은 같은 이름의 파일은 건드리지 않는다
- 새 세션 창의 `--dangerously-skip-permissions`(기본 켬)가 agy 탭에도 적용된다. 켜면 agy 는 도구를 쓸 때 묻지 않는다
- 패널에서 연 폴더는 agy 가 신뢰 확인을 묻지 않는다. 그 실행에만 넘기고 agy 설정에는 남기지 않는다
- 에포트는 따로 고르지 않고 모델 이름 끝의 단계(Low~XHigh)로 고른다. agy 묶음의 Claude 모델은 Claude 구독이 아니라 Antigravity 한도로 돈다

### 오버시어 페이지와 디렉터

- 헤더의 `OVERSEER` 라벨을 누르면 탭 화면 대신 오버시어 페이지가 열린다. 탭을 누르면 돌아간다
- 서버가 켜질 때 디렉터 세션을 하나 띄운다(`--no-director` 로 끈다). 디렉터는 탭 줄에 없고 이 페이지의 디렉터 카드 아래 커맨드 패널에서 다룬다. 디렉터 카드에서 목표, 모델·에포트, 기억과 경험, 치프 목록을 본다
- 디렉터에게 맡겨 두는 일을 시키면, 디렉터가 치프(일을 나눠 받는 부서 세션)를 만들고 일을 맡긴다. 치프는 프로젝트마다 태스크 세션을 열어 맡기고 결과를 디렉터에게 보고한다. 치프와 태스크는 화면 없는 `claude -p` 로 돈다
- 디렉터는 작업도 입력도 없이 5분이 지나면 남긴 경험을 정리하고 맥락을 비운다. 맥락을 비운 뒤에도 앞 카드에 답할 수 있다
- 디렉터, 치프, 태스크는 사람이 보지 않는 동안에도 일을 이어 가도록 권한 확인 없이 돈다. 지금은 Claude 로만 돈다

### 좌측 패널

- 모듈 패널: ln 구조 프로젝트의 모듈 지도. 책임 한 줄을 고치거나 묻거나 새 책임 카드를 보낸다
- 스펙 패널: 프로젝트 루트의 `spec.json`. 고친 것이 보내기에 실려 에이전트에게 간다
- 신경망 패널: 프로젝트의 `nnview/` 에 남긴 PyTorch 모델 도면. 탭의 에이전트에게 모델 도면을 남기라고 하면 나타난다

## 구성

- `docs/item-protocol.md`: 에이전트에게 주는 사안 출력 규약. 패널 세션에는 시작 훅이 넣는다. 치프와 태스크 규약은 `docs/chief-protocol.md`, `docs/task-protocol.md`
- `scripts/capture_hook.py`: 훅. 세션 시작, 입력, 턴 끝을 `~/.overseer/captures/<탭 ID>.jsonl` 에 쌓는다
- `scripts/pty_host.py`: 보관 프로세스. 탭의 터미널과 치프·태스크 세션을 서버와 따로 열어 둔다
- `overseer-setup`(`l3/hook_installer`, 저장소에서는 `scripts/setup.py` 도 같다): 훅 등록, 점검, 제거
- 설치한 패키지에는 `web/`, 규약, 훅과 MCP 스크립트가 패키지 안 `_assets/` 로 들어간다(`l0/install_layout` 이 찾는다)
- `<프로젝트>/.overseer/`: 그 프로젝트의 세션 이력(`sessions/<번호>.jsonl`: 사안, 결정, 책임 변경)과 보존 기록(`records/D-3.md`). 폴더 안 `.gitignore` 로 git 에서 빠진다
- `~/.overseer/`: 이 컴퓨터의 패널 상태. `overseer.db`(탭과 탭이 쓰는 CLI·모델, 보낸 메시지, 작성 중 초안. SQLite), 디렉터 기록 `director/`, 맡긴 작업 `work/`, 로그 `logs/`
- `src/project_manager/`: 캡처, 저장, PTY, 서버 (Ln 구조). CLI 마다 다른 부분은 `l1/claude_code`, `l1/antigravity_cli` 에 있다
- `web/`: 화면. 턴을 기둥으로, 사안을 카드로 보인다. 서버 API 가 없으면 목업 모드(`python scripts/serve_mock.py`, 47311)

## 상태

개인용 제어 패널. 방향은 `개발계획.md`.

- 오버시어 페이지의 스케쥴러와 팩토리 카드는 아직 서버에 이어지지 않은 예시다
- macOS, Linux 지원은 없다. PTY(`l1/pty_session`)와 실행 명령(`l2/agent_tab`), 훅 경로(`l3/hook_installer`)를 운영체제별로 나누면 된다

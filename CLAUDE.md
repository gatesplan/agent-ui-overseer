# 프로젝트 프로토콜

## 구조 규칙

이 프로젝트는 ln-structure 를 따른다. 규칙과 해결 방법은 필요할 때 `.claude/for-agent-codingprotocol-ln-structure.md`(공통)와
`.claude/for-agent-codingprotocol-ln-structure-python.md`(파일 이름, 표면 파일, import 문법과 예시)를 읽는다.

`lnt check`, `lnt doc` 이 규칙과 문서를 검사한다. 훅이 편집마다 자동 실행하고, 위반 메시지에 해결 방법이 함께 나온다.

## 프로젝트 설명

여러 CLI 에이전트(Claude Code 등) 세션을 탭으로 다루고, 응답을 사안 단위 블록으로 쪼개 답변·보류·기각으로 처리하는 개인용 UI.
공식 CLI 바이너리를 그대로 띄우고 훅과 대화 기록만 읽는다. 구독 토큰을 꺼내거나 바이너리를 고치지 않는다.

- 개발 의도와 방향: `개발계획.md` (작업 전에 읽는다)
- 사안 출력 규약: `docs/item-protocol.md` (패널 세션에는 SessionStart 훅이 넣는다)
- 실행: `uv sync` 후 `uv run overseer` (http://127.0.0.1:47310/). 훅 등록과 점검은 `uv run overseer-setup` (전역 설정, 한 번). 설치 절차는 `INSTALL.md`
- 탭의 claude 터미널은 보관 프로세스(`scripts/pty_host.py`)가 서버와 따로 열어 둔다. 서버를 다시 띄워도 세션은 끊기지 않는다.
  다시 띄우기는 `pwsh scripts/restart_server.ps1`(서버만), `-Tabs`(패널 도구나 규약을 고쳤을 때), `-Full`(보관 프로세스 쪽 코드를 고쳤을 때). 표는 `INSTALL.md`
- 배포 이름은 `project-overseer`(import 이름은 `project_manager`). wheel 에는 `web/`, 규약, 훅·MCP 스크립트가 `project_manager/_assets/` 로 들어가고 `l0/install_layout` 이 찾는다
- 캡처: 훅 `scripts/capture_hook.py`(SessionStart, UserPromptSubmit, Stop, StopFailure, Notification) → `~/.overseer/captures/<탭 ID>.jsonl`. 패널이 띄운 세션(OVERSEER_TAB)에서만 동작.
  훅이 시간 초과로 남기지 못한 턴은 다음 Stop 이나 입력 대기 알림 때 대화 기록에서 되살린다(`source: recovered`)
- 사용량 막대: 서버가 시작할 때와 탭의 응답이 끝날 때마다 `claude -p` 를 헤드리스로 띄워 SDK 제어 요청 `get_usage` 로 /usage 의 한도 행을 받는다(`l0/plan_usage`). CLI 가 실험 기능으로 밝힌 요청이라 모양이 바뀌면 막대가 흐려지고 툴팁에 실패가 뜬다
- 모델 교체: 커맨드 패널 머리줄 톱니 옆 단추. 목록과 버전은 서버가 시작할 때와 새 탭을 띄울 때 `claude -p` 에 SDK 시작 요청 `initialize` 를 보내 받은 models 그대로다(`l0/model_catalog`). 고르면 그 탭에 남기고, 떠 있는 세션은 쉴 때 `--model <값>` 으로 이어서 다시 띄운다(그 탭에만 적용)
- 저장: 프로젝트 기록은 각 프로젝트의 `.overseer/`(git 에서 스스로 빠짐). `sessions/<번호>.jsonl` 에 사안, 결정, 책임 변경, `records/D-3.md` 에 보존 기록, `launch.json` 에 탭 실행 환경 한 줄.
  이 컴퓨터의 패널 상태는 `~/.overseer/`(`overseer.db`: 탭과 탭에서 고른 모델, 보낸 메시지, 초안. 캡처, 로그). 환경변수 `OVERSEER_DATA` 로 바꾼다. 세션 번호는 프로젝트 단위이고, 한 프로젝트에는 탭 하나만 연다
  디렉터 기록은 `~/.overseer/director/`(목표, 기억, 경험, 옵션만 든 설정, `chiefs/<이름>/` 치프 설정). 디렉터 세션은 `scripts/director_mcp.py` MCP 로만 읽고 쓴다.
  세션에는 목표, 기억, 치프 목록(이름, 모델·에포트, 맡은 일)만 넣고 경험은 도구로 찾게 한다. 오버시어 페이지는 `/api/director` 로 받아 그린다
- 디렉터 세션: 서버가 켜질 때 디렉터 폴더에서 띄운다(`--no-director` 로 끈다). 탭 줄에는 없고, 오버시어 페이지에서 디렉터 카드 아래로 커맨드 패널을 옮겨 다룬다.
  디렉터 설정의 모델·에포트는 실행 인자로 넘기고, 바뀌면 세션이 쉴 때 이어서 다시 띄운다. 터미널에 `/model` 을 치면 사용자 전역 기본 모델까지 바뀐다
- 치프·태스크: 디렉터가 맡긴 작업과 그 사이에 오가는 글은 `~/.overseer/work/`에 둔다. 서버가 치프 세션은 작업 폴더(`--work-root`, 이 컴퓨터는 D:\Projects)에, 태스크 세션은 그 프로젝트 폴더에 화면 없는 claude(`claude -p`)로 띄운다. 규약은 `docs/chief-protocol.md`, `docs/task-protocol.md`
- 스펙: 프로젝트 루트의 `spec.json`(git 으로 추적). 스펙 패널이 읽어 그리고, 바뀌면 1초 안에 다시 그린다. 칸은 `l0/project_spec` 이 받는 것만 쓴다(화면에 안 보이는 칸은 거부).
  사용자가 패널에서 개체를 고치거나(더블클릭) 자식을 더하거나 자식 없는 개체를 지우면 서버가 spec.json 에 쓰고, 보내기에 `[스펙 수정]` `[스펙 추가]` `[스펙 삭제]` 줄로 실어 에이전트에게 알린다(`docs/item-protocol.md`).
  에이전트는 overseer MCP 의 스펙 도구(`spec_view` 등, 개체 번호로)로 보고 고친다
  목업 `href` 는 아무 URL 이나 프로젝트 루트 기준 파일 경로(패널 서버가 `/api/tabs/<탭>/files/` 로 내준다)
- 신경망 도면: 프로젝트의 `nnview/<이름>.json`(git 으로 추적, 도면마다 파일 하나). 모델을 가진 프로젝트의 에이전트가 torch 가 있는 파이썬에서 `scripts/nn_record.py` 의 `record(model, *입력, name=, note=, root=)` 로 남긴다(쓰는 법은 파일 머리말).
  신경망 패널이 읽어 그리고, 바뀌면 1초 안에 다시 그린다. 손으로 고치지 않는다. 이 저장소의 `nnview/` 는 블록 모양을 보려고 만든 보기다
- 목업만 볼 때: `python scripts/serve_mock.py` (http://127.0.0.1:47311/)

## 추가 규칙

[프로젝트 특수 규칙이 있다면 여기에 작성]

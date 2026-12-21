---
sources:
  capture_hook.py: a932a2920ebf
---
# capture_hook

패널이 띄운 claude 세션의 훅 진입점. 실행 스크립트는 `scripts/capture_hook.py`, 등록, 점검, 제거는 `scripts/setup.py`(전역 설정).
스크립트는 환경변수 OVERSEER_TAB 이 없으면 import 전에 바로 끝난다. 다른 세션에는 영향이 없다.
저장 위치 `data/captures/<탭 ID>.jsonl`, 로그 `data/logs/capture_hook.log`.

## CaptureHook

### __init__
__init__(store_dir: str | Path, hooks: HookDialect, transcript: Transcript, protocol_path: str | Path | None = None, records: RecordStore | None = None, director: DirectorRecord | None = None, agent: str | None = None)
    agent: 훅을 건 에이전트 종류 이름. 세션 시작 기록에 남는다(AgentTab 이 이어서 띄울 대화를 고를 때 본다)
    hooks: 그 CLI 의 훅 규칙. 훅 입력을 패널 사건(HookEvent)으로 읽고, 세션 맥락에 넣을 글을 훅 출력으로 바꾼다.
    transcript: 그 CLI 의 기록 읽기. 파일 없는 것 하나를 받아 훅마다 open 으로 기록 파일을 연다.
    protocol_path: SessionStart 에 돌려줄 사안 규약 파일(docs/item-protocol.md).
    records: 결정 아카이브. 있으면 SessionStart 에 그 프로젝트(cwd)의 유효한 기록 목록을 규약 뒤에 붙인다. 스크립트는 SessionStart 일 때만 연다.

### Methods

run(hook_input: dict, tab_id: str, project: str | None = None) -> str
    raise OSError
    hook_input 은 훅 stdin JSON. 사건의 뜻은 hooks(HookDialect.read)가 정한다. 반환값은 훅 stdout 으로 쓴다(hooks.reply. 넣을 글이 없을 때의 출력도 그 CLI 규칙대로).
    아래 이름은 Claude Code 기준이다. agy 는 SessionStart(첫 입력 때 불린다), PreInvocation 첫 호출(입력), Stop(응답 글은 기록 파일에서 읽는다)이다.
    SessionStart: {event: session_start, source, cwd, agent, transcript_rows, records_seen} 기록. 규약 본문 반환(세션 컨텍스트에 들어간다)
    UserPromptSubmit: {event: prompt, prompt, records_seen} 기록. 이 세션이 받은 뒤 다른 탭에서 생긴 기록이 있으면 변경 고지를 돌려준다(입력과 함께 컨텍스트에 들어간다).
      records_seen 이 없는 세션(이 기능 전에 뜬 세션)은 지금 끝부터 센다
      그 세션의 시작 기록이 아예 없으면(시작 훅 실패) 규약과 기록 목록을 이 입력과 함께 넣고 {event: session_start, source: recovered} 를 남긴다
    Stop: {event: turn, source, text, preamble, items, prompts} 기록. 응답은 `last_assistant_message`(2.1.x) 우선, 없으면 transcript
      prompts: 이 턴이 실제로 받은 입력(Transcript.turn_prompts). 기록 파일이 없으면 None
      system_prompts: 이 턴에 전달된 시스템 입력(Transcript.turn_system_prompts, 예: 예약 깨우기). 입력 훅도 불려 prompt 로 남으니
        화면(TurnBuilder)이 이것으로 대기 입력을 지운다. 기록 파일이 없으면 None. 되살린 턴(recovered)에도 남긴다
      usage: 이 턴의 토큰 사용량 {model, calls, tools, input_tokens, cache_creation_input_tokens, cache_read_input_tokens, output_tokens}
      transcript_rows: 이 시점의 기록 파일 줄 수. 다음 턴은 이 뒤에서 시작한다(since). SessionStart 도 남긴다
      기록 파일 읽기가 실패해도 응답 기록은 남긴다(prompts, usage 는 None)
    Notification: {event: notification, message, kind} 기록. kind 는 notification_type(permission_prompt, idle_prompt …)
      tool_input 문자열은 INPUT_PREVIEW 자로 자른다. 받을 수 없으면 아무것도 기록하지 않고 빈 문자열(터미널 확인 창)
    모든 기록에 at, session_id 가 붙는다. 턴 조립은 TurnBuilder 몫.

## 설계 이유

- 훅은 예외를 삼키고 항상 0 으로 끝난다(스크립트 쪽). 캡처 실패가 에이전트 세션을 막으면 안 된다.
- 기록을 claude 세션이 아니라 패널 탭 단위로 모은다. /clear 로 세션 ID 가 바뀌어도 한 탭의 흐름으로 이어진다.
- Claude Code 바이너리나 인증은 건드리지 않는다. 훅 입력과 대화 기록만 읽는다.

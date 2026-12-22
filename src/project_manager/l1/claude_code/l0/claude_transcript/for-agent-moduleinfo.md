---
sources:
  claude_transcript.py: 555d0380bb6e
---
# claude_transcript

대화 기록 읽기(Transcript)의 Claude Code 구현. 대화 기록 JSONL(`~/.claude/projects/<proj>/<session>.jsonl`)에서 턴의 입력, 응답, 사용량, 고친 파일을 꺼낸다.
훅이 남기지 못한 끝난 턴도 찾는다.

## ClaudeTranscript

### __init__
__init__(path: str | Path | None = None)
    패널에 넣는 것은 파일 없이 만든다. 기록 파일마다 open 으로 만든다.

### Methods

open(path: str | Path) -> ClaudeTranscript | None
    그 기록 파일을 읽는 것. 파일이 없으면 None.

last_turn_text(since: int | None = None) -> str
    raise OSError
    since 는 쓰지 않는다. 작업 알림도 기록에 입력으로 남아 경계가 된다.
    마지막 사용자 프롬프트 뒤의 assistant text 블록을 빈 줄로 이어 반환한다.
    사용자 프롬프트 판정: type=user 이고 isMeta, isSidechain 이 아니며 tool_result 를 담지 않은 항목.
    thinking, tool_use 블록과 서브에이전트(isSidechain) 응답은 제외한다.
    파싱 안 되는 줄(기록 중 잘린 마지막 줄)은 건너뛴다.

turn_prompts(since: int | None = None) -> list[str] | None
    raise OSError
    since: 훅이 지난번에 남긴 기록 줄 수. 턴 시작은 마지막 turn_duration 다음과 since 중 늦은 쪽. 둘 다 없으면 앞선 응답이 없을 때만 처음부터.
    turn_duration 이 없는 Claude Code 버전에서 이전 응답이 있으면 경계를 몰라 None(호출하는 쪽이 입력 훅 기록으로 대신한다). 첫 턴이면 처음부터.
    이번 턴에 실제로 전달된 사용자 입력들. 직전 턴 끝(type=system, subtype=turn_duration) 뒤의 사용자 프롬프트다.
    Stop 훅 시점에는 이번 턴의 turn_duration 이 아직 기록되지 않아 이전 턴 끝이 경계가 된다.
    중단된 입력은 다음 턴에 함께 들어간다. `[Request interrupted …]` 표시는 뺀다.
    작업 중에 넣어 진행 중인 턴에 흡수된 입력(type=attachment, attachment.type=queued_command, commandMode=prompt)도 넣는다.
    이 입력은 last_turn_text 의 경계로 쓰지 않는다. 흡수 앞뒤 응답이 한 턴이다.
    시스템이 넣은 입력(origin.kind 가 human 이 아니거나 promptSource=system, 예: 백그라운드 작업 알림)은 넣지 않는다.
    흡수된 작업 알림(commandMode=task-notification)도 넣지 않는다. 작업 알림만으로 시작된 턴은 빈 목록이다.
    last_turn_text 의 경계로는 그대로 쓴다. 알림에 대한 응답만 그 턴의 텍스트다.
    입력 훅(UserPromptSubmit)은 작업 중 대기열에 넣는 순간 불려 어느 턴 입력인지 알 수 없어서 이것으로 정한다.

turn_system_prompts(since: int | None = None) -> list[str] | None
    raise OSError
    이번 턴에 전달된 시스템 입력의 글. 경계는 turn_prompts 와 같고, 모르면 None.
    type=user 이고 시스템이 넣은 줄(origin.kind 가 human 이 아니거나 promptSource=system)이다. isMeta 여도 넣는다.
    예약 깨우기(/loop wakeup)는 isMeta, promptSource=system 인 user 줄로 남는다. tool_result 줄은 뺀다.
    입력 훅은 이런 입력에도 불려 대기 입력으로 남는다. 패널이 이것으로 그 대기 입력을 지운다.

turn_usage(since: int | None = None) -> dict | None
    raise OSError
    이번 턴의 토큰 사용량 {model, calls, tools, input_tokens, cache_creation_input_tokens, cache_read_input_tokens, output_tokens}.
    한 응답이 여러 줄로 기록되므로 메시지 ID 로 한 번씩만 센다. 서브에이전트(isSidechain)는 뺀다. 경계는 turn_prompts 와 같다.

row_count() -> int
    raise OSError
    읽히는 기록 줄 수. 훅이 남겨 다음 턴의 since 로 쓴다.

import re
from typing import override

from .....l0.hook_dialect import HookDialect, HookEvent

# Claude Code 훅 이름 → 패널 사건
KINDS = {'SessionStart': 'start', 'UserPromptSubmit': 'prompt', 'Stop': 'stop', 'StopFailure': 'failure',
         'Notification': 'notice'}
# 시스템이 넣은 입력(백그라운드 작업 알림)의 시작. 입력 훅도 불리지만 사용자 입력이 아니다
SYSTEM_PROMPT_PREFIXES = ('<task-notification>',)
# 자동 압축 뒤 기록에 사용자 입력 대신 남는 요약문의 시작
COMPACT_SUMMARY_PREFIX = 'This session is being continued from a previous conversation'
# Claude Code 가 긴 붙여넣기를 감싸는 표시. 패널이 보낸 메시지가 이렇게 온다: <pasted_content id="71e1">…</pasted_content id="71e1">
PASTED = re.compile(r'<pasted_content(?: id="[^"]*")?>\n?(.*?)\n?</pasted_content(?: id="[^"]*")?>', re.S)
# 대화 기록에 사용자 입력처럼 남는 터미널 명령 줄(/clear, /model 등)과 그 출력
COMMAND = re.compile(r'<command-name>(.*?)</command-name>', re.S)
COMMAND_ARGS = re.compile(r'<command-args>(.*?)</command-args>', re.S)
COMMAND_OUTPUT_PREFIXES = ('<local-command-stdout>', '<local-command-stderr>')


# 훅 입출력과 입력 글 관례의 Claude Code 구현
# 세션 시작과 입력 훅은 표준 출력에 쓴 글을 그대로 세션 맥락에 넣는다
class ClaudeHooks(HookDialect):
    # 사건 이름이 없으면 턴 끝으로 본다(예전 판의 Stop 훅)
    @override
    def read(self, hook_input: dict) -> HookEvent:
        name = hook_input.get('hook_event_name') or 'Stop'
        return HookEvent(
            kind=KINDS.get(name, ''), name=name, session_id=hook_input.get('session_id') or 'unknown',
            cwd=hook_input.get('cwd'), source=hook_input.get('source'), prompt=hook_input.get('prompt') or '',
            # 2.1.x 의 Stop 훅은 마지막 응답을 직접 준다
            text=hook_input.get('last_assistant_message') or '', transcript=hook_input.get('transcript_path'),
            notice=hook_input.get('notification_type'), message=hook_input.get('message') or '',
            error=hook_input.get('error'), error_details=hook_input.get('error_details') or '')

    # 폴더 신뢰 같은 시작 확인 창이 닫히면 불린다
    @override
    def starts_on_launch(self) -> bool:
        return True

    # 터미널 확인은 Notification 훅(permission_prompt 등)으로 알린다
    @override
    def terminal_wait(self, title: str) -> str | None:
        return None

    @override
    def reply(self, event: HookEvent, context: str) -> str:
        return context

    @override
    def is_system(self, text: str) -> bool:
        return text.lstrip().startswith(SYSTEM_PROMPT_PREFIXES)

    @override
    def is_compact_summary(self, text: str) -> bool:
        return text.lstrip().startswith(COMPACT_SUMMARY_PREFIX)

    # 붙여넣기 감싸개를 벗긴다
    @override
    def unwrap(self, text: str) -> str:
        return PASTED.sub(lambda m: m.group(1), text).strip() if '<pasted_content' in text else text.strip()

    # 명령 줄은 다른 입력이 없을 때만 `/이름 인자` 로 남긴다. 명령이 연 턴(스킬 등)이 앞 턴에 붙지 않게
    @override
    def typed(self, prompts: list[str]) -> list[str]:
        typed, commands = [], []
        for p in prompts:
            text = p.lstrip()
            if text.startswith(COMMAND_OUTPUT_PREFIXES):
                continue
            # 예전 판은 <command-message> 를 먼저 적었다
            command = COMMAND.search(text) if text.startswith(('<command-name>', '<command-message>')) else None
            if command:
                args = COMMAND_ARGS.search(text)
                commands.append(f"{command.group(1).strip()} {args.group(1).strip() if args else ''}".strip())
                continue
            typed.append(self.unwrap(p))
        return typed or commands

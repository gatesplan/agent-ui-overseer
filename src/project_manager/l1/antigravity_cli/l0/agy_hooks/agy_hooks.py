import json
import re
from typing import override

from .....l0.hook_dialect import HookDialect, HookEvent

# agy 는 사용자를 기다리는 동안 창 제목 앞에 표시를 붙이고, 답하면 뺀다(권한 확인 등). 이 기다림을 알리는 훅은 없다
# 예: `⚑ 1 needs you · Antigravity CLI · PowerShell Get-Date Command`
NEEDS_YOU = re.compile(r'^\W*\d+\s+needs you\b')
APP_NAME = 'Antigravity CLI'


# 훅 입출력과 입력 글 관례의 Antigravity CLI(agy) 구현. 훅 입력 칸은 camelCase 다
# 사건: SessionStart 는 새 대화의 첫 입력 때(이어서 띄운 대화에서는 불리지 않는다), PreInvocation 은 모델을 부를 때마다
#   (invocationNum 0 이 턴의 시작, 그때 사용자 글이 lastUserInput 에 온다), Stop 은 턴 끝(응답 글이 없어 대화 기록에서 읽는다)
# 터미널에서 사용자를 기다린다는 알림 훅은 없다
# 세션 맥락에 넣을 글은 {"injectSteps": [{"systemMessage": {"systemMessage": 글}}]} 로 내보낸다. 넣을 글이 없어도 빈 JSON 을 낸다
class AgyHooks(HookDialect):
    @override
    def read(self, hook_input: dict) -> HookEvent:
        name = str(hook_input.get('hookEventName') or '')
        base = {'name': name, 'session_id': hook_input.get('conversationId') or 'unknown', 'cwd': hook_input.get('cwd'),
                'transcript': hook_input.get('transcriptPath')}
        if name == 'SessionStart':
            return HookEvent(kind='start', **base)
        if name == 'PreInvocation':
            # 0 은 JSON 에서 빠질 수 있다
            first = (hook_input.get('invocationNum') or 0) == 0
            return HookEvent(kind='prompt' if first else '', prompt=hook_input.get('lastUserInput') or '', **base)
        if name == 'Stop':
            error = str(hook_input.get('error') or '')
            if error:
                return HookEvent(kind='failure', error=hook_input.get('terminationReason') or 'error', error_details=error, **base)
            return HookEvent(kind='stop', **base)
        return HookEvent(kind='', **base)

    @override
    def starts_on_launch(self) -> bool:
        return False

    # 띠에는 표시와 앱 이름을 뺀 나머지(무엇을 기다리는지)를 쓴다
    @override
    def terminal_wait(self, title: str) -> str | None:
        found = NEEDS_YOU.match(title)
        if not found:
            return None
        rest = [part.strip() for part in title[found.end():].split('·')]
        return ' · '.join(part for part in rest if part and part != APP_NAME) or '터미널에서 답을 기다린다'

    @override
    def reply(self, event: HookEvent, context: str) -> str:
        if context and event.kind in ('start', 'prompt'):
            return json.dumps({'injectSteps': [{'systemMessage': {'systemMessage': context}}]}, ensure_ascii=False)
        return '{}'

    # 백그라운드 알림 같은 시스템 글은 사용자 입력이 아니라 시스템 메시지로 따로 남는다
    @override
    def is_system(self, text: str) -> bool:
        return False

    @override
    def is_compact_summary(self, text: str) -> bool:
        return False

    # 입력 훅(lastUserInput)과 대화 기록 읽기(AgyTranscript)가 이미 사용자가 친 글만 준다
    @override
    def unwrap(self, text: str) -> str:
        return text.strip()

    @override
    def typed(self, prompts: list[str]) -> list[str]:
        return [t for t in (self.unwrap(p) for p in prompts) if t]

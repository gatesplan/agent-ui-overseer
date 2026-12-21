from ...l0.install_layout import InstallLayout
from ...l1.antigravity_cli import AgyAccount, AgyHeadless, AgyHooks, AgyLaunch, AgySetup, AgyTranscript
from ...l1.claude_code import (ClaudeAccount, ClaudeHeadless, ClaudeHooks, ClaudeLaunch, ClaudeSetup,
                               ClaudeTranscript)
from .agent_kind import AgentKind


# 패널이 다루는 에이전트 종류 목록. 공급자 구현을 묶는 곳은 여기 한 곳이다
# 종류를 정하지 않은 탭(종류를 남기기 전에 연 탭)은 DEFAULT 로 본다
class AgentKinds:
    DEFAULT = 'claude'

    # claude, agy: 실행 명령. 시험에서 가짜 CLI 로 바꾼다
    # hook: 패널 훅 스크립트를 띄우는 명령. Claude Code 는 전역 설정에 걸고(overseer-setup), agy 는 띄울 때마다 붙이며 --agent agy 를 덧붙인다
    def __init__(self, claude: str = 'claude', agy: str = 'agy', hook: list[str] | None = None):
        hook = hook if hook is not None else InstallLayout().hook_command
        self._kinds = {
            'claude': AgentKind('claude', ClaudeLaunch(claude), ClaudeHooks(), ClaudeTranscript(), ClaudeHeadless(),
                                ClaudeAccount([claude]), ClaudeSetup()),
            'agy': AgentKind('agy', AgyLaunch(agy, [*hook, '--agent', 'agy']), AgyHooks(), AgyTranscript(), AgyHeadless(),
                             AgyAccount([agy]), AgySetup(agy)),
        }

    # 이름의 종류. 비었으면 DEFAULT. 모르는 이름이면 KeyError
    def get(self, name: str | None = None) -> AgentKind:
        return self._kinds[name or self.DEFAULT]

    def all(self) -> list[AgentKind]:
        return list(self._kinds.values())

    # 모든 종류의 CLI 프로세스 이름. 탭 아래에서 도는 셸 명령을 가릴 때 뺀다
    def process_names(self) -> frozenset[str]:
        return frozenset().union(*(k.launch.process_names() for k in self._kinds.values()))

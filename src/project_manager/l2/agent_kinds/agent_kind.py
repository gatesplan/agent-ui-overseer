from dataclasses import dataclass

from ...l0.account_probe import AccountProbe
from ...l0.agent_launch import AgentLaunch
from ...l0.agent_setup import AgentSetup
from ...l0.headless_dialect import HeadlessDialect
from ...l0.hook_dialect import HookDialect
from ...l0.transcript import Transcript


# 에이전트 종류 하나: 이름과, 패널이 그 CLI 와 주고받는 여섯 갈래의 구현
# 진입점이 여기서 필요한 갈래만 꺼내 각 모듈에 넣는다. 패널 모듈은 이 묶음을 받지 않는다
@dataclass(frozen=True)
class AgentKind:
    # 화면과 패널 기록에서 쓰는 이름(사용량·모델 목록의 키)
    name: str
    launch: AgentLaunch
    hooks: HookDialect
    transcript: Transcript
    headless: HeadlessDialect
    account: AccountProbe
    setup: AgentSetup

from abc import ABC, abstractmethod
from collections.abc import Callable


# CLI 가 패널과 함께 쓸 준비가 됐는지 점검하고 갖추는 방법을 정의한 인터페이스
# hook: 패널 훅 스크립트를 띄우는 명령 [python, 스크립트]
class AgentSetup(ABC):
    # 준비를 갖춘다(전역 설정에 훅 걸기 등). remove 면 걷어 낸다. 한 일을 한 줄로 돌려준다. 할 일이 없으면 ''
    @abstractmethod
    def install(self, hook: list[str], remove: bool) -> str: ...

    # 준비됐는지 점검한다. 항목마다 report(통과했는지, 이름, 자세한 글)를 부른다
    @abstractmethod
    def check(self, hook: list[str], report: Callable[[bool, str, str], bool]) -> None: ...

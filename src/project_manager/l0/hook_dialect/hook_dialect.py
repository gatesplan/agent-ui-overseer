from abc import ABC, abstractmethod

from .hook_event import HookEvent


# CLI 훅 입력을 패널 사건으로, 패널의 답을 훅 출력으로 바꾸는 규칙을 정의한 인터페이스
# 사용자 입력 글에 CLI 가 덧붙이는 관례(붙여넣기 감싸개, 명령 줄, 시스템이 넣은 입력)도 여기서 가린다
# 훅으로 알리지 않는 기다림(터미널 확인)을 창 제목으로 알리는 CLI 는 그 제목 읽는 법도 여기 둔다
class HookDialect(ABC):
    @abstractmethod
    def read(self, hook_input: dict) -> HookEvent: ...

    # 세션 시작 훅이 띄우자마자(시작 확인 창이 닫히면) 불리는가. 아니면 첫 입력 때 불린다
    # 띄우자마자 불리는 CLI 는 시작 훅이 오기 전까지 시작 중으로 보고 패널에서 보내지 않는다
    @abstractmethod
    def starts_on_launch(self) -> bool: ...

    # 터미널 창 제목이 사용자를 기다린다는 뜻이면 띠에 쓸 글, 아니면 None. 기다림을 훅으로 알리는 CLI 는 늘 None
    @abstractmethod
    def terminal_wait(self, title: str) -> str | None: ...

    # 세션 맥락에 넣을 글을 훅 출력으로. 넣을 글이 없으면 ''
    @abstractmethod
    def reply(self, event: HookEvent, context: str) -> str: ...

    # 시스템이 넣은 입력(백그라운드 작업 알림 등)인가. 입력 훅이 불려도 사용자 입력이 아니다
    @abstractmethod
    def is_system(self, text: str) -> bool: ...

    # 자동 압축 뒤 사용자 입력 대신 남는 요약문인가
    @abstractmethod
    def is_compact_summary(self, text: str) -> bool: ...

    # 입력 글에서 CLI 가 씌운 감싸개를 벗긴 사용자 글
    @abstractmethod
    def unwrap(self, text: str) -> str: ...

    # 대화 기록에서 읽은 턴 입력을 사용자가 친 글로 줄인다. 명령 출력은 빼고 명령 줄은 `/이름 인자` 로 남긴다
    @abstractmethod
    def typed(self, prompts: list[str]) -> list[str]: ...

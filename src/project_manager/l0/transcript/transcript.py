from abc import ABC, abstractmethod
from pathlib import Path


# CLI 대화 기록에서 턴의 입력, 응답, 사용량, 고친 파일을 꺼내는 규칙을 정의한 인터페이스
# 패널에 넣는 것은 파일 없는 것 하나다. open 으로 기록 파일마다 읽는 것을 만든다
# since: 훅이 지난번에 남긴 기록 길이(row_count). 이번 턴은 그 뒤에서 시작한다. 경계를 모르면 None 을 돌려준다
class Transcript(ABC):
    # 기록 파일 하나를 읽는 것. 파일이 없으면 None
    @abstractmethod
    def open(self, path: str | Path) -> 'Transcript | None': ...

    @abstractmethod
    def row_count(self) -> int: ...

    @abstractmethod
    def last_turn_text(self, since: int | None = None) -> str: ...

    @abstractmethod
    def turn_prompts(self, since: int | None = None) -> list[str] | None: ...

    @abstractmethod
    def turn_system_prompts(self, since: int | None = None) -> list[str] | None: ...

    @abstractmethod
    def turn_usage(self, since: int | None = None) -> dict | None: ...

    @abstractmethod
    def turn_files(self, since: int | None = None) -> list[str] | None: ...

    # 훅이 남기지 못하고 지나간 끝난 턴들 [{text, prompts, system_prompts, usage, files, transcript_rows}]
    @abstractmethod
    def ended_turns(self, since: int) -> list[dict]: ...

    # 끝나지 않은 턴이 있는가
    @abstractmethod
    def open_turn(self, since: int | None = None) -> bool: ...

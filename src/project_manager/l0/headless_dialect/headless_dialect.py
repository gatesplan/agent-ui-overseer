from abc import ABC, abstractmethod


# 헤드리스 CLI 에 넣을 입력 줄과 출력 줄의 뜻을 정의한 인터페이스
# 출력 줄은 출력 파일에서 읽은 JSON 한 줄(dict)이다
class HeadlessDialect(ABC):
    # 사용자 글 하나를 넣는 입력 줄
    @abstractmethod
    def input_line(self, text: str) -> str: ...

    # 넣은 입력이 출력에 되돌아온 줄인가. 턴이 시작된 것을 안다
    @abstractmethod
    def is_input(self, row: dict) -> bool: ...

    # 턴이 끝난 줄이면 {text, error, reason}. reason: 실패했을 때 그 까닭. 턴 끝 줄이 아니면 None
    @abstractmethod
    def result(self, row: dict) -> dict | None: ...

    # 화면에 보일 진행 줄 [{kind, text, ...}]. kind: start(시작), input(넣은 글), text(답 글), tool(도구 호출),
    # tool_error(실패한 도구 결과), result(턴 끝)
    @abstractmethod
    def entries(self, rows: list[dict]) -> list[dict]: ...

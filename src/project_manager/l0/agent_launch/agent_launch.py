from abc import ABC, abstractmethod
from pathlib import Path


# CLI 세션(탭 터미널, 헤드리스)을 띄울 실행 인자와 환경, 패널 장치를 붙이는 방법을 정의한 인터페이스
# 패널 모듈은 이것만 보고 띄운다. 공급자마다 하나씩 구현한다
class AgentLaunch(ABC):
    # 실행 파일 이름이나 경로. PATH 에서 찾는다
    @abstractmethod
    def command(self) -> str: ...

    # 띄운 CLI 와 그 도우미의 프로세스 이름(소문자). 탭 아래에서 도는 셸 명령을 가릴 때 뺀다
    @abstractmethod
    def process_names(self) -> frozenset[str]: ...

    # 모델과 에포트 인자. model 'default' 와 effort '' 는 고르지 않은 것이라 넘기지 않는다
    @abstractmethod
    def model_args(self, model: str, effort: str) -> list[str]: ...

    # 권한 확인 없이 띄우는 인자
    @abstractmethod
    def skip_permissions(self) -> str: ...

    # 그 대화를 이어서 띄우는 인자
    @abstractmethod
    def resume_args(self, session_id: str) -> list[str]: ...

    # 패널 장치를 붙이는 인자. servers: 붙일 MCP 서버 {이름: {type, command, args, env}}. 비었으면 붙이지 않는다
    # place: 이 세션의 장치를 둘 자리(확장자 없는 경로). 공급자가 그 자리에 설정 파일이나 폴더를 쓴다
    @abstractmethod
    def attach(self, servers: dict[str, dict], place: Path) -> list[str]: ...

    # 사용자가 패널에서 연 폴더를 그 CLI 가 신뢰 확인 없이 열게 하는 인자. 그 실행에만 적용하고 CLI 설정에 남기지 않는다
    # cwd: 탭의 프로젝트 폴더. place: attach 와 같은 자리
    @abstractmethod
    def workspace_args(self, cwd: Path, place: Path) -> list[str]: ...

    # 세션 지시에 덧붙일 글 파일을 넘기는 인자
    @abstractmethod
    def instructions_args(self, path: Path) -> list[str]: ...

    # 헤드리스 세션 실행 인자(실행 파일 뒤). session_id: 새로 열 대화 ID, resume 이면 이어 갈 대화 ID. args: 덧붙일 인자
    @abstractmethod
    def headless_args(self, session_id: str, resume: bool, args: list[str]) -> list[str]: ...

    # 자식 세션 환경에서 이 CLI 의 표식을 걷어 낸다. 부모가 이 CLI 세션이면 물려받아 자식 세션을 바꿔 놓는다
    @abstractmethod
    def child_env(self, env: dict[str, str]) -> dict[str, str]: ...

    # 패널이 기억을 맡는 세션(디렉터)에서 CLI 자신의 기억을 끄는 환경
    @abstractmethod
    def memory_off_env(self) -> dict[str, str]: ...

    # 탭을 띄우기 전에 그 CLI 가 읽을 파일을 맞춘다. cwd: 탭의 프로젝트 폴더
    @abstractmethod
    def prepare(self, cwd: Path) -> None: ...

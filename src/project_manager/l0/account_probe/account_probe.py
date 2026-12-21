from abc import ABC, abstractmethod


# CLI 계정의 사용 한도와 고를 수 있는 모델·에포트를 받아 오는 방법을 정의한 인터페이스
# env: 묻는 CLI 를 띄울 자식 환경
class AccountProbe(ABC):
    # {status, limits, at, message}. status 는 ok(limits 에 행), unavailable(한도가 없는 로그인),
    # missing(CLI 없음), error(그 밖, message 에 이유). limits 는 [{kind, label, percent, resets_at, severity}]
    @abstractmethod
    def usage(self, env: dict[str, str] | None = None) -> dict: ...

    # {status, models, at, message}. models 는 [{value, resolvedModel, displayName, description, efforts}]
    @abstractmethod
    def models(self, env: dict[str, str] | None = None) -> dict: ...

    # 고를 수 있는 에포트 단계, 낮은 것부터. 빈 글은 CLI 기본
    @abstractmethod
    def efforts(self) -> tuple[str, ...]: ...

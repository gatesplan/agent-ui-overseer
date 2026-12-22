# 헤드리스 세션의 이름표 `chief:<이름>`, `task:<T-n>`. 작업 기록에서 글을 받는 쪽과 세션 상태의 키로 쓴다
class SessionKey:
    CHIEF = 'chief:'
    TASK = 'task:'

    @classmethod
    def chief(cls, name: str) -> str:
        return cls.CHIEF + name

    @classmethod
    def task(cls, task_id: str) -> str:
        return cls.TASK + task_id

    # 치프 세션의 이름표면 치프 이름, 아니면 None
    @classmethod
    def chief_of(cls, key: str) -> str | None:
        return key[len(cls.CHIEF):] if key.startswith(cls.CHIEF) else None

    # 태스크 세션의 이름표면 태스크 번호, 아니면 None
    @classmethod
    def task_of(cls, key: str) -> str | None:
        return key[len(cls.TASK):] if key.startswith(cls.TASK) else None

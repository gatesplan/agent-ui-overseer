from dataclasses import dataclass


# 패널이 받는 훅 사건 하나. 공급자의 훅 입력을 이 모양으로 바꿔 받는다
# kind: start(세션 시작) | prompt(사용자 입력) | stop(턴 끝) | failure(오류로 끝난 턴) | notice(터미널에서 사용자를 기다린다는 알림)
#       모르는 사건이면 ''
@dataclass
class HookEvent:
    kind: str
    # 공급자의 사건 이름. 기록 줄에 남긴다
    name: str
    session_id: str
    cwd: str | None = None
    # start: startup | resume | clear | compact. 모르면 None
    source: str | None = None
    # prompt: 사용자가 넣은 글
    prompt: str = ''
    # stop, failure: 훅이 준 응답 글. 없으면 ''(대화 기록에서 읽는다)
    text: str = ''
    # 대화 기록 파일 경로. 모르면 None
    transcript: str | None = None
    # notice: 알림 종류(idle_prompt, permission_prompt …)와 글
    notice: str | None = None
    message: str = ''
    # failure: 오류 종류와 자세한 글
    error: str | None = None
    error_details: str = ''

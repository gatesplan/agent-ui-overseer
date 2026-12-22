# 사용자가 사안 카드에 내리는 처리의 종류와 이름. 세션 이력에는 값(approve 등)으로 남는다
# 화면(web/app.js 의 LABEL)도 같은 값을 쓴다. 종류를 더하거나 이름을 바꾸면 그쪽도 고친다
class CardAction:
    ANSWER = 'answer'
    APPROVE = 'approve'
    REVISE = 'revise'
    REJECT = 'reject'
    HOLD = 'hold'
    CONFIRM = 'confirm'
    # 보류함에서 닫음. 에이전트에게 보내지 않는 패널 처리
    CLOSE = 'close'
    # 종합 의견에 단 답
    FEEDBACK = 'feedback'
    # 처리 없이 카드 글에 코멘트만 단 것
    COMMENT = 'comment'
    # 예전 기록의 '설명 더 자세히'. 지금은 코멘트가 대신한다
    EXPLAIN = 'explain'

    # 처리마다 보일 이름. 통계는 이 순서대로 보인다
    LABELS = {APPROVE: '승인', REVISE: '수정', REJECT: '기각', HOLD: '보류', CONFIRM: '확인', ANSWER: '답변',
              CLOSE: '닫음', FEEDBACK: '종합 의견 답', COMMENT: '코멘트', EXPLAIN: '설명 더 자세히'}
    # 보존 사안을 아카이브에 넣는 처리
    KEEPS = (APPROVE, ANSWER)
    # 결정이 아니라 에이전트에게 다시 묻는 처리
    REQUESTS = (COMMENT, EXPLAIN)

    # 보일 이름. 모르는 처리는 값 그대로
    @classmethod
    def label(cls, action: str) -> str:
        return cls.LABELS.get(action, action)

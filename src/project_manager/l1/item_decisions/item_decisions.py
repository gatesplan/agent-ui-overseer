import re

from loguru import logger

from ...l0.card_action import CardAction
from ...l0.project_journal import ProjectJournal
from ...l0.record_store import RecordStore

# 보존 사안 본문의 대체 대상: `대체: D-3`
REPLACES = re.compile(r'^대체:\s*([DW]-\d+)', re.M)


# 탭의 사안에 사용자가 내린 처리를 받아 프로젝트 세션 이력과 결정 아카이브에 남긴다
# built: 그 탭의 훅 기록을 조립한 것(TurnBuilder.build). 처리는 (사안 ID, 처리, 의견)
class ItemDecisions:
    # records: 프로젝트 결정 아카이브. 승인된 보존 사안을 옮긴다. 없으면 옮기지 않는다
    def __init__(self, tab_id: str, project: str, journal: ProjectJournal, records: RecordStore | None = None):
        self.tab_id = tab_id
        self.project = project
        self.journal = journal
        self.records = records

    # 이 탭의 세션들에서 사안마다 마지막 결정 {action, note, at}. 코멘트를 단 결정이면 comments 도 있다
    def sent(self, built: dict) -> dict[str, dict]:
        return self.journal.sent({t['session'] for t in built['turns']} | {built['session']})

    # 지금 보류 중인 사안 ID
    def held(self, built: dict) -> set[str]:
        return {k for k, v in self.sent(built).items() if v['action'] == CardAction.HOLD}

    # 처리를 남기고, 승인한 보존 사안을 아카이브로 옮긴다. message_id: 실어 보낸 메시지(패널에서만 내린 결정이면 None)
    # comments: {사안 ID: [카드 글의 한 부분에 단 코멘트]}
    def save(self, built: dict, decisions: list[tuple[str, str, str]], message_id: int | None = None,
             comments: dict[str, list[dict]] | None = None) -> None:
        self.journal.add_decisions(decisions + self.takeovers(built, decisions), message_id, comments)
        self.sync_records(built)

    # 처리를 남기고, 아직 처리하지 않은 사안은 보류로 남긴다. 보류로 넘긴 사안 ID 를 돌려준다
    def save_and_hold_rest(self, built: dict, decisions: list[tuple[str, str, str]],
                           comments: dict[str, list[dict]] | None = None) -> list[str]:
        sent = self.sent(built)
        decided = {item_id for item_id, _, _ in decisions}
        holds = [i['id'] for t in built['turns'] for i in t['items'] if i['id'] not in sent and i['id'] not in decided]
        self.journal.add_decisions(decisions + self.takeovers(built, decisions) + [(i, CardAction.HOLD, '') for i in holds],
                                   comments=comments)
        self.sync_records(built)
        return holds

    # 보류 사안을 이어받은 사안(출처가 보류 사안)을 처리하면 원래 보류 사안을 닫는 결정. 에이전트에게는 보내지 않는다
    def takeovers(self, built: dict, decisions: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
        held = self.held(built)
        decided = {item_id for item_id, _, _ in decisions}
        items = {i['id']: i for t in built['turns'] for i in t['items']}
        closes = {}
        for item_id, _, _ in decisions:
            parent = (items.get(item_id) or {}).get('parent')
            if parent in held and parent not in decided and parent not in closes:
                closes[parent] = (parent, CardAction.CLOSE, f'#{item_id} 로 이어짐')
        return list(closes.values())

    # 보류함에서 닫기: 보류 중인 사안만 패널에서 끝낸다. 에이전트에게 보내지 않는다. 닫은 ID 를 돌려준다
    def close_held(self, built: dict, ids: list[str]) -> list[str]:
        held = self.held(built)
        closing = [i for i in ids if i in held]
        if closing:
            self.journal.add_decisions([(i, CardAction.CLOSE, '') for i in closing])
            logger.info(f"보류 닫기: tab={self.tab_id}, ids={closing}")
        return closing

    # 보낸 결정 중 승인(또는 답변)한 보존 사안을 아카이브로 옮긴다. 이미 옮긴 것은 그대로 둔다
    def sync_records(self, built: dict) -> list[dict]:
        if not self.records:
            return []
        sent = self.sent(built)
        added = []
        for turn in built['turns']:
            for item in turn['items']:
                decision = sent.get(item['id'])
                if item.get('tag') not in ('D', 'W') or not decision or decision['action'] not in CardAction.KEEPS:
                    continue
                replaces = REPLACES.search(item.get('body') or '')
                added.append(self.records.add(self.project, item['tag'], item['title'], item.get('body') or '', decision['note'],
                                              self.tab_id, item['id'], replaces.group(1) if replaces else None))
        return added

from collections import Counter
from collections.abc import Callable
from pathlib import Path

from ...l0.card_action import CardAction
from ...l0.director_record import DirectorRecord
from ...l0.project_journal import ProjectJournal
from ...l0.project_key import ProjectKey

# 디렉터 경험의 사용자 반응과 패널 카드 처리 기록을 받아 사용자 반응의 수와 비율을 돌려준다
# 한 번의 말투보다 이 사용자의 평소 반응과 견줘 판단하게 하는 기준이다
class ReactionStats:
    # projects: 카드 처리를 셀 프로젝트 폴더들을 돌려주는 함수. 부를 때마다 다시 받는다(패널이 연 프로젝트가 늘어난다)
    def __init__(self, record: DirectorRecord, projects: Callable[[], list[str]]):
        self.record = record
        self.projects = projects

    # {'experience': {반응 종류: 수}, 'cards': {처리: 수}}. 같은 프로젝트는 한 번만 센다
    def counts(self) -> dict:
        cards: Counter = Counter()
        seen = set()
        for project in self.projects():
            key = ProjectKey.of(project)
            if key in seen or not Path(project).is_dir():
                continue
            seen.add(key)
            cards.update(r['action'] for r in ProjectJournal(project).decisions() if isinstance(r.get('action'), str))
        return {'experience': self.record.reaction_counts(), 'cards': dict(cards)}

    # 디렉터가 읽을 글
    def text(self) -> str:
        counts = self.counts()
        exp = counts['experience']
        lines = ['## 경험의 사용자 반응']
        lines += self._rates([(DirectorRecord.REACTIONS[k], n) for k, n in exp.items()])
        cards = counts['cards']
        # 여기 없는 처리는 그 이름 그대로 뒤에 붙인다
        order = [k for k in CardAction.LABELS if k in cards] + sorted(k for k in cards if k not in CardAction.LABELS)
        lines += ['', '## 패널 카드 처리 (모든 프로젝트)']
        lines += self._rates([(CardAction.label(k), cards[k]) for k in order])
        return '\n'.join(lines)

    @staticmethod
    def _rates(rows: list[tuple[str, int]]) -> list[str]:
        total = sum(n for _, n in rows)
        if not total:
            return ['아직 없다']
        return [f'- {label} {n}건 ({round(n * 100 / total)}%)' for label, n in rows] + [f'- 모두 {total}건']

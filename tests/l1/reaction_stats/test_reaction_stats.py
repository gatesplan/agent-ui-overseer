import json

from project_manager.l0.director_record import DirectorRecord
from project_manager.l1.reaction_stats import ReactionStats


def journal(project, *actions):
    folder = project / '.overseer' / 'sessions'
    folder.mkdir(parents=True)
    rows = [{'type': 'turn', 'id': '1S-1'}] + [{'type': 'decision', 'item': f'1S-1-{i}', 'action': a} for i, a in enumerate(actions, 1)]
    (folder / '1.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in rows), encoding='utf-8')


# 경험의 반응과 패널 카드 처리를 센다. 같은 프로젝트를 여러 번 받아도 한 번만 센다
def test_counts_experience_reactions_and_card_decisions(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    journal(a, 'approve', 'confirm', 'reject')
    journal(b, 'approve', 'revise')
    record = DirectorRecord(tmp_path / 'director')
    record.add_experience('x', '화면', '끝', 'pos')
    record.add_experience('y', '화면', '끝')
    stats = ReactionStats(record, lambda: [str(a), str(b), str(a), str(tmp_path / '없는 폴더')])
    counts = stats.counts()
    assert counts['experience'] == {'pos': 1, 'neg': 0, 'none': 1, 'late': 0}
    assert counts['cards'] == {'approve': 2, 'confirm': 1, 'reject': 1, 'revise': 1}


# 디렉터가 읽을 글: 종류마다 수와 비율. 비교할 기준(이 사용자의 평소)으로 쓴다
def test_text_shows_counts_and_rates(tmp_path):
    a = tmp_path / 'a'
    journal(a, 'approve', 'approve', 'approve', 'reject')
    record = DirectorRecord(tmp_path / 'director')
    record.add_experience('x', '화면', '끝', 'neg')
    text = ReactionStats(record, lambda: [str(a)]).text()
    assert '부정 반응 1건 (100%)' in text
    assert '승인 3건 (75%)' in text and '기각 1건 (25%)' in text
    empty = ReactionStats(DirectorRecord(tmp_path / 'other'), lambda: []).text()
    assert '아직 없다' in empty

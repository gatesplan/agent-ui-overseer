from project_manager.l0.project_journal import ProjectJournal
from project_manager.l0.project_key import ProjectKey
from project_manager.l0.record_store import RecordStore
from project_manager.l1.item_decisions import ItemDecisions


# 세션 1 의 턴들. 사안마다 `1S-<턴>-<순번>`
def built(*turns):
    return {'session': 1, 'turns': [
        {'id': f'1S-{n}', 'session': 1, 'items': [{'id': f'1S-{n}-{k}', 'kind': '제안', 'title': '가', 'body': '', **i} for k, i in enumerate(items, 1)]}
        for n, items in enumerate(turns, 1)]}


def desk(tmp_path, records=None):
    project = ProjectKey.of(str(tmp_path))
    journal = ProjectJournal(project)
    journal.open_session('s', 't', 'startup')
    return ItemDecisions('t', project, journal, records), journal


def test_close_held_and_takeover_of_held_item(tmp_path):
    decisions, journal = desk(tmp_path)
    b = built([{}, {}], [{'parent': '1S-1-1'}])
    journal.add_decisions([('1S-1-1', 'hold', ''), ('1S-1-2', 'hold', '')])
    assert decisions.held(b) == {'1S-1-1', '1S-1-2'}

    # 이어받은 사안을 처리하면 원래 보류 사안을 닫는다
    assert decisions.takeovers(b, [('1S-2-1', 'approve', '')]) == [('1S-1-1', 'close', '#1S-2-1 로 이어짐')]
    # 보류 사안 자체를 같이 처리하면 닫지 않는다
    assert decisions.takeovers(b, [('1S-2-1', 'approve', ''), ('1S-1-1', 'reject', '')]) == []

    # 보류함에서 닫기는 보류 중인 것만
    assert decisions.close_held(b, ['1S-1-2', '1S-2-1']) == ['1S-1-2']
    assert decisions.sent(b)['1S-1-2']['action'] == 'close'
    assert decisions.held(b) == {'1S-1-1'}


# 보낼 때: 처리와 함께 이어받은 보류 사안의 닫음도 남기고, 승인한 보존 사안을 기록으로 옮긴다
def test_save_records_takeover_message_and_kept_items(tmp_path):
    decisions, journal = desk(tmp_path, RecordStore())
    b = built([{}], [{'parent': '1S-1-1', 'tag': 'D', 'title': '가격은 새 값으로'}])
    journal.add_decisions([('1S-1-1', 'hold', '')])
    decisions.save(b, [('1S-2-1', 'approve', '')], 7, {'1S-2-1': [{'n': 1, 'text': '왜?'}]})
    sent = decisions.sent(b)
    assert {k: v['action'] for k, v in sent.items()} == {'1S-1-1': 'close', '1S-2-1': 'approve'}
    assert sent['1S-2-1']['comments'] == [{'n': 1, 'text': '왜?'}]
    assert [r['message'] for r in journal.decisions()] == [None, 7, 7]
    assert [r['ref'] for r in RecordStore().records(decisions.project)] == ['D-1']


# /clear 때: 고른 처리는 남기고 나머지는 보류로 넘긴다. 이미 처리한 사안은 건드리지 않는다
def test_save_and_hold_rest(tmp_path):
    decisions, journal = desk(tmp_path)
    b = built([{}, {}, {}])
    journal.add_decisions([('1S-1-1', 'confirm', '')])
    assert decisions.save_and_hold_rest(b, [('1S-1-2', 'reject', '')]) == ['1S-1-3']
    assert {k: v['action'] for k, v in decisions.sent(b).items()} == {'1S-1-1': 'confirm', '1S-1-2': 'reject', '1S-1-3': 'hold'}

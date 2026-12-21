import json

import pytest

from project_manager.l0.director_record import DirectorRecord


def record(tmp_path) -> DirectorRecord:
    return DirectorRecord(tmp_path / 'director', ('low', 'medium', 'high', 'xhigh', 'max'))


# 목표 파일이 없으면 사용자가 정한 디렉터 목표를 돌려준다. 읽기만으로는 폴더를 만들지 않는다
def test_goals_default_to_user_defined_goals(tmp_path):
    r = record(tmp_path)
    goals = r.goals()
    assert len(goals) == 2 and goals[0].startswith('사용자의 여러 지시를') and goals[1].endswith('자연스러운 한국어로 보고한다')
    assert not (tmp_path / 'director').exists()
    (tmp_path / 'director').mkdir()
    (tmp_path / 'director' / 'goals.json').write_text(json.dumps({'goals': ['하나']}, ensure_ascii=False), encoding='utf-8')
    assert r.goals() == ['하나']


# 설정은 옵션(model, effort)만 든 JSON 이다. 모르는 칸이나 모르는 에포트는 받지 않는다
def test_settings_hold_options_only(tmp_path):
    r = record(tmp_path)
    assert r.settings() == {'model': 'default', 'effort': ''}
    assert r.set_settings(model='opus', effort='high') == {'model': 'opus', 'effort': 'high'}
    assert json.loads((tmp_path / 'director' / 'settings.json').read_text(encoding='utf-8')) == {'model': 'opus', 'effort': 'high'}
    assert r.set_settings(effort='max') == {'model': 'opus', 'effort': 'max'}
    with pytest.raises(ValueError):
        r.set_settings(prompt='너는 꼼꼼한 디렉터다')
    with pytest.raises(ValueError):
        r.set_settings(effort='ultra')
    with pytest.raises(ValueError):
        r.set_settings(model='')
    assert r.settings() == {'model': 'opus', 'effort': 'max'}


# 경험 하나는 작업 지시 하나의 기록: 목표, 담당 치프, 결과, 사용자 반응. 반응을 주지 않으면 반응 없음
def test_experience_add_and_view(tmp_path):
    r = record(tmp_path)
    first = r.add_experience('분수 표기를 정한다', 'math-engine', '가분수로 내게 고쳤다', 'neg', '교과서는 대분수로 쓴다며 되돌리라고 했다')
    assert first['id'] == 'E-1' and first['reaction'] == {'kind': 'neg', 'text': '교과서는 대분수로 쓴다며 되돌리라고 했다'}
    assert first['at']
    second = r.add_experience('그림 생성 시간을 잰다', 'fishmathpics', '6분 12초')
    assert second['id'] == 'E-2' and second['reaction'] == {'kind': 'none', 'text': ''}
    assert r.experience('E-1')['goal'] == '분수 표기를 정한다'
    assert r.experience('E-9') is None
    with pytest.raises(ValueError):
        r.add_experience('', 'math-engine', '결과')
    with pytest.raises(ValueError):
        r.add_experience('목표', 'math-engine', '결과', 'great')


# 찾기: 글은 낱말마다 목표, 치프, 결과, 반응 글 어디엔가 있어야 하고, 치프와 반응 종류로 거른다. 최근 것부터
def test_experience_search(tmp_path):
    r = record(tmp_path)
    r.add_experience('분수 표기를 정한다', 'math-engine', '가분수로 내게 고쳤다', 'neg', '교과서와 다르다')
    r.add_experience('그림 생성 시간을 잰다', 'fishmathpics', '6분 12초')
    r.add_experience('분수 문제 그림을 고친다', 'fishmathpics', '분수 막대를 다시 그렸다', 'pos')
    assert [x['id'] for x in r.experiences()] == ['E-3', 'E-2', 'E-1']
    assert [x['id'] for x in r.experiences(query='분수')] == ['E-3', 'E-1']
    assert [x['id'] for x in r.experiences(query='분수 교과서')] == ['E-1']
    assert [x['id'] for x in r.experiences(chief='fishmathpics')] == ['E-3', 'E-2']
    assert [x['id'] for x in r.experiences(reaction='none')] == ['E-2']
    assert [x['id'] for x in r.experiences(limit=1)] == ['E-3']


# 고치기와 지우기. 지운 번호는 다시 쓰지 않는다
def test_experience_edit_and_remove(tmp_path):
    r = record(tmp_path)
    r.add_experience('로그인 오류를 고친다', 'mathgate', '만료 시간을 고쳤다')
    r.add_experience('그림 생성 시간을 잰다', 'fishmathpics', '6분 12초')
    edited = r.edit_experience('E-1', reaction='late', reaction_text='이틀 뒤 같은 오류로 다시 시켰다')
    assert edited['reaction'] == {'kind': 'late', 'text': '이틀 뒤 같은 오류로 다시 시켰다'} and edited['goal'] == '로그인 오류를 고친다'
    assert r.edit_experience('E-1', result='만료 시간과 갱신을 고쳤다')['reaction']['kind'] == 'late'
    with pytest.raises(ValueError):
        r.edit_experience('E-1', reaction='great')
    with pytest.raises(ValueError):
        r.edit_experience('E-1', goal=' ')
    assert r.edit_experience('E-7', goal='없음') is None
    assert r.remove_experience('E-2')['id'] == 'E-2'
    assert r.remove_experience('E-2') is None
    assert r.add_experience('다음 일', 'mathgate', '끝')['id'] == 'E-3'


# 기억: 경험에서 얻은 사용자 경향. 종류는 추구하는 가치, 긍정 반응, 부정 반응, 나중에 반려
def test_memory_add_edit_remove(tmp_path):
    r = record(tmp_path)
    assert r.memory() == []
    a = r.add_memory('value', '빨리 끝내는 것보다 확인된 결과를 앞세운다')
    b = r.add_memory('neg', '교과서와 다른 표기는 되돌린다')
    assert (a['id'], b['id']) == ('M-1', 'M-2')
    assert r.edit_memory('M-2', line='교과서와 다른 표기는 계산이 맞아도 되돌린다')['kind'] == 'neg'
    assert r.edit_memory('M-2', kind='late')['line'] == '교과서와 다른 표기는 계산이 맞아도 되돌린다'
    with pytest.raises(ValueError):
        r.add_memory('rule', '항상 테스트를 돌려라')
    with pytest.raises(ValueError):
        r.add_memory('pos', '  ')
    assert r.edit_memory('M-5', line='없음') is None
    assert r.remove_memory('M-1')['id'] == 'M-1'
    assert [m['id'] for m in r.memory()] == ['M-2']
    assert r.add_memory('pos', '단계마다 화면을 보이는 것을 좋게 본다')['id'] == 'M-3'


# 경험의 사용자 반응을 종류별로 센다
def test_reaction_counts(tmp_path):
    r = record(tmp_path)
    assert r.reaction_counts() == {'pos': 0, 'neg': 0, 'none': 0, 'late': 0}
    r.add_experience('a', '치프', '끝', 'pos')
    r.add_experience('b', '치프', '끝')
    r.add_experience('c', '치프', '끝')
    r.add_experience('d', '치프', '끝', 'neg')
    assert r.reaction_counts() == {'pos': 1, 'neg': 1, 'none': 2, 'late': 0}


# 치프 조직: 디렉터 폴더 안에 치프 폴더를 만들고 옵션만 든 설정과 맡은 일 한 줄을 따로 적는다
def test_chiefs_are_folders_with_option_settings(tmp_path):
    r = record(tmp_path)
    assert r.chiefs() == []
    got = r.add_chief('화면', '패널 화면의 배치와 스타일', 'sonnet', 'medium')
    assert got == {'name': '화면', 'model': 'sonnet', 'effort': 'medium', 'duty': '패널 화면의 배치와 스타일'}
    folder = tmp_path / 'director' / 'chiefs' / '화면'
    assert json.loads((folder / 'settings.json').read_text(encoding='utf-8')) == {'model': 'sonnet', 'effort': 'medium'}
    assert json.loads((folder / 'duty.json').read_text(encoding='utf-8')) == {'duty': '패널 화면의 배치와 스타일'}
    r.add_chief('서버 API', '패널 서버의 요청 경로', 'opus', 'high')
    assert [c['name'] for c in r.chiefs()] == ['서버 API', '화면']
    assert r.chiefs()[1] == got
    with pytest.raises(ValueError):
        r.add_chief('화면', '다른 일', 'opus', 'high')
    for bad in ['', '  ', 'UI/UX', '..', 'a\\b', 'x' * 41, '이름?']:
        with pytest.raises(ValueError):
            r.add_chief(bad, '맡은 일', 'opus', 'high')
    with pytest.raises(ValueError):
        r.add_chief('테스트', '맡은 일', 'opus', 'ultra')
    for bad_duty in ['', '  ', '두 줄\n맡은 일']:
        with pytest.raises(ValueError):
            r.add_chief('테스트', bad_duty, 'opus', 'high')
    assert not (tmp_path / 'director' / 'chiefs' / '테스트').exists()


# 맡은 일은 넓어지거나 바뀌면 고친다. 설정은 건드리지 않는다. 맡은 일이 적히지 않은 치프는 빈 글로 보인다
def test_chief_duty_can_change(tmp_path):
    r = record(tmp_path)
    r.add_chief('화면', '패널 화면의 배치', 'sonnet', 'medium')
    changed = r.set_chief_duty('화면', '패널 화면의 배치와 스타일, 모바일 대응')
    assert changed == {'name': '화면', 'model': 'sonnet', 'effort': 'medium', 'duty': '패널 화면의 배치와 스타일, 모바일 대응'}
    assert r.chiefs() == [changed]
    assert r.set_chief_duty('없는 치프', '맡은 일') is None
    with pytest.raises(ValueError):
        r.set_chief_duty('화면', '두 줄\n맡은 일')
    # 디렉터 폴더에도 settings.json 이 있다. 이름이 치프 폴더 밖을 가리키면 쓰지 않는다
    r.set_settings(model='opus')
    with pytest.raises(ValueError):
        r.set_chief_duty('..', '맡은 일')
    assert not (tmp_path / 'director' / 'duty.json').exists()
    assert r.chiefs() == [changed]
    (tmp_path / 'director' / 'chiefs' / '화면' / 'duty.json').unlink()
    assert r.chiefs()[0]['duty'] == ''


# 세션에 넣을 글: 목표, 기억, 치프 목록. 경험은 넣지 않는다
def test_briefing_has_goals_memory_and_chiefs_not_experience(tmp_path):
    r = record(tmp_path)
    r.add_experience('분수 표기를 정한다', 'math-engine', '가분수로 내게 고쳤다', 'neg')
    empty = r.briefing()
    assert '1. 사용자의 여러 지시를' in empty and '2. 사용자 대화' in empty
    assert '아직 없다' in empty and '분수 표기' not in empty
    r.add_memory('value', '빨리 끝내는 것보다 확인된 결과를 앞세운다')
    r.add_memory('late', '테스트 없이 끝났다고 한 수정은 다시 하게 된다')
    text = r.briefing()
    assert '[추구하는 가치] 빨리 끝내는 것보다 확인된 결과를 앞세운다' in text
    assert '[나중에 반려] 테스트 없이' in text
    assert '분수 표기' not in text
    assert '## 치프' in empty and empty.count('아직 없다') == 2
    r.add_chief('화면', '패널 화면의 배치와 스타일', 'sonnet', 'medium')
    r.add_chief('서버', '패널 서버의 요청 경로', 'default', '')
    text = r.briefing()
    assert '- 화면 (sonnet, medium): 패널 화면의 배치와 스타일' in text
    assert '- 서버 (default, 에포트 기본): 패널 서버의 요청 경로' in text
    assert text.count('아직 없다') == 0


# 서명: 기록이나 치프가 바뀌면 달라진다. 화면이 다시 받을지 판단한다
def test_signature_changes_on_writes(tmp_path):
    r = record(tmp_path)
    before = r.signature()
    r.add_memory('pos', '좋게 본다')
    after_memory = r.signature()
    assert after_memory != before
    r.add_chief('화면', '패널 화면', 'opus', 'high')
    after_chief = r.signature()
    assert after_chief != after_memory
    assert r.signature() == r.signature()
    r.set_chief_duty('화면', '패널 화면과 스타일')
    assert r.signature() != after_chief


# 정리할 거리: 지난 정리 지시가 다룬 번호 뒤로 남긴 경험. 오래된 것부터
# 다룬 번호는 앞으로만 간다. 지운 번호는 다시 쓰지 않으니 번호로 가린다
def test_unreviewed_experiences_since_last_review(tmp_path):
    r = record(tmp_path)
    assert r.unreviewed() == []
    r.add_experience('a', '화면', '1')
    r.add_experience('b', '화면', '2')
    assert [x['id'] for x in r.unreviewed()] == ['E-1', 'E-2']
    r.mark_reviewed('E-2')
    assert r.unreviewed() == []
    r.add_experience('c', '화면', '3')
    r.mark_reviewed('E-1')
    assert [x['id'] for x in r.unreviewed()] == ['E-3']
    r.remove_experience('E-3')
    r.add_experience('d', '화면', '4')
    assert [x['id'] for x in r.unreviewed()] == ['E-4']
    with pytest.raises(ValueError):
        r.mark_reviewed('M-1')
    # 다시 읽어도 남아 있다
    assert [x['id'] for x in DirectorRecord(tmp_path / 'director', ('low', 'medium', 'high', 'xhigh', 'max')).unreviewed()] == ['E-4']


# 화면이 그릴 것을 한 번에
def test_snapshot_for_screen(tmp_path):
    r = record(tmp_path)
    r.set_settings(model='opus', effort='high')
    r.add_memory('pos', '좋게 본다')
    r.add_experience('a', '화면', '끝')
    r.add_chief('화면', '패널 화면', 'opus', 'high')
    snap = r.snapshot()
    assert snap['goals'] == r.goals() and snap['settings'] == {'model': 'opus', 'effort': 'high'}
    assert [m['id'] for m in snap['memory']] == ['M-1'] and [x['id'] for x in snap['experience']] == ['E-1']
    assert snap['chiefs'] == [{'name': '화면', 'model': 'opus', 'effort': 'high', 'duty': '패널 화면'}]

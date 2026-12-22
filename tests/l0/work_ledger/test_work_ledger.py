import pytest

from project_manager.l0.work_ledger import SessionKey, WorkLedger


# 작업을 맡기면 치프에게 갈 지시 글이 생기고, 보고하면 디렉터에게 갈 보고 글이 생긴다
def test_assign_and_report_leave_mail_for_each_side(tmp_path):
    w = WorkLedger(tmp_path)
    job = w.assign('설계', '패널 목업을 그린다')
    assert job['id'] == 'J-1' and job['status'] == 'open'
    [m] = w.pending('chief:설계')
    assert m['kind'] == 'assign' and m['job'] == 'J-1'
    assert WorkLedger.letter(m) == '[디렉터 지시: J-1]\n패널 목업을 그린다'
    assert w.director_waiting()

    w.mark_delivered([m['id']])
    assert w.pending('chief:설계') == [] and w.delivered('chief:설계')[0]['id'] == m['id']
    with pytest.raises(LookupError):
        w.report('J-1', '다른치프', 'done', '끝')
    with pytest.raises(ValueError):
        w.report('J-1', '설계', 'great', '끝')
    w.report('J-1', '설계', 'question', '색은 어느 쪽인가')
    assert w.job('J-1')['status'] == 'reported'
    [r] = w.pending('director')
    assert WorkLedger.letter(r) == '[치프 보고: 설계 · J-1 · 물을 것 있음]\n색은 어느 쪽인가'
    # 넣지 않은 보고가 남아 있는 동안은 디렉터가 일을 마친 것이 아니다
    assert w.director_waiting()
    w.mark_delivered([r['id']])
    assert not w.director_waiting()

    # 이어서 지시하면 보고한 작업이 다시 열리고 보고를 빠뜨렸다는 알림도 다시 할 수 있다
    w.mark_reminded('J-1')
    job = w.follow_up('J-1', '파란색')
    assert job['status'] == 'open' and job['reminded'] is False
    assert WorkLedger.letter(w.pending('chief:설계')[0]) == '[디렉터 지시: J-1 이어서]\n파란색'
    assert w.follow_up('J-9', 'x') is None
    with pytest.raises(ValueError):
        w.assign('설계', '  ')


# 태스크: 연 치프만 이어서 보내고 닫는다. 닫으면 넣지 못한 지시는 거두고, 닫은 뒤 온 보고는 받지 않는다
def test_task_lifecycle(tmp_path):
    w = WorkLedger(tmp_path)
    w.assign('설계', '일')
    with pytest.raises(LookupError):
        w.open_task('다른치프', 'J-1', 'D:/p', '고친다')
    t = w.open_task('설계', 'J-1', 'D:/Projects/shop', '버튼을 고친다')
    assert t['id'] == 'T-1'
    assert WorkLedger.letter(w.pending('task:T-1')[0]) == '[치프 지시: T-1 · J-1]\n버튼을 고친다'

    w.task_report('T-1', '고쳤다')
    assert w.task('T-1')['status'] == 'reported'
    letter = WorkLedger.letters(w.pending('chief:설계')[-1:], lambda task_id: 'shop')
    assert letter == '[태스크 보고: T-1 · shop · J-1]\n고쳤다'
    w.task_report('T-1', '', error=True)
    assert WorkLedger.letter(w.pending('chief:설계')[-1]).startswith('[태스크 실패: T-1 · J-1]\n(답 글이 비었다)')

    w.task_send('T-1', '설계', '색도')
    assert w.task('T-1')['status'] == 'open'
    w.close_task('T-1', '설계')
    assert w.pending('task:T-1') == []
    assert w.task_report('T-1', '늦은 보고') is None
    with pytest.raises(LookupError):
        w.task_send('T-1', '설계', '또')
    assert [x['id'] for x in w.tasks(chief='설계', status='closed')] == ['T-1']


# 서버 알림, 받는 쪽 목록, 세션 상태. None 인 칸은 지운다. 번호는 다시 쓰지 않는다
def test_notice_recipients_sessions_and_numbering(tmp_path):
    w = WorkLedger(tmp_path)
    w.assign('a', '하나')
    w.notice('chief:a', '알림', job='J-1')
    w.notice('director', '디렉터 알림')
    assert w.recipients() == ['chief:a', 'director']
    assert WorkLedger.letter(w.pending('director')[0]) == '[서버 알림]\n디렉터 알림'
    assert w.set_session('chief:a', session_id='s1', started=True) == {'session_id': 's1', 'started': True}
    assert w.set_session('chief:a', started=None) == {'session_id': 's1'}
    assert w.sessions() == {'chief:a': {'session_id': 's1'}}
    w.drop_session('chief:a')
    assert w.session('chief:a') == {}
    assert w.assign('a', '둘')['id'] == 'J-2'
    assert [j['id'] for j in w.jobs()] == ['J-2', 'J-1']


# 다른 프로세스가 쓰다 죽어 남은 오래된 잠금 파일은 치우고 쓴다
def test_stale_lock_is_cleared(tmp_path):
    import os
    import time
    w = WorkLedger(tmp_path)
    lock = tmp_path / 'ledger.lock'
    lock.write_text('')
    old = time.time() - WorkLedger.LOCK_STALE - 5
    os.utime(lock, (old, old))
    assert w.assign('a', '일')['id'] == 'J-1'
    assert not lock.exists()



# 읽기도 잠금을 건다. 다른 프로세스가 고치는 중이면 끝날 때까지 기다렸다가 읽는다. 끝내 읽지 못하면 빈 기록으로 보지 않고 실패한다
def test_reads_wait_for_the_lock_and_never_fall_back_to_empty(tmp_path):
    import threading
    import time
    w = WorkLedger(tmp_path)
    w.assign('a', '일')
    seen = []
    with w.locked():
        t = threading.Thread(target=lambda: seen.append([j['id'] for j in w.jobs()]))
        t.start()
        time.sleep(0.3)
        assert seen == []
    t.join(5)
    assert seen == [['J-1']]
    w.path.write_text('{broken', encoding='utf-8')
    with pytest.raises(ValueError):
        w.jobs()


# 이름에 구분 글자가 들어 있어도 이름 그대로 돌려준다. 다른 쪽 이름표나 디렉터면 None
def test_session_key_reads_back_what_it_made():
    assert SessionKey.chief('화면:웹') == 'chief:화면:웹' and SessionKey.chief_of('chief:화면:웹') == '화면:웹'
    assert SessionKey.task('T-3') == 'task:T-3' and SessionKey.task_of('task:T-3') == 'T-3'
    assert SessionKey.chief_of('task:T-3') is None and SessionKey.task_of(WorkLedger.DIRECTOR) is None

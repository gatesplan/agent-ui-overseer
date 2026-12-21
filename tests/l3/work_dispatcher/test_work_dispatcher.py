import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

import pytest

pytest.importorskip('winpty')

from project_manager.l0.director_record import DirectorRecord
from project_manager.l0.work_ledger import WorkLedger
from project_manager.l1.claude_code import ClaudeHeadless, ClaudeLaunch
from project_manager.l1.pty_link import PtyLink
from project_manager.l2.pty_host import PtyHost
from project_manager.l3.work_dispatcher import WorkDispatcher

FAKE = Path(__file__).with_name('fake_claude.py')


def wait(cond, timeout=20.0, tick=None):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if tick:
            tick()
        if cond():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def host(tmp_path):
    h = PtyHost(tmp_path / 'data')
    loop = asyncio.new_event_loop()
    started = threading.Event()

    def run():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(h.start())
        started.set()
        loop.run_forever()

    threading.Thread(target=run, daemon=True).start()
    assert started.wait(10)
    yield h
    loop.call_soon_threadsafe(h.stop)
    loop.call_soon_threadsafe(loop.stop)


@pytest.fixture
def world(tmp_path, host):
    data = tmp_path / 'data'
    root = tmp_path / 'root'
    (root / 'shop').mkdir(parents=True)
    claude = tmp_path / 'bin' / 'claude.cmd'
    claude.parent.mkdir()
    claude.write_text(f'@"{sys.executable}" "{FAKE}" %*\r\n', encoding='utf-8')
    (tmp_path / 'chief.md').write_text('치프 규약', encoding='utf-8')
    (tmp_path / 'task.md').write_text('태스크 규약', encoding='utf-8')
    record = DirectorRecord(data / 'director', ('low', 'medium', 'high', 'xhigh', 'max'))
    record.add_chief('design', '화면 설계', 'sonnet', 'high')
    ledger = WorkLedger(data / 'work')
    env = {**os.environ, 'FAKE_DIR': str(tmp_path)}
    env = {k: v for k, v in env.items() if not k.upper().startswith('OVERSEER')}

    def make():
        return WorkDispatcher(ledger, record, PtyLink(data), data, root, env=lambda: dict(env),
                              chief_mcp={'command': 'py', 'args': ['chief_mcp.py']}, overseer_mcp={'command': 'py', 'args': ['o.py']},
                              chief_protocol=tmp_path / 'chief.md', task_protocol=tmp_path / 'task.md',
                              launch=ClaudeLaunch(str(claude)), headless=ClaudeHeadless())
    return {'make': make, 'ledger': ledger, 'root': root, 'data': data}


def inputs(d, key):
    return [e['text'] for e in d.entries(key) if e['kind'] == 'input']


# 디렉터 → 치프 → 태스크 → 치프 → 디렉터. 태스크는 보고하면 내려가고, 이어서 보내면 같은 대화로 다시 뜬다
def test_job_flows_through_chief_and_task(world):
    d, w = world['make'](), world['ledger']
    w.assign('design', '목업을 그린다')
    assert wait(lambda: w.session('chief:design').get('handled') == 1, tick=d.tick)
    chief = d.agents['chief:design']
    assert chief.cwd == str(world['root'])
    assert inputs(d, 'chief:design')[0] == '[디렉터 지시: J-1]\n목업을 그린다'
    init = next(e for e in chief.log.events if e.get('subtype') == 'init')
    assert init['argv'][init['argv'].index('--model') + 1] == 'sonnet' and '--dangerously-skip-permissions' in init['argv']
    config = json.loads(Path(init['argv'][init['argv'].index('--mcp-config') + 1]).read_text(encoding='utf-8'))
    assert config['mcpServers']['chief']['env']['OVERSEER_CHIEF'] == 'design'

    # 치프가 보고 도구를 부르지 않고 턴을 마쳤고 태스크도 없으니 한 번만 알린다
    assert wait(lambda: w.session('chief:design').get('handled') == 2, tick=d.tick)
    assert w.job('J-1')['reminded']
    assert inputs(d, 'chief:design')[1] == '[서버 알림] J-1\nJ-1 은(는) 아직 report 로 보고하지 않았고 진행 중인 태스크도 없다.'
    for _ in range(5):
        d.tick()
    assert len(inputs(d, 'chief:design')) == 2 and w.pending('chief:design') == []

    # 치프가 태스크를 연다(치프 도구가 하는 일) → 프로젝트 폴더에 뜨고, 턴이 끝나면 보고가 치프에게 가고 내려간다
    project = str(world['root'] / 'shop')
    w.open_task('design', 'J-1', project, '버튼을 고친다')
    assert wait(lambda: w.task('T-1')['status'] == 'reported', tick=d.tick)
    task = d.agents['task:T-1']
    init = next(e for e in task.log.events if e.get('subtype') == 'init')
    # 태스크는 opus 로, 에포트는 맡긴 치프 것으로 띄운다
    assert init['cwd'] == project and init['argv'][init['argv'].index('--model') + 1] == 'opus'
    assert init['argv'][init['argv'].index('--effort') + 1] == 'high'
    assert wait(lambda: not task.alive, tick=d.tick)
    assert wait(lambda: any(t.startswith('[태스크 보고: T-1 · shop · J-1]') for t in inputs(d, 'chief:design')), tick=d.tick)

    # 이어서 보내면 같은 대화로 다시 뜬다
    first = w.session('task:T-1')['session_id']
    w.task_send('T-1', 'design', '색도 고친다')
    assert wait(lambda: w.task('T-1')['status'] == 'reported' and len(w.task('T-1')['reports']) == 2, tick=d.tick)
    init = [e for e in d.agents['task:T-1'].log.events if e.get('subtype') == 'init'][-1]
    assert init['argv'][init['argv'].index('--resume') + 1] == first
    assert inputs(d, 'task:T-1') == ['[치프 지시: T-1 · J-1]\n버튼을 고친다', '[치프 지시: T-1 이어서]\n색도 고친다']

    # 닫으면 세션을 치우고 다시 살피지 않는다. 치프가 보고하면 디렉터에게 갈 글이 남고, 디렉터 글은 넣지 않는다
    w.close_task('T-1', 'design')
    assert wait(lambda: 'task:T-1' not in d.agents, tick=d.tick)
    w.report('J-1', 'design', 'done', '다 그렸다')
    d.tick()
    assert [m['text'] for m in w.pending('director')] == ['다 그렸다']
    snap = d.snapshot()
    assert snap['chiefs'][0]['name'] == 'design' and snap['chiefs'][0]['jobs'] == 0


# 서버를 다시 띄운 뒤: 떠 있던 치프에 다시 붙고, 서버가 꺼진 동안 끝난 턴의 결과도 거둔다
def test_restore_after_server_restart(world):
    d, w = world['make'](), world['ledger']
    w.assign('design', 'SLOW 오래 걸린다')
    assert wait(lambda: 'chief:design' in d.agents and d.agents['chief:design'].busy, tick=d.tick)
    d.link.close()

    again = world['make']()
    again.restore()
    chief = again.agents['chief:design']
    assert chief.alive
    assert wait(lambda: w.session('chief:design').get('handled') == 1, tick=again.tick)
    # 다시 붙은 세션에 다음 글을 넣는다
    w.follow_up('J-1', '이어서')
    assert wait(lambda: '[디렉터 지시: J-1 이어서]\n이어서' in inputs(again, 'chief:design'), tick=again.tick)


# 태스크가 턴 중간에 끊기면 같은 대화로 한 번 다시 띄우고, 다시 띄운 턴의 답을 보고로 받는다
def test_crashed_task_is_resumed_once(world):
    d, w = world['make'](), world['ledger']
    w.assign('design', '일')
    assert wait(lambda: w.session('chief:design').get('handled') == 1, tick=d.tick)
    w.open_task('design', 'J-1', str(world['root'] / 'shop'), 'CRASH 한 번 죽는다')
    assert wait(lambda: w.task('T-1')['status'] == 'reported', tick=d.tick)
    report = w.task('T-1')['reports'][-1]
    assert not report['error'] and '끊겨' in report['text']
    assert inputs(d, 'task:T-1')[-1].startswith('[서버 알림]')


# 전체 재시작을 기다리는 동안에는 새 세션을 띄우지 않고 글도 넣지 않는다
def test_hold_stops_delivery(world):
    d, w = world['make'](), world['ledger']
    d.hold = True
    w.assign('design', '일')
    for _ in range(5):
        d.tick()
    assert 'chief:design' not in d.agents and w.pending('chief:design')
    d.hold = False
    assert wait(lambda: w.session('chief:design').get('handled') == 1, tick=d.tick)


# 맡은 일이 다 끝난 치프는 쉬는 시간이 지나면 내리고 맥락을 비운다. 그 뒤 앞 작업에 이어서 보내면 그 작업의 지시와 보고를 붙인다
def test_rested_chief_restarts_fresh_with_earlier_job(world):
    d, w = world['make'](), world['ledger']
    now = [1000.0]
    d.clock = lambda: now[0]
    w.assign('design', '목업')
    assert wait(lambda: w.session('chief:design').get('handled') == 2, tick=d.tick)
    w.report('J-1', 'design', 'done', '그렸다')
    first = w.session('chief:design')['session_id']
    d.tick()
    assert d.agents['chief:design'].alive
    now[0] += WorkDispatcher.REST_SECONDS + 1
    d.tick()
    assert wait(lambda: not d.agents['chief:design'].alive, tick=d.tick)
    assert 'session_id' not in w.session('chief:design')

    w.follow_up('J-1', '색을 바꾼다')
    assert wait(lambda: w.session('chief:design').get('session_id') not in (None, first) and
                d.agents['chief:design'].results(), tick=d.tick)
    text = [e for e in d.agents['chief:design'].log.events if e.get('isReplay')][0]['message']['content']
    assert text.startswith('[디렉터 지시: J-1 이어서]\n색을 바꾼다\n\n[지난 작업 내용]')
    assert 'J-1 지시:\n목업' in text and 'J-1 마지막 보고:\n그렸다' in text

import asyncio
import json
import os

import pytest

from project_manager.l0.panel_store import PanelStore
from project_manager.l0.project_journal import ProjectJournal
from project_manager.l0.project_key import ProjectKey
from project_manager.l0.record_store import RecordStore
from project_manager.l1.antigravity_cli import AgyHooks, AgyLaunch
from project_manager.l1.claude_code import ClaudeHooks, ClaudeLaunch
from project_manager.l2.agent_tab import AgentTab

CLAUDE = {'agent': 'claude', 'launch': ClaudeLaunch(), 'hooks': ClaudeHooks()}


def test_child_env_drops_session_markers_and_uv_venv():
    venv = os.path.join('C:\\', 'Projects', 'project-manager', '.venv')
    conda = os.path.join('C:\\', 'conda', 'envs', 'py310')
    environ = {
        'PATH': os.pathsep.join([os.path.join(venv, 'Scripts'), conda, os.path.join('C:\\', 'Windows')]),
        'VIRTUAL_ENV': venv, 'UV': 'uv.exe', 'UV_RUN_RECURSION_DEPTH': '1',
        'CLAUDECODE': '1', 'CLAUDE_CODE_CHILD_SESSION': '1',
        'CONDA_DEFAULT_ENV': 'py310', 'HOME': 'h',
    }
    env = AgentTab.child_env(environ, ClaudeLaunch(), 'tab1', 'C:\\p')
    assert env['PATH'].split(os.pathsep) == [conda, os.path.join('C:\\', 'Windows')]
    for key in ('VIRTUAL_ENV', 'UV', 'UV_RUN_RECURSION_DEPTH', 'CLAUDECODE', 'CLAUDE_CODE_CHILD_SESSION'):
        assert key not in env
    assert env['CONDA_DEFAULT_ENV'] == 'py310'
    assert (env['OVERSEER_TAB'], env['OVERSEER_PROJECT']) == ('tab1', 'C:\\p')
    # 원래 환경은 건드리지 않는다
    assert 'VIRTUAL_ENV' in environ


def test_child_env_without_venv_keeps_path():
    env = AgentTab.child_env({'PATH': 'a;b'}, ClaudeLaunch(), 't')
    assert env['PATH'] == 'a;b'
    assert 'OVERSEER_PROJECT' not in env


# 패널 탭 안에서 다시 띄운 서버는 그 탭의 표식을 물려받는다. 탭 밖에서 띄우는 claude 에는 넘기지 않는다
def test_child_env_without_tab_drops_inherited_tab_marks():
    environ = {'PATH': 'a', 'OVERSEER_TAB': 'old', 'OVERSEER_PROJECT': 'C:\\old', 'OVERSEER_PORT': '47310'}
    env = AgentTab.child_env(environ, ClaudeLaunch())
    assert 'OVERSEER_TAB' not in env and 'OVERSEER_PROJECT' not in env
    assert env['OVERSEER_PORT'] == '47310'
    assert AgentTab.child_env(environ, ClaudeLaunch(), 'new')['OVERSEER_TAB'] == 'new'


# 탭 't' 가 프로젝트에서 세션 1 을 받고, 응답(turns)이 온 캡처 기록
def setup(tmp_path, *turns):
    captures = tmp_path / 'captures'
    captures.mkdir()
    project = tmp_path / 'proj'
    project.mkdir()
    n = ProjectJournal(ProjectKey.of(str(project))).open_session('s', 't', 'startup')
    rows = [{'event': 'session_start', 'session_id': 's', 'source': 'startup', 'session': n}]
    rows += [{'event': 'turn', 'session_id': 's', 'text': 'x', 'items': items, 'at': f'2001-01-0{k}T00:00:00+00:00'}
             for k, items in enumerate(turns, 1)]
    (captures / 't.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    return captures, str(project), PanelStore(tmp_path / 'o.db')


class FakePty:
    alive = True

    def __init__(self):
        self.typed = []
        self.meta = {}

    def write(self, data):
        self.typed.append(data)

    # 보관 프로세스가 글을 넣고 Enter 를 친다
    def submit(self, text, paste=True):
        self.typed += [text, '\r']

    def set_meta(self, **values):
        self.meta.update(values)


def append(captures, *rows):
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))


# 쉰 시간: 쉬고 있을 때 마지막 활동 뒤로 흐른 초. 쉬지 않으면(꺼짐, 작업 중, 사용자 확인 대기) None
# 활동은 새 훅 기록(입력, 응답 끝 등), 보내기, 터미널 입력(touch), 초안 저장. 입력을 기다린다는 알림은 활동이 아니다
def test_quiet_counts_from_the_last_activity(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    now = [100.0]
    tab.clock = lambda: now[0]
    tab.touch()
    assert tab.quiet() is None
    tab.pty = FakePty()
    now[0] = 160
    assert tab.quiet() == 60
    tab.touch()
    assert tab.quiet() == 0

    now[0] = 200
    append(captures, {'event': 'notification', 'session_id': 's', 'kind': 'idle_prompt', 'message': '기다린다'})
    assert tab.poll() is True
    assert tab.quiet() == 40
    append(captures, {'event': 'prompt', 'session_id': 's', 'prompt': '다음'})
    tab.poll()
    assert tab.quiet() is None
    now[0] = 300
    append(captures, {'event': 'turn', 'session_id': 's', 'text': 'y', 'prompts': ['다음'], 'items': [{'kind': '보고', 'title': '나', 'body': ''}]})
    tab.poll()
    assert tab.quiet() == 0

    now[0] = 330
    tab.save_draft({'decisions': {}})
    now[0] = 340
    assert tab.quiet() == 10
    asyncio.run(tab.send('보낸 말', []))
    assert tab.quiet() is None


def test_turns_and_decisions_go_to_the_project_journal(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '제안', 'title': '가', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    journal = ProjectJournal(ProjectKey.of(project))
    assert [t['id'] for t in journal.turns(1)] == ['1S-1']
    tab.pty = FakePty()
    asyncio.run(tab.send('보낸 말', [('1S-1-1', 'approve', '좋다')]))
    assert journal.sent() == {'1S-1-1': {'action': 'approve', 'note': '좋다', 'at': journal.sent()['1S-1-1']['at']}}
    assert journal.decisions()[0]['message'] == store.last_message('t')['id']
    assert tab.state()['sent']['1S-1-1']['action'] == 'approve'


def test_turns_of_a_session_this_tab_did_not_open_are_not_written(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '제안', 'title': '가', 'body': ''}])
    # 번호를 받지 못한 훅 기록: 세션 번호가 없어 /clear 를 세어 2 가 된다. 세션 2 는 다른 탭의 것
    ProjectJournal(ProjectKey.of(project)).open_session('other', 'u', 'startup')
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'session_start', 'session_id': 's2', 'source': 'clear'}) + '\n')
        f.write(json.dumps({'event': 'turn', 'session_id': 's2', 'text': 'y', 'items': [{'kind': '보고', 'title': '나', 'body': ''}]}) + '\n')
    AgentTab('t', project, '', store, captures, **CLAUDE)
    assert ProjectJournal(ProjectKey.of(project)).turns(2) == []


def test_sync_records_moves_approved_keep_items_once(tmp_path):
    items = [
        {'kind': '제안', 'tag': 'D', 'title': '가격은 새 값으로', 'body': '근거: #1S-1-1'},
        {'kind': 'W', 'title': '사안: 결정 단위', 'body': ''},                      # 예전 형식
        {'kind': '제안', 'tag': 'D', 'title': '기각될 기록', 'body': ''},
        {'kind': '제안', 'title': '보통 제안', 'body': ''},
        {'kind': '제안', 'tag': 'D', 'title': '가격은 유지', 'body': '근거: #1S-1-2\n대체: D-1'},
    ]
    captures, project, store = setup(tmp_path, items)
    journal = ProjectJournal(ProjectKey.of(project))
    journal.add_decisions([('1S-1-1', 'approve', ''), ('1S-1-2', 'answer', '카드와 섞지 말 것'), ('1S-1-3', 'reject', '아님'), ('1S-1-4', 'approve', '')])
    tab = AgentTab('t', project, '', store, captures, RecordStore(), **CLAUDE)
    assert [(r['ref'], r['text'], r['note']) for r in tab.state()['records']] == [('D-1', '가격은 새 값으로', ''), ('W-1', '사안: 결정 단위', '카드와 섞지 말 것')]

    journal.add_decisions([('1S-1-5', 'approve', '')])
    tab.sync_records()
    tab.sync_records()
    rows = {r['ref']: r for r in tab.state()['records']}
    assert set(rows) == {'D-1', 'W-1', 'D-2'}
    assert rows['D-1']['status'] == 'replaced' and rows['D-2']['replaces'] == 'D-1'
    assert rows['D-2']['item_id'] == '1S-1-5' and rows['D-2']['tab_id'] == 't'


def test_close_held_and_takeover_of_held_item(tmp_path):
    turn1 = [{'kind': '제안', 'title': '전역 상태 분리', 'body': ''}, {'kind': '질문', 'title': '로그 위치', 'body': ''}]
    turn2 = [{'kind': '제안', 'title': '전역 상태 분리, 범위 줄여서', 'body': '', 'parent': '1S-1-1'}]
    captures, project, store = setup(tmp_path, turn1, turn2)
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    tab.journal.add_decisions([('1S-1-1', 'hold', ''), ('1S-1-2', 'hold', '')])
    assert tab.held() == {'1S-1-1', '1S-1-2'}

    # 이어받은 사안을 처리하면 원래 보류 사안을 닫는다
    assert tab.takeovers([('1S-2-1', 'approve', '')]) == [('1S-1-1', 'close', '#1S-2-1 로 이어짐')]
    # 보류 사안 자체를 같이 처리하면 닫지 않는다
    assert tab.takeovers([('1S-2-1', 'approve', ''), ('1S-1-1', 'reject', '')]) == []

    # 보류함에서 닫기는 보류 중인 것만
    assert tab.close_held(['1S-1-2', '1S-2-1']) == ['1S-1-2']
    assert tab.sent()['1S-1-2']['action'] == 'close'
    assert tab.held() == {'1S-1-1'}


def test_clear_saves_decisions_locally_holds_rest_and_types_clear(tmp_path):
    items = [{'kind': '제안', 'tag': 'D', 'title': '이전 판도 계속 공개', 'body': '근거: #1S-1-1'},
             {'kind': '제안', 'tag': 'W', 'title': '판: 게시 시각 번호', 'body': ''},
             {'kind': '제안', 'title': '/clear 권함', 'body': ''}]
    captures, project, store = setup(tmp_path, items)
    tab = AgentTab('t', project, '', store, captures, RecordStore(), **CLAUDE)
    tab.pty = FakePty()
    held = asyncio.run(tab.clear([('1S-1-1', 'approve', ''), ('1S-1-3', 'approve', '')]))
    # 처리하지 않은 사안은 보류로 넘긴다
    assert held == ['1S-1-2']
    assert {k: v['action'] for k, v in tab.sent().items()} == {'1S-1-1': 'approve', '1S-1-3': 'approve', '1S-1-2': 'hold'}
    # 에이전트에게 메시지는 가지 않는다
    assert store.last_message('t') is None
    # 승인한 보존 사안은 기록이 된다
    assert [r['ref'] for r in tab.state()['records']] == ['D-1']
    assert tab.pty.typed == ['/clear', '\r']


def test_note_map_records_responsibility_changes_and_user_requests(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)

    def result(**resp):
        return {'status': 'ok', 'map': {'modules': [{'name': k.replace('_', '.', 1), 'responsibility': v} for k, v in resp.items()]}}

    before = result(l1_a='옛 책임', l1_b='그대로', l0_c='')
    # 지도를 처음 받은 때(앞 지도 없음)나 읽지 못한 지도는 비교하지 않는다
    assert tab.note_map(None, before) == [] and tab.note_map(before, {'status': 'error'}) == []
    # 마지막 턴보다 앞에 보낸 메시지는 이번 변경의 요청이 아니다
    store.db.execute("insert into messages (tab_id, text, created_at) values ('t', '[책임 수정] l1.a: 옛 요청', '2000-01-01T00:00:00+00:00')")
    store.db.commit()
    events = tab.note_map(before, result(l1_a='새 책임', l1_b='그대로', l0_c=''))
    assert [(e['module'], e['before'], e['after'], e['request'], e['turn']) for e in events] == [('l1.a', '옛 책임', '새 책임', None, '1S-1')]

    store.add_message('t', '확인: #1S-1-1 사안 종료됨.\n[책임 수정] l1.a: 더 새 책임\n[새 책임 카드] d: 새 일을 맡는다 → 타당성을 [제안]으로 올린다')
    events = tab.note_map(result(l1_a='새 책임', l1_b='그대로', l0_c=''),
                          result(l1_a='더 새 책임', l1_b='그대로', l0_c='', l2_d='새 일을 맡는다', l2_e=''))
    assert [(e['module'], e['before'], e['request']) for e in events] == [('l1.a', '새 책임', '더 새 책임'), ('l2.d', None, '새 일을 맡는다')]
    history = tab.state()['moduleHistory']
    assert [e['after'] for e in history['l1.a']] == ['새 책임', '더 새 책임']


def test_note_map_keys_modules_by_package_when_several_packages_have_maps(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)

    def result(engine, harness):
        pkg = lambda name, mods: {'package': name, 'modules': [{'name': k, 'responsibility': v} for k, v in mods.items()]}
        return {'status': 'ok', 'map': {'format': 2, 'packages': [pkg('engine', engine), pkg('harness', harness), pkg('web', {})]}}

    store.add_message('t', '[책임 수정] harness/l0.money: 하네스 금액\n[새 책임 카드] engine/ledger: 장부를 맡는다 → 타당성을 [제안]으로 올린다')
    events = tab.note_map(result({'l0.money': '엔진 금액'}, {'l0.money': ''}),
                          result({'l0.money': '엔진 금액', 'l1.ledger': '장부를 맡는다'}, {'l0.money': '하네스 금액'}))
    assert sorted((e['module'], e['request']) for e in events) == [('engine/l1.ledger', '장부를 맡는다'), ('harness/l0.money', '하네스 금액')]
    assert set(tab.state()['moduleHistory']) == {'engine/l1.ledger', 'harness/l0.money'}


def test_argv_runs_launch_line_first_through_a_batch_file(tmp_path):
    captures, project, store = setup(tmp_path, [])
    tab = AgentTab('t', project, '--x', store, captures, **CLAUDE)
    # 실행 환경이 없으면 지금처럼 바로 claude. 이어서 띄우면 마지막 세션을 붙인다
    assert tab.argv() == ['cmd.exe', '/c', 'claude', '--x']
    assert tab.argv(resume=True) == ['cmd.exe', '/c', 'claude', '--x', '--resume', 's']
    tab.set_launch('call "C:\\my envs\\activate.bat" && set PATH=C:\\node18;%PATH%')
    argv = tab.argv(resume=True)
    assert argv[:2] == ['cmd.exe', '/c']
    script = (tmp_path / 'launch' / 't.cmd').read_text(encoding='oem' if os.name == 'nt' else 'utf-8').splitlines()
    assert argv[2] == str(tmp_path / 'launch' / 't.cmd')
    # 한 줄은 따옴표와 %PATH% 를 고치지 않고 그대로 들어간다
    assert script[1] == 'call call "C:\\my envs\\activate.bat" && set PATH=C:\\node18;%PATH%'
    assert script[2].startswith('if errorlevel 1 (')
    assert script[3] == 'claude --x --resume s'
    assert tab.state()['launch'].startswith('call "C:\\my envs')
    tab.set_launch('')
    assert tab.argv() == ['cmd.exe', '/c', 'claude', '--x']


# 대화가 하나도 없는 세션(첫 입력 전, /clear 직후)은 이어서 띄울 수 없다. CLI 가 대화를 찾지 못하고 꺼진다. 그때는 새로 띄운다
def test_resume_only_a_session_with_conversation(tmp_path):
    captures, project, store = setup(tmp_path)
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    assert '--resume' not in tab.argv(resume=True)
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'prompt', 'session_id': 's', 'prompt': '첫 입력'}, ensure_ascii=False) + '\n')
    tab.poll()
    assert tab.argv(resume=True)[-2:] == ['--resume', 's']
    # 대화가 있는 세션을 이어서 띄우면 시작 기록에 그때까지의 줄 수가 남는다
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'session_start', 'session_id': 'r', 'source': 'resume', 'session': 2, 'transcript_rows': 12}) + '\n')
    tab.poll()
    assert tab.argv(resume=True)[-2:] == ['--resume', 'r']


@pytest.mark.skipif(os.name != 'nt', reason='OEM 코드 페이지는 Windows 에만 있다')
def test_set_launch_rejects_characters_cmd_cannot_read(tmp_path):
    captures, project, store = setup(tmp_path)
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    with pytest.raises(ValueError):
        tab.set_launch('echo \U0001F600')
    assert tab.state()['launch'] == ''


def test_starting_until_session_start_after_launch_blocks_send(tmp_path):
    captures, project, store = setup(tmp_path)
    log = captures / 't.jsonl'
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)

    # 띄우기 전(복원 직후)은 시작 중이 아니다
    tab.pty = FakePty()
    assert tab.starting is False
    tab.log.poll()
    tab._start_seq = len(tab.log.events)
    assert tab.state()['starting'] is True
    with pytest.raises(RuntimeError):
        asyncio.run(tab.send('hi', []))
    with pytest.raises(RuntimeError):
        asyncio.run(tab.clear([]))
    assert tab.pty.typed == []

    with log.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'session_start', 'session_id': 's', 'source': 'resume', 'session': 1}) + '\n')
    tab.poll()
    assert tab.starting is False
    asyncio.run(tab.send('hi', []))
    assert tab.pty.typed == ['hi', '\r']


def test_delta_carries_turns_from_the_last_announced_one(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}], [{'kind': '보고', 'title': '나', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    first = tab.delta()
    assert (first['turnsFrom'], first['turnsBefore'], [t['id'] for t in first['turns']]) == (0, None, ['1S-1', '1S-2'])
    assert first['draft'] is None and tab.state()['draft'] == {}
    # 새 턴이 오면 지난 알림의 마지막 턴(이어진 응답이 붙을 수 있다)부터 싣는다
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'turn', 'session_id': 's', 'text': 'x', 'items': [{'kind': '보고', 'title': '다', 'body': ''}]}, ensure_ascii=False) + '\n')
    assert tab.poll() is True
    nxt = tab.delta()
    assert (nxt['turnsFrom'], nxt['turnsBefore'], [t['id'] for t in nxt['turns']]) == (1, '1S-1', ['1S-2', '1S-3'])
    # 새 턴은 세션 파일에도 쓴다
    assert [t['id'] for t in ProjectJournal(ProjectKey.of(project)).turns(1)] == ['1S-1', '1S-2', '1S-3']
    assert [t['id'] for t in tab.state()['turns']] == ['1S-1', '1S-2', '1S-3']


# 응답 수는 턴 끝 기록 수다. 입력만 붙으면 그대로, 응답이 붙으면 는다(서버가 사용량을 다시 받는 신호)
def test_answers_count_turn_ends(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    assert tab.answers == 1
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'prompt', 'session_id': 's', 'prompt': '다음'}) + '\n')
    tab.poll()
    assert tab.answers == 1
    with (captures / 't.jsonl').open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'turn', 'session_id': 's', 'text': 'y', 'items': []}) + '\n')
    tab.poll()
    assert tab.answers == 2


# 모델 교체: 고른 모델은 그 탭에 남고 터미널에는 치지 않는다. /model 은 사용자 전역 기본 모델까지 바꾼다
# 다음에 띄울 때 실행 인자로 넘기고, 떠 있는 세션이 다른 모델로 떴으면 쉴 때 다시 띄울 대상(stale)이 된다. 'default' 는 고른 것을 지운다
def test_set_model_keeps_choice_for_the_next_launch_of_this_tab(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    log = captures / 't.jsonl'
    with log.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'turn', 'session_id': 's', 'text': 'y', 'items': [], 'usage': {'model': 'claude-opus-5-5', 'calls': 1}}) + '\n')
    tab = AgentTab('t', project, '--x', store, captures, **CLAUDE)
    tab.pty = FakePty()
    assert (tab.state()['model'], tab.state()['modelPick']) == ('claude-opus-5-5', None)

    # 실행 인자로 넘기는 값이라 모양이 다른 글은 받지 않는다
    for bad in ['', 'opus; rm', 'a b', '/model', 'x' * 80]:
        with pytest.raises(ValueError):
            tab.set_model(bad)

    # 띄운 적이 없으면(복원 직후) 다시 띄울 대상이 아니다
    tab.set_model('fable')
    assert tab.pty.typed == []
    assert tab.state()['modelPick'] == 'fable'
    assert tab.stale() is False
    assert tab.argv() == ['cmd.exe', '/c', 'claude', '--x', '--model', 'fable']
    assert tab.stale() is False

    tab.set_model('opus')
    assert tab.stale() is True
    # 작업 중에는 미룬다
    with log.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'prompt', 'session_id': 's', 'prompt': '다음'}) + '\n')
    tab.poll()
    assert tab.stale() is False
    with log.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'turn', 'session_id': 's', 'text': 'z', 'items': []}) + '\n')
    tab.poll()
    assert tab.stale() is True

    # 고른 모델은 패널을 다시 켜도 그 탭에 남는다
    assert AgentTab('t', project, '', store, captures, **CLAUDE).state()['modelPick'] == 'opus'
    tab.set_model('default')
    assert tab.state()['modelPick'] is None
    assert '--model' not in tab.argv()


# 카드 글에 단 코멘트는 결정과 함께 남아 화면 상태의 sent 로 돌아간다. 답변 카드가 그 문단과 코멘트를 다시 보여 준다
def test_comments_sent_with_decisions_come_back_in_state(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '제안', 'title': '가', 'body': ''}, {'kind': '보고', 'title': '나', 'body': ''}])
    tab = AgentTab('t', project, '', store, captures, **CLAUDE)
    tab.pty = FakePty()
    comment = {'n': 1, 'start': 0, 'end': 2, 'quote': '가격', 'before': '', 'after': '은 새 값', 'text': '왜?'}
    asyncio.run(tab.send('보낸 말', [('1S-1-1', 'comment', ''), ('1S-1-2', 'confirm', '')], {'1S-1-1': [comment]}))
    sent = tab.state()['sent']
    assert (sent['1S-1-1']['action'], sent['1S-1-1']['comments']) == ('comment', [comment])
    assert 'comments' not in sent['1S-1-2']


# 다른 CLI 의 모델을 고르면 그 탭이 그 CLI 로 바뀐다. 쉴 때 다시 띄우고, 앞 세션은 다른 CLI 의 대화라 이어 가지 않는다
# 그 CLI 의 세션이 생기면 그 대화로 이어서 띄운다. 고른 종류는 패널을 다시 켜도 남는다
def test_switching_agent_relaunches_as_a_new_conversation_of_that_cli(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    log = captures / 't.jsonl'
    with log.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'prompt', 'session_id': 's', 'prompt': '첫 입력'}, ensure_ascii=False) + '\n')
        f.write(json.dumps({'event': 'turn', 'session_id': 's', 'text': 'y', 'items': []}) + '\n')
    tab = AgentTab('t', project, '--dangerously-skip-permissions', store, captures, **CLAUDE)
    tab.pty = FakePty()
    assert tab.argv(resume=True)[-2:] == ['--resume', 's']
    assert tab.stale() is False

    agy = AgyLaunch('agy', ['py', 'hook.py', '--agent', 'agy'], home=tmp_path / 'home')
    tab.set_model('gemini-4-neon-high')
    tab.set_agent('agy', agy, AgyHooks())
    assert tab.stale() is True
    command = tab.argv(resume=True)
    assert command[2:6] == ['agy', '--dangerously-skip-permissions', '--model', 'gemini-4-neon-high']
    assert '--conversation' not in command and '--resume' not in command
    assert tab.state()['agent'] == 'agy'
    # 시작 훅이 첫 입력 때 불리는 CLI 는 띄운 뒤 시작 중으로 보지 않는다(start 가 하는 것을 그대로 해 agy 로 다시 띄운 것으로 친다)
    tab._start_seq, tab._running_hooks = len(tab.log.events), tab.hooks
    assert tab.starting is False

    with log.open('a', encoding='utf-8') as f:
        f.write(json.dumps({'event': 'session_start', 'session_id': 'c1', 'agent': 'agy', 'session': 2}) + '\n')
        f.write(json.dumps({'event': 'prompt', 'session_id': 'c1', 'prompt': '다음'}, ensure_ascii=False) + '\n')
    tab.poll()
    assert tab.argv(resume=True)[-2:] == ['--conversation', 'c1']
    assert store.tab_agent('t') == 'agy'


# 종류를 바꿔도 다시 띄우기 전까지는 앞 CLI 의 시작 규칙으로 본다
# agy 탭을 입력 없이 Claude Code 로 바꾸면, 떠 있는 agy 는 시작 훅을 보내지 않았어도 쉬는 중이라 곧 다시 띄운다
def test_starting_follows_the_running_cli_until_relaunch(tmp_path):
    captures, project, store = setup(tmp_path)
    agy = {'agent': 'agy', 'launch': AgyLaunch('agy', [], home=tmp_path / 'home'), 'hooks': AgyHooks()}
    tab = AgentTab('t', project, '', store, captures, **agy)
    tab.pty = FakePty()
    tab.log.poll()
    tab._start_seq = len(tab.log.events)
    tab._applied = {'model': 'default', 'effort': '', 'agent': 'agy'}
    tab.set_agent('claude', ClaudeLaunch(), ClaudeHooks())
    assert tab.starting is False
    assert tab.stale() is True


class AttachLink:
    def __init__(self, term):
        self.term = term

    def attach(self, tab_id, listeners=None):
        self.term.listeners = listeners
        return self.term


# 창 제목으로 기다림을 알리는 CLI(agy): 제목에 표시가 붙으면 터미널 확인 띠를 띄우고, 빠지면 내린다
# 제어 글이 출력 조각 사이에 걸쳐도 읽는다. 기다리는 동안은 쉬는 것이 아니라 다시 띄우지 않는다
def test_agy_title_raises_and_lowers_terminal_band(tmp_path):
    captures, project, store = setup(tmp_path, [{'kind': '보고', 'title': '가', 'body': ''}])
    agy = {'agent': 'agy', 'launch': AgyLaunch('agy', [], home=tmp_path / 'home'), 'hooks': AgyHooks()}
    tab = AgentTab('t', project, '', store, captures, **agy)
    tab.pty = FakePty()
    tab.poll()
    tab._applied = {'model': 'opus', 'effort': '', 'agent': 'agy'}
    watch = tab.listeners[0]

    watch('\x1b[22;0t\x1b]2;\u2691 1 needs you \u00b7 Antigravity CLI \u00b7 Power')
    assert tab.state()['attention'] is None
    watch('Shell Get-Date Command\x07\x1b[K')
    state = tab.state()
    assert (state['status'], state['attention']['message']) == ('attention', 'PowerShell Get-Date Command')
    assert tab.poll() is True and tab.poll() is False
    assert tab.stale() is False

    watch('\x1b]2;Antigravity CLI \u00b7 PowerShell Get-Date Command\x07')
    assert tab.poll() is True
    assert (tab.state()['status'], tab.state()['attention']) == ('waiting', None)
    assert tab.stale() is True
    # 다른 제어 글(하이퍼링크)은 끝나 있으면 붙들고 있지 않는다
    watch('\x1b]8;;http://x\x07링크\x1b]8;;\x07 화면 글')
    assert tab._title_tail == ''


# 기다리는 중에 서버를 다시 띄우면 보관 프로세스가 남긴 최근 출력의 창 제목으로 되찾는다. Claude Code 는 창 제목을 보지 않는다
def test_attach_recovers_title_wait_and_claude_ignores_titles(tmp_path):
    captures, project, store = setup(tmp_path)
    agy = {'agent': 'agy', 'launch': AgyLaunch('agy', [], home=tmp_path / 'home'), 'hooks': AgyHooks()}
    term = FakePty()
    term.history = lambda: '앞 출력\x1b]2;\u2691 1 needs you \u00b7 Antigravity CLI \u00b7 Run\x07'
    tab = AgentTab('t', project, '', store, captures, link=AttachLink(term), **agy)
    assert tab.attach()
    assert tab.state()['attention']['message'] == 'Run'
    assert term.listeners is tab.listeners

    claude = AgentTab('c', project, '', store, captures, **CLAUDE)
    claude.pty = FakePty()
    claude.listeners[0]('\x1b]0;\u2691 1 needs you \u00b7 x\x07')
    assert claude.state()['attention'] is None

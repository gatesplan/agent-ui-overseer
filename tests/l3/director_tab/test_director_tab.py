import asyncio
import json

from project_manager.l0.director_record import DirectorRecord
from project_manager.l0.panel_store import PanelStore
from project_manager.l1.claude_code import ClaudeHooks, ClaudeLaunch
from project_manager.l3.director_tab import DirectorTab

MCP = {'command': 'py', 'args': ['overseer_mcp.py']}
DIRECTOR_MCP = {'command': 'py', 'args': ['director_mcp.py']}
REST_SECONDS = DirectorTab.REST_SECONDS


class FakePty:
    alive = True

    def __init__(self):
        self.typed = []

    def write(self, data):
        self.typed.append(data)

    def submit(self, text, paste=True):
        self.typed += [text, '\r']


def make(tmp_path, settings, rows=(), record=None):
    folder = tmp_path / 'director'
    folder.mkdir(exist_ok=True)
    captures = tmp_path / 'captures'
    captures.mkdir()
    (captures / 'd.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    return DirectorTab('d', str(folder), '--x', PanelStore(tmp_path / 'o.db'), captures,
                       settings=lambda: dict(settings), mcp=MCP, director_mcp=DIRECTOR_MCP, record=record,
                       agent='claude', launch=ClaudeLaunch(), hooks=ClaudeHooks())


def started(tab, now):
    tab.clock = lambda: now[0]
    tab.pty = FakePty()
    tab.touch()
    return tab


# 디렉터 설정의 모델과 에포트로 띄우고, 패널 도구와 디렉터 도구를 함께 붙인다. 고르지 않은 값은 넘기지 않는다
def test_argv_carries_settings_and_both_tool_servers(tmp_path):
    settings = {'model': 'sonnet', 'effort': 'max'}
    tab = make(tmp_path, settings)
    argv = tab.argv()
    assert argv[:5] == ['cmd.exe', '/c', 'claude', '--x', '--model']
    assert argv[5:8] == ['sonnet', '--effort', 'max']
    i = argv.index('--allowedTools')
    assert argv[i + 1:i + 3] == ['mcp__overseer', 'mcp__director']
    config = json.loads((tmp_path / 'mcp' / 'd.json').read_text(encoding='utf-8'))['mcpServers']
    assert config['overseer']['args'] == ['overseer_mcp.py']
    assert config['director']['args'] == ['director_mcp.py']
    assert config['director']['env'] == {'OVERSEER_DATA': str(tmp_path)}

    settings.update(model='default', effort='')
    argv = tab.argv()
    assert '--model' not in argv and '--effort' not in argv


# 디렉터는 프로젝트 탭처럼 권한 확인 없이 뜬다. 쉬는 동안 사람이 보지 않을 때도 일을 이어 간다
# 탭 인자에 이미 있으면 한 번만 붙인다
def test_argv_skips_permission_prompts_once(tmp_path):
    tab = make(tmp_path, {'model': 'default', 'effort': ''})
    assert tab.argv().count('--dangerously-skip-permissions') == 1
    tab.claude_args = '--dangerously-skip-permissions'
    assert tab.argv().count('--dangerously-skip-permissions') == 1


# 디렉터의 기억은 디렉터 기록이 맡는다. Claude Code 의 자동 기억은 끈다
def test_child_env_turns_off_auto_memory_and_state_marks_director(tmp_path):
    tab = make(tmp_path, {'model': 'default', 'effort': ''})
    env = tab.launch_env({'PATH': 'x'})
    assert env['CLAUDE_CODE_DISABLE_AUTO_MEMORY'] == '1'
    assert env['OVERSEER_TAB'] == 'd'
    assert tab.state()['director'] is True


# 떠 있는 세션이 지금 설정과 다르게 떴으면 쉬고 있을 때만 다시 띄울 대상이다. 작업 중이면 쉴 때까지 미룬다
# 다시 띄우면(argv) 새 설정이 들어가 대상에서 빠진다
def test_stale_when_settings_changed_and_idle(tmp_path):
    settings = {'model': 'opus', 'effort': 'high'}
    tab = make(tmp_path, settings)
    # 띄우기 전(복원 직후)에는 맞출 세션이 없다
    assert tab.stale() is False
    tab.argv()
    tab.pty = FakePty()
    assert tab.stale() is False

    settings.update(model='sonnet', effort='max')
    tab._sending = True
    assert tab.stale() is False
    tab._sending = False
    assert tab.stale() is True

    tab.argv()
    assert tab.stale() is False
    assert tab.pty.typed == []


START = {'event': 'session_start', 'session_id': 'a', 'source': 'startup', 'session': 1}
FIRST = {'event': 'turn', 'session_id': 'a', 'text': 'x', 'items': [{'kind': '질문', 'title': '다음 할 일', 'body': ''}]}


def append(tab, *rows):
    with tab.log.path.open('a', encoding='utf-8') as f:
        f.write(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
    tab.poll()


# 작업도 사용자 입력도 없이 쉬는 시간이 지나면 정리한다. 지난 정리 뒤로 새 경험이 있으면 정리 지시를 한 번 넣는다
# 지시에는 경험 내용 대신 몇 건인지와 번호만 넣는다. 넣은 번호까지 정리한 것으로 적어 다시 넣지 않는다
# 정리 턴이 끝나면 바로 맥락을 비운다. 처리하지 않은 카드는 보류로 넘기지 않는다
def test_rest_reviews_new_experience_then_clears_when_that_turn_ends(tmp_path):
    record = DirectorRecord(tmp_path / 'director')
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, [START, FIRST], record), now)
    record.add_experience('분수 표기를 정한다', '수학', '대분수로 되돌렸다')
    record.add_experience('그림 시간을 잰다', '그림', '6분')
    now[0] = REST_SECONDS - 1
    assert asyncio.run(tab.rest()) is None
    now[0] = REST_SECONDS
    assert asyncio.run(tab.rest()) == 'review'
    prompt = tab.pty.typed[0]
    assert prompt.startswith('쉬는 시간 정리: ') and '2건' in prompt and 'E-1, E-2' in prompt
    assert '분수 표기' not in prompt
    assert record.unreviewed() == []

    # 정리 턴이 끝나기 전에는 비우지 않는다. 입력 대기 알림 같은 다른 기록이 먼저 와도 그렇다
    append(tab, {'event': 'notification', 'session_id': 'a', 'kind': 'idle_prompt', 'message': ''})
    now[0] += 10
    assert asyncio.run(tab.rest()) is None
    append(tab, {'event': 'prompt', 'session_id': 'a', 'prompt': prompt})
    assert asyncio.run(tab.rest()) is None
    append(tab, {'event': 'turn', 'session_id': 'a', 'text': 'y', 'prompts': [prompt],
                 'items': [{'kind': '보고', 'title': '정리 끝', 'body': ''}]})
    assert asyncio.run(tab.rest()) == 'clear'
    assert tab.pty.typed[2:] == ['/clear', '\r']
    assert tab.state()['sent'] == {}

    # 비운 뒤로는 새 턴이 생기기 전까지 다시 비우지 않는다
    assert asyncio.run(tab.rest()) is None
    append(tab, {'event': 'session_start', 'session_id': 'b', 'source': 'clear', 'session': 2})
    now[0] += REST_SECONDS * 3
    assert asyncio.run(tab.rest()) is None
    assert len(tab.pty.typed) == 4


# 정리 지시에 응답이 오지 않은 채 쉬는 시간이 다시 지나면 더 기다리지 않고 비운다
def test_rest_clears_when_the_review_turn_never_comes(tmp_path):
    record = DirectorRecord(tmp_path / 'director')
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, [START, FIRST], record), now)
    record.add_experience('그림 시간을 잰다', '그림', '6분')
    now[0] = REST_SECONDS
    assert asyncio.run(tab.rest()) == 'review'
    tab._sending = False
    now[0] += REST_SECONDS - 1
    assert asyncio.run(tab.rest()) is None
    now[0] += 1
    assert asyncio.run(tab.rest()) == 'clear'


# 새 경험이 없으면 정리 지시 없이 맥락만 비운다. 지금 맥락에 턴이 없으면 비울 것도 없다
def test_rest_clears_without_review_when_nothing_new(tmp_path):
    record = DirectorRecord(tmp_path / 'director')
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, [START], record), now)
    now[0] = REST_SECONDS * 2
    assert asyncio.run(tab.rest()) is None
    append(tab, FIRST)
    now[0] += REST_SECONDS
    assert asyncio.run(tab.rest()) == 'clear'
    assert tab.pty.typed == ['/clear', '\r']


# 디렉터 기록을 받지 않은 탭은 쉬는 시간 정리를 하지 않는다
def test_rest_needs_the_record(tmp_path):
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, [START, FIRST]), now)
    now[0] = REST_SECONDS * 10
    assert asyncio.run(tab.rest()) is None
    assert tab.pty.typed == []


# 맥락을 비우기 전에 올린 카드에 답하면 그 카드의 원문을 답장 끝에 붙인다. 지금 맥락의 카드와 답장에 없는 카드는 붙이지 않는다
def test_send_attaches_cards_from_before_clear(tmp_path):
    rows = [
        {'event': 'session_start', 'session_id': 'a', 'source': 'startup', 'session': 1},
        {'event': 'turn', 'session_id': 'a', 'text': 'x', 'items': [
            {'kind': '질문', 'title': '다음 할 일', 'body': '무엇을 할까요\n\nC1. 쉰다'},
            {'kind': '제안', 'tag': 'D', 'title': '남길 결정', 'body': '근거: #1S-0-1'},
            {'kind': '보고', 'title': '안 고른 카드', 'body': '본문'}]},
        {'event': 'session_start', 'session_id': 'b', 'source': 'clear', 'session': 2},
        {'event': 'turn', 'session_id': 'b', 'text': 'y', 'items': [{'kind': '보고', 'title': '지금 카드', 'body': '지금 본문'}]},
    ]
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, rows), now)
    message = '#1S-1-1 [질문] 다음 할 일 → 답변 C1 쉰다\n#1S-1-2 [제안][D] 남길 결정 → 승인\n#2S-1-1 [보고] 지금 카드 → 확인'
    asyncio.run(tab.send(message, [('1S-1-1', 'answer', ''), ('1S-1-2', 'approve', ''), ('2S-1-1', 'confirm', '')]))
    sent = tab.pty.typed[0]
    head, tail = sent.split('\n\n[지난 맥락의 카드]', 1)
    assert head == message
    assert '#1S-1-1 [질문] 다음 할 일\n무엇을 할까요\n\nC1. 쉰다' in tail
    assert '#1S-1-2 [제안][D] 남길 결정\n근거: #1S-0-1' in tail
    assert '지금 본문' not in tail and '안 고른 카드' not in tail


# 지금 맥락의 카드에만 답하면 그대로 보낸다
def test_send_without_old_cards_is_unchanged(tmp_path):
    rows = [{'event': 'session_start', 'session_id': 'a', 'source': 'startup', 'session': 1},
            {'event': 'turn', 'session_id': 'a', 'text': 'x', 'items': [{'kind': '보고', 'title': '가', 'body': '본문'}]}]
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, rows), now)
    asyncio.run(tab.send('#1S-1-1 [보고] 가 → 확인', [('1S-1-1', 'confirm', '')]))
    assert tab.pty.typed[0] == '#1S-1-1 [보고] 가 → 확인'


# 치프에게 맡긴 작업의 보고를 기다리거나 넣지 않은 보고가 있는 동안은 쉬지 않는다
def test_rest_waits_for_chief_reports(tmp_path):
    from project_manager.l0.work_ledger import WorkLedger
    record = DirectorRecord(tmp_path / 'director')
    work = WorkLedger(tmp_path / 'work')
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, [START, FIRST], record), now)
    tab.work = work
    work.assign('design', '목업')
    now[0] = REST_SECONDS * 3
    assert asyncio.run(tab.rest()) is None
    work.report('J-1', 'design', 'done', '그렸다')
    assert asyncio.run(tab.rest()) is None
    work.mark_delivered([m['id'] for m in work.pending('director')])
    assert asyncio.run(tab.rest()) == 'clear'


# 치프 보고는 디렉터가 쉬고 잠시 조용할 때 글머리를 붙여 새 입력으로 넣는다
def test_take_mail_feeds_reports_when_quiet(tmp_path):
    from project_manager.l0.work_ledger import WorkLedger
    work = WorkLedger(tmp_path / 'work')
    now = [0.0]
    tab = started(make(tmp_path, {'model': 'default', 'effort': ''}, [START, FIRST]), now)
    tab.work = work
    assert asyncio.run(tab.take_mail()) == 0
    work.assign('design', '목업')
    work.report('J-1', 'design', 'question', '색은?')
    now[0] = DirectorTab.MAIL_QUIET - 1
    assert asyncio.run(tab.take_mail()) == 0
    now[0] = DirectorTab.MAIL_QUIET
    assert asyncio.run(tab.take_mail()) == 1
    assert tab.pty.typed[0] == '[치프 보고: design · J-1 · 물을 것 있음]\n색은?'
    assert work.pending('director') == []
    # 보낸 뒤 응답을 기다리는 동안은 넣지 않는다
    work.notice('director', '또')
    now[0] += 10
    assert asyncio.run(tab.take_mail()) == 0

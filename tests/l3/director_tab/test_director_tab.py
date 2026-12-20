import json

from project_manager.l0.panel_store import PanelStore
from project_manager.l3.director_tab import DirectorTab

MCP = {'command': 'py', 'args': ['overseer_mcp.py']}
DIRECTOR_MCP = {'command': 'py', 'args': ['director_mcp.py']}


class FakePty:
    alive = True

    def __init__(self):
        self.typed = []

    def write(self, data):
        self.typed.append(data)

    def submit(self, text, paste=True):
        self.typed += [text, '\r']


def make(tmp_path, settings):
    folder = tmp_path / 'director'
    folder.mkdir()
    captures = tmp_path / 'captures'
    captures.mkdir()
    return DirectorTab('d', str(folder), '--x', PanelStore(tmp_path / 'o.db'), captures,
                       settings=lambda: dict(settings), mcp=MCP, director_mcp=DIRECTOR_MCP)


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

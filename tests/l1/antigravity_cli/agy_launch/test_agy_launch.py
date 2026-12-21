import json

from project_manager.l1.antigravity_cli import AgyLaunch
from project_manager.l1.antigravity_cli.l0.agy_launch.agy_launch import COPY_MARK

HOOK = ['C:/py/python.exe', 'C:/x/scripts/capture_hook.py', '--agent', 'agy']


def test_attach_writes_plugin_with_hooks_and_mcp_for_this_launch(tmp_path):
    launch = AgyLaunch('agy', HOOK, home=tmp_path)
    servers = {'overseer': {'type': 'stdio', 'command': 'py', 'args': ['mcp.py'], 'env': {'OVERSEER_DATA': 'd'}}}
    args = launch.attach(servers, tmp_path / 'mcp' / 't1')
    assert args == ['--add-dir', str(tmp_path / 'mcp' / 't1')]
    plugin = tmp_path / 'mcp' / 't1' / '.agents' / 'plugins' / 'panel'
    assert json.loads((plugin / 'plugin.json').read_text(encoding='utf-8')) == {'name': 'panel'}
    hooks = json.loads((plugin / 'hooks.json').read_text(encoding='utf-8'))['panel']
    assert sorted(hooks) == ['PreInvocation', 'SessionStart', 'Stop']
    assert hooks['Stop'][0]['command'] == '"C:/py/python.exe" "C:/x/scripts/capture_hook.py" "--agent" "agy"'
    # agy 의 MCP 설정은 type 칸을 받지 않는다
    mcp = json.loads((plugin / 'mcp_config.json').read_text(encoding='utf-8'))
    assert mcp == {'mcpServers': {'overseer': {'command': 'py', 'args': ['mcp.py'], 'env': {'OVERSEER_DATA': 'd'}}}}


def test_attach_keeps_hooks_without_servers_and_nothing_without_either(tmp_path):
    assert AgyLaunch('agy', HOOK, home=tmp_path).attach({}, tmp_path / 'a') == ['--add-dir', str(tmp_path / 'a')]
    assert AgyLaunch('agy', [], home=tmp_path).attach({}, tmp_path / 'b') == []


# 고른 폴더만 신뢰 목록에 둔 세션 설정 파일을 넘긴다. 플러그인 폴더(--add-dir) 안에는 두지 않는다
def test_workspace_args_pass_session_only_trust(tmp_path):
    args = AgyLaunch('agy', HOOK, home=tmp_path).workspace_args(tmp_path / 'proj', tmp_path / 'mcp' / 't1')
    assert args == ['--settings', str(tmp_path / 'mcp' / 't1.settings.json')]
    assert json.loads((tmp_path / 'mcp' / 't1.settings.json').read_text(encoding='utf-8')) == {'trustedWorkspaces': [str(tmp_path / 'proj')]}


def test_args_follow_agy_flags():
    launch = AgyLaunch()
    assert launch.model_args('gemini-4-neon-high', '') == ['--model', 'gemini-4-neon-high']
    assert launch.model_args('default', 'low') == ['--effort', 'low']
    assert launch.resume_args('c1') == ['--conversation', 'c1']
    assert launch.headless_args('c1', True, ['--x'])[-3:] == ['--conversation', 'c1', '--x']
    assert '--conversation' not in launch.headless_args('new', False, [])
    assert launch.child_env({'ANTIGRAVITY_CONVERSATION_ID': 'c', 'PATH': 'p'}) == {'PATH': 'p'}


# 사용자 CLAUDE.md 는 ~/.gemini/GEMINI.md, 프로젝트 CLAUDE.md 는 AGENTS.md 로. 원본이 바뀌면 다시 쓰고, 패널이 만들지 않은 파일은 두고
# 프로젝트 복사본은 그 저장소의 로컬 제외 목록에 넣는다
def test_prepare_copies_claude_md_and_keeps_user_files(tmp_path):
    home, project = tmp_path / 'home', tmp_path / 'proj'
    (home / '.claude').mkdir(parents=True)
    (home / '.claude' / 'CLAUDE.md').write_text('# 공통', encoding='utf-8')
    (project / '.git' / 'info').mkdir(parents=True)
    (project / '.git' / 'info' / 'exclude').write_text('# git ls-files --others --exclude-from=.git/info/exclude', encoding='utf-8')
    (project / 'CLAUDE.md').write_text('# 프로젝트', encoding='utf-8')
    launch = AgyLaunch('agy', HOOK, home=home)

    launch.prepare(project)
    assert (home / '.gemini' / 'GEMINI.md').read_text(encoding='utf-8') == f'{COPY_MARK}\n# 공통'
    assert (project / 'AGENTS.md').read_text(encoding='utf-8') == f'{COPY_MARK}\n# 프로젝트'
    exclude = (project / '.git' / 'info' / 'exclude').read_text(encoding='utf-8')
    assert exclude.endswith('\n/AGENTS.md\n')

    (project / 'CLAUDE.md').write_text('# 프로젝트 고침', encoding='utf-8')
    launch.prepare(project)
    assert (project / 'AGENTS.md').read_text(encoding='utf-8') == f'{COPY_MARK}\n# 프로젝트 고침'
    assert (project / '.git' / 'info' / 'exclude').read_text(encoding='utf-8').count('/AGENTS.md') == 1

    (home / '.gemini' / 'GEMINI.md').write_text('사용자가 쓴 지침', encoding='utf-8')
    launch.prepare(project)
    assert (home / '.gemini' / 'GEMINI.md').read_text(encoding='utf-8') == '사용자가 쓴 지침'


def test_prepare_without_claude_md_writes_nothing(tmp_path):
    AgyLaunch('agy', HOOK, home=tmp_path / 'home').prepare(tmp_path)
    assert not (tmp_path / 'AGENTS.md').exists()
    assert not (tmp_path / 'home' / '.gemini').exists()

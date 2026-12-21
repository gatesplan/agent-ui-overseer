from project_manager.l0.tab_activity import TabActivity

AGENTS = frozenset({'claude.exe', 'claude', 'conhost.exe'})

# 탭 터미널(cmd.exe 1) 아래 claude(2), 그 아래 MCP 서버(3, 그 아래 4), 검색 도우미(5), Bash 도구가 띄운 명령(6, 그 아래 7)
PROCS = [
    {'pid': 1, 'ppid': 0, 'name': 'cmd.exe', 'cmd': 'cmd.exe /c claude'},
    {'pid': 2, 'ppid': 1, 'name': 'claude.exe', 'cmd': 'claude --resume x'},
    {'pid': 3, 'ppid': 2, 'name': 'pythonw.exe', 'cmd': 'pythonw scripts/overseer_mcp.py'},
    {'pid': 4, 'ppid': 3, 'name': 'python.exe', 'cmd': 'python child'},
    {'pid': 5, 'ppid': 2, 'name': 'claude.exe', 'cmd': 'claude.exe rg --ant-search-server'},
    {'pid': 6, 'ppid': 2, 'name': 'bash.exe',
     'cmd': "bash.exe -c \"source /tmp/snap.sh && { eval 'uv run pytest -q tests/l0' < /dev/null; } && pwd -P >| /tmp/cwd\""},
    {'pid': 7, 'ppid': 6, 'name': 'python.exe', 'cmd': 'python -m pytest'},
]


# claude 자신과 도우미, MCP 서버(와 그 아래)는 빼고, Bash 도구가 띄운 명령은 실제 명령만 꺼낸다
def test_commands_under_tab_terminal():
    assert TabActivity.commands(1, PROCS, AGENTS) == ['uv run pytest -q tests/l0']
    assert TabActivity.commands(None, PROCS, AGENTS) == []
    assert TabActivity.commands(2, PROCS[:5], AGENTS) == []


# 일하는 중: 턴을 도는 중(working, attention)이거나 턴을 마쳤어도 셸 명령이 돈다. 열어만 둔 탭은 아니다
def test_report_marks_working_tabs(tmp_path):
    a = TabActivity(tmp_path, agents=frozenset({'claude.exe', 'claude'}))
    tabs = [{'id': 't1', 'project': 'shop', 'cwd': 'D:/Projects/shop', 'status': 'waiting', 'pid': 1},
            {'id': 't2', 'project': 'blog', 'cwd': 'D:/Projects/blog', 'status': 'working', 'pid': 99},
            {'id': 't3', 'project': 'idle', 'cwd': 'D:/Projects/idle', 'status': 'waiting', 'pid': 98},
            {'id': 't4', 'project': 'off', 'cwd': 'D:/Projects/off', 'status': 'exited', 'pid': None}]
    assert a.write(tabs) is True
    assert a.write(tabs) is False
    rows = {r['project']: r for r in a.report(PROCS)}
    assert rows['shop']['working'] and rows['shop']['commands'] == ['uv run pytest -q tests/l0']
    assert rows['blog']['working'] and rows['blog']['commands'] == []
    assert not rows['idle']['working'] and not rows['off']['working']


def test_read_without_file_is_empty(tmp_path):
    assert TabActivity(tmp_path).read() == []
    assert TabActivity(tmp_path).report() == []

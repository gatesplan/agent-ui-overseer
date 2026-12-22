import os

from project_manager.l1.child_env import ChildEnv
from project_manager.l1.claude_code import ClaudeLaunch


def test_drops_session_markers_and_uv_venv():
    venv = os.path.join('C:\\', 'Projects', 'project-manager', '.venv')
    conda = os.path.join('C:\\', 'conda', 'envs', 'py310')
    environ = {
        'PATH': os.pathsep.join([os.path.join(venv, 'Scripts'), conda, os.path.join('C:\\', 'Windows')]),
        'VIRTUAL_ENV': venv, 'UV': 'uv.exe', 'UV_RUN_RECURSION_DEPTH': '1',
        'CLAUDECODE': '1', 'CLAUDE_CODE_CHILD_SESSION': '1',
        'CONDA_DEFAULT_ENV': 'py310', 'HOME': 'h',
    }
    env = ChildEnv.build(environ, ClaudeLaunch(), 'tab1', 'C:\\p')
    assert env['PATH'].split(os.pathsep) == [conda, os.path.join('C:\\', 'Windows')]
    for key in ('VIRTUAL_ENV', 'UV', 'UV_RUN_RECURSION_DEPTH', 'CLAUDECODE', 'CLAUDE_CODE_CHILD_SESSION'):
        assert key not in env
    assert env['CONDA_DEFAULT_ENV'] == 'py310'
    assert (env['OVERSEER_TAB'], env['OVERSEER_PROJECT']) == ('tab1', 'C:\\p')
    # 원래 환경은 건드리지 않는다
    assert 'VIRTUAL_ENV' in environ


def test_without_venv_keeps_path():
    env = ChildEnv.build({'PATH': 'a;b'}, ClaudeLaunch(), 't')
    assert env['PATH'] == 'a;b'
    assert 'OVERSEER_PROJECT' not in env


# 패널 탭 안에서 다시 띄운 서버는 그 탭의 표식을 물려받는다. 탭 밖에서 띄우는 claude 에는 넘기지 않는다
def test_without_tab_drops_inherited_tab_marks():
    environ = {'PATH': 'a', 'OVERSEER_TAB': 'old', 'OVERSEER_PROJECT': 'C:\\old', 'OVERSEER_PORT': '47310'}
    env = ChildEnv.build(environ, ClaudeLaunch())
    assert 'OVERSEER_TAB' not in env and 'OVERSEER_PROJECT' not in env
    assert env['OVERSEER_PORT'] == '47310'
    assert ChildEnv.build(environ, ClaudeLaunch(), 'new')['OVERSEER_TAB'] == 'new'

import os

from ...l0.agent_launch import AgentLaunch

# uv run 이 붙이는 변수. PATH 맨 앞의 가상환경 경로는 build 가 따로 뺀다
UV_RUN_VARS = ('VIRTUAL_ENV', 'UV', 'UV_RUN_RECURSION_DEPTH', '_')
# 패널이 탭 세션에 넣는 표식. 서버가 패널 탭 안에서 다시 띄워졌으면 그 탭의 값을 물려받는다
TAB_VARS = ('OVERSEER_TAB', 'OVERSEER_PROJECT')


# 서버 환경을 받아 자식 CLI 에 줄 환경을 돌려준다. 서버가 물려받은 것 중 자식 세션을 바꿔 놓는 것을 걷어 낸다
# - 부모 CLI 세션 표식(그 CLI 의 launch 가 가린다)
# - 서버를 uv run 으로 띄우며 생긴 패널 가상환경. 남으면 자식 세션의 python 이 패널 .venv 로 잡힌다
class ChildEnv:
    # 훅이 탭(OVERSEER_TAB)과 그 프로젝트 폴더(OVERSEER_PROJECT)를 알게 한다
    # 탭이 없으면(탭 밖에서 띄우는 CLI) 서버가 물려받았을 수 있는 탭 표식도 걷어 낸다. 남으면 훅이 남의 탭 기록에 쓴다
    @staticmethod
    def build(environ: dict[str, str], launch: AgentLaunch, tab_id: str | None = None,
              project: str | None = None) -> dict[str, str]:
        env = launch.child_env({k: v for k, v in environ.items() if k.upper() not in UV_RUN_VARS + TAB_VARS})
        venv = environ.get('VIRTUAL_ENV')
        if venv:
            scripts = {os.path.normcase(os.path.join(venv, d)) for d in ('Scripts', 'bin')}
            for key in [k for k in env if k.upper() == 'PATH']:
                env[key] = os.pathsep.join(p for p in env[key].split(os.pathsep) if os.path.normcase(p.rstrip('\\/')) not in scripts)
        if tab_id:
            env['OVERSEER_TAB'] = tab_id
        if project:
            env['OVERSEER_PROJECT'] = project
        return env

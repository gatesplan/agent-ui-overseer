from collections.abc import Callable
from pathlib import Path

from ...l0.panel_store import PanelStore
from ...l0.record_store import RecordStore
from ...l1.pty_link import PtyLink
from ...l2.agent_tab import AgentTab

# 디렉터 도구 MCP 서버 이름. 도구는 mcp__director__experience_add 처럼 보인다
DIRECTOR_MCP = 'director'


# 디렉터 세션 탭. 디렉터 설정의 모델과 에포트로 띄우고 디렉터 도구를 붙인다
# 설정이 바뀌면 떠 있는 세션이 쉴 때 서버가 새 설정으로 이어서 다시 띄운다(AgentTab.stale)
class DirectorTab(AgentTab):
    # settings: 지금 띄울 설정 {model, effort}. model 'default' 와 effort '' 는 고르지 않은 것이라 넘기지 않는다
    # director_mcp: 디렉터 도구 MCP 서버 실행 명령 {command, args}
    def __init__(self, tab_id: str, cwd: str, claude_args: str, store: PanelStore, captures_dir: Path,
                 settings: Callable[[], dict], records: RecordStore | None = None, mcp: dict | None = None,
                 director_mcp: dict | None = None, link: PtyLink | None = None):
        super().__init__(tab_id, cwd, claude_args, store, captures_dir, records, mcp, link)
        self.settings = settings
        self.director_mcp = director_mcp

    def _want(self) -> dict:
        return self.settings()

    def _mcp_servers(self) -> dict[str, dict]:
        servers = super()._mcp_servers()
        if self.director_mcp:
            servers[DIRECTOR_MCP] = {'type': 'stdio', 'command': self.director_mcp['command'],
                                     'args': list(self.director_mcp.get('args', [])), 'env': {'OVERSEER_DATA': str(self.data_dir)}}
        return servers

    # 디렉터의 기억은 디렉터 기록이 맡는다. Claude Code 의 자동 기억은 끈다
    def launch_env(self, environ: dict[str, str]) -> dict[str, str]:
        return {**super().launch_env(environ), 'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1'}

    def state(self, draft: bool = True) -> dict:
        return {**super().state(draft), 'director': True}

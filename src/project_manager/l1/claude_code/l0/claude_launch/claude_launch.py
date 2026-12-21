import json
from pathlib import Path
from typing import override

from .....l0.agent_launch import AgentLaunch

# 부모가 Claude Code 세션이면 물려받는 표식들. 남아 있으면 자식 세션이 하위 세션으로 떠서 대화 기록 저장이 꺼진다
SESSION_MARKERS = (
    'CLAUDECODE', 'CLAUDE_CODE_CHILD_SESSION', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_PID', 'CLAUDE_EFFORT',
    'CLAUDE_CODE_MESSAGING_SOCKET', 'CLAUDE_CODE_MESSAGING_TOKEN', 'CLAUDE_CODE_SESSION_ATTENDED',
    'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_EXECPATH', 'AI_AGENT',
)
# 헤드리스로 띄우는 공통 인자. 입력과 출력을 줄마다 JSON 으로 주고받고, 넣은 입력을 출력에 되돌려 받아 턴이 시작된 것을 안다
HEADLESS = ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--replay-user-messages']


# 세션 실행 인자와 환경의 Claude Code 구현. 패널 훅은 전역 설정에 걸어 두므로(ClaudeSetup) 띄울 때는 MCP 설정 파일만 넘긴다
class ClaudeLaunch(AgentLaunch):
    # command: claude 실행 명령
    def __init__(self, command: str = 'claude'):
        self._command = command

    @override
    def command(self) -> str:
        return self._command

    # claude 자신과 그 도우미(검색 서버 등)
    @override
    def process_names(self) -> frozenset[str]:
        return frozenset({'claude.exe', 'claude'})

    @override
    def model_args(self, model: str, effort: str) -> list[str]:
        args = ['--model', model] if model and model != 'default' else []
        return args + (['--effort', effort] if effort else [])

    @override
    def skip_permissions(self) -> str:
        return '--dangerously-skip-permissions'

    @override
    def resume_args(self, session_id: str) -> list[str]:
        return ['--resume', session_id]

    # MCP 설정 파일을 `<place>.json` 에 쓰고 넘긴다. 붙인 도구는 권한 확인 없이 쓰게 한다. 패널 도구는 기록을 읽고 스펙만 고친다
    @override
    def attach(self, servers: dict[str, dict], place: Path) -> list[str]:
        if not servers:
            return []
        path = place.parent / f'{place.name}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'mcpServers': servers}, ensure_ascii=False, indent=2), encoding='utf-8')
        return ['--mcp-config', str(path), '--allowedTools', *(f'mcp__{name}' for name in servers)]

    @override
    def instructions_args(self, path: Path) -> list[str]:
        return ['--append-system-prompt-file', str(path)]

    @override
    def headless_args(self, session_id: str, resume: bool, args: list[str]) -> list[str]:
        return [*HEADLESS, '--resume' if resume else '--session-id', session_id, *args]

    @override
    def child_env(self, env: dict[str, str]) -> dict[str, str]:
        return {k: v for k, v in env.items() if k.upper() not in SESSION_MARKERS}

    # Claude Code 의 자동 기억
    @override
    def memory_off_env(self) -> dict[str, str]:
        return {'CLAUDE_CODE_DISABLE_AUTO_MEMORY': '1'}

    # Claude Code 의 폴더 신뢰 확인은 터미널 창에서 답한다(탭은 시작 중으로 터미널을 펼친 채 뜬다)
    @override
    def workspace_args(self, cwd: Path, place: Path) -> list[str]:
        return []

    # 지침(CLAUDE.md)은 Claude Code 가 직접 읽는다. 맞출 파일이 없다
    @override
    def prepare(self, cwd: Path) -> None:
        return None

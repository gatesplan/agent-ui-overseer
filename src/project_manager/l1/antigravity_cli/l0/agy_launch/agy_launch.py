import json
from pathlib import Path
from typing import override

from .....l0.agent_launch import AgentLaunch

# agy 가 자기 세션 안에서 띄운 프로세스에 넣는 표식. 남으면 자식 세션이 부모 대화의 것으로 섞일 수 있다
SESSION_MARKERS = ('ANTIGRAVITY_CONVERSATION_ID',)
# 헤드리스로 띄우는 공통 인자. 입력과 출력을 줄마다 JSON 으로 주고받는다. 대화 ID 는 미리 정할 수 없다(첫 출력 줄에 온다)
HEADLESS = ['--input-format', 'stream-json', '--output-format', 'stream-json', '-p', '']
# 띄울 때 붙이는 패널 장치(훅, MCP)의 플러그인 이름. MCP 도구는 `<플러그인>_<서버>` 이름으로 보인다
PLUGIN = 'panel'
# 패널이 거는 훅. 세션 시작은 첫 입력 때 불린다. 입력 훅은 없어 모델을 부르기 전 훅(PreInvocation)의 턴 첫 호출로 안다
HOOK_EVENTS = ('SessionStart', 'PreInvocation', 'Stop')
HOOK_TIMEOUT = 30
# agy 가 읽는 지침 파일에 CLAUDE.md 를 복사할 때 맨 앞에 붙이는 줄. 이 줄로 시작하는 파일만 패널이 다시 쓴다
COPY_MARK = '<!-- 패널이 CLAUDE.md 를 복사한 파일. agy 탭을 띄울 때 원본과 맞춘다 -->'


# 세션 실행 인자와 환경의 Antigravity CLI(agy) 구현
# 패널 훅과 MCP 는 전역 설정에 걸지 않고 띄울 때마다 플러그인 폴더를 만들어 --add-dir 로 붙인다(그 실행에만 적용된다)
# agy 는 CLAUDE.md 를 읽지 않는다. 띄우기 전에 사용자 CLAUDE.md 는 ~/.gemini/GEMINI.md 로, 프로젝트 CLAUDE.md 는 AGENTS.md 로 복사해 둔다
# 복사본은 패널 밖에서 띄운 agy 도 읽는다. 원본이 바뀌면 다음에 agy 탭을 띄울 때 다시 복사한다
class AgyLaunch(AgentLaunch):
    # command: agy 실행 명령. hook: 패널 훅 스크립트를 띄우는 명령 [python, 스크립트, ...]. 없으면 훅을 걸지 않는다
    # home: 사용자 폴더(~/.claude, ~/.gemini 가 있는 곳). 시험에서 바꾼다
    def __init__(self, command: str = 'agy', hook: list[str] | None = None, home: Path | None = None):
        self._command = command
        self.hook = hook or []
        self.home = home or Path.home()

    @override
    def command(self) -> str:
        return self._command

    @override
    def process_names(self) -> frozenset[str]:
        return frozenset({'agy.exe', 'agy'})

    # 모델 값에 에포트가 붙어 있다(gemini-4-neon-high). 따로 고른 에포트가 있으면 --effort 로 넘긴다
    @override
    def model_args(self, model: str, effort: str) -> list[str]:
        args = ['--model', model] if model and model != 'default' else []
        return args + (['--effort', effort] if effort else [])

    @override
    def skip_permissions(self) -> str:
        return '--dangerously-skip-permissions'

    @override
    def resume_args(self, session_id: str) -> list[str]:
        return ['--conversation', session_id]

    # 그 폴더를 신뢰 목록에 둔 세션 설정을 `<place>.settings.json` 에 쓰고 --settings 로 넘긴다. agy 는 이 설정을 저장하지 않는다
    # 신뢰 확인 창이 뜬 채 패널에서 글을 보내면 그 Enter 가 확인 창에 쓰이고 글은 사라진다. agy 탭은 시작을 알 수 없어 그 창을 기다릴 수 없다
    @override
    def workspace_args(self, cwd: Path, place: Path) -> list[str]:
        path = place.with_name(place.name + '.settings.json')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'trustedWorkspaces': [str(cwd)]}, ensure_ascii=False), encoding='utf-8')
        return ['--settings', str(path)]

    # place 폴더 아래 .agents/plugins/panel 에 플러그인을 쓰고 그 폴더를 넘긴다. 훅은 MCP 서버가 없어도 건다
    @override
    def attach(self, servers: dict[str, dict], place: Path) -> list[str]:
        if not servers and not self.hook:
            return []
        plugin = place / '.agents' / 'plugins' / PLUGIN
        plugin.mkdir(parents=True, exist_ok=True)
        self._write(plugin / 'plugin.json', {'name': PLUGIN})
        command = ' '.join(f'"{part}"' for part in self.hook)
        handler = {'type': 'command', 'command': command, 'timeout': HOOK_TIMEOUT}
        self._write(plugin / 'hooks.json', {PLUGIN: {event: [handler] for event in HOOK_EVENTS}} if self.hook else {})
        # agy 의 MCP 설정은 command, args, env 만 받는다
        self._write(plugin / 'mcp_config.json', {'mcpServers': {
            name: {k: v for k, v in server.items() if k in ('command', 'args', 'env')} for name, server in servers.items()}})
        return ['--add-dir', str(place)]

    # 지침 파일을 넘기는 인자가 없다. 그 글을 규칙(rules/AGENTS.md)으로 든 플러그인 폴더를 만들어 붙인다
    @override
    def instructions_args(self, path: Path) -> list[str]:
        place = path.parent / f'{path.stem}-agy'
        plugin = place / '.agents' / 'plugins' / 'instructions'
        (plugin / 'rules').mkdir(parents=True, exist_ok=True)
        self._write(plugin / 'plugin.json', {'name': 'instructions'})
        (plugin / 'rules' / 'AGENTS.md').write_text(path.read_text(encoding='utf-8'), encoding='utf-8')
        return ['--add-dir', str(place)]

    # 새 대화는 ID 를 미리 정할 수 없어 session_id 를 넘기지 않는다
    @override
    def headless_args(self, session_id: str, resume: bool, args: list[str]) -> list[str]:
        return [*HEADLESS, *(self.resume_args(session_id) if resume else []), *args]

    @override
    def child_env(self, env: dict[str, str]) -> dict[str, str]:
        return {k: v for k, v in env.items() if k.upper() not in SESSION_MARKERS}

    # agy 에는 패널이 끌 자동 기억이 없다
    @override
    def memory_off_env(self) -> dict[str, str]:
        return {}

    @override
    def prepare(self, cwd: Path) -> None:
        self._copy(self.home / '.claude' / 'CLAUDE.md', self.home / '.gemini' / 'GEMINI.md')
        if self._copy(cwd / 'CLAUDE.md', cwd / 'AGENTS.md'):
            self._exclude(cwd, 'AGENTS.md')

    # 원본이 있고 복사본이 원본과 다르면 다시 쓴다. 패널이 만든 복사본이 아닌 파일(사용자가 쓴 AGENTS.md 등)은 건드리지 않는다
    # 복사본이 있으면(이미 맞았거나 새로 썼으면) True
    def _copy(self, source: Path, target: Path) -> bool:
        if not source.is_file():
            return False
        text = f'{COPY_MARK}\n{source.read_text(encoding="utf-8")}'
        if target.is_file():
            current = target.read_text(encoding='utf-8')
            if not current.startswith(COPY_MARK):
                return False
            if current == text:
                return True
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding='utf-8')
        return True

    # 복사본을 그 저장소의 로컬 제외 목록(.git/info/exclude)에 넣는다. 원본의 복사라 저장소에 올리지 않는다
    @staticmethod
    def _exclude(cwd: Path, name: str) -> None:
        info = cwd / '.git' / 'info'
        if not (cwd / '.git').is_dir():
            return
        exclude = info / 'exclude'
        lines = exclude.read_text(encoding='utf-8').splitlines() if exclude.is_file() else []
        if f'/{name}' in lines:
            return
        info.mkdir(parents=True, exist_ok=True)
        with exclude.open('a', encoding='utf-8') as f:
            f.write(('\n' if lines and lines[-1] else '') + f'/{name}\n')

    @staticmethod
    def _write(path: Path, data: dict) -> None:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')

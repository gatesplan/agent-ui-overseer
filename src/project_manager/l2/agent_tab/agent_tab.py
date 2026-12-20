import asyncio
import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

from loguru import logger

from ...l0.capture_log import CaptureLog
from ...l0.launch_env import LaunchEnv
from ...l0.module_map import ModuleMap
from ...l0.panel_store import PanelStore
from ...l0.permission_gate import PermissionGate
from ...l0.project_journal import ProjectJournal
from ...l0.project_key import ProjectKey
from ...l0.record_store import RecordStore
from ...l0.turn_builder import TurnBuilder
from ...l1.pty_link import PtyLink, PtyTerminal

# 부모가 Claude Code 세션이면 물려받는 표식들. 남아 있으면 자식 세션이 하위 세션으로 떠서 대화 기록 저장이 꺼진다
SESSION_MARKERS = (
    'CLAUDECODE', 'CLAUDE_CODE_CHILD_SESSION', 'CLAUDE_CODE_SESSION_ID', 'CLAUDE_PID', 'CLAUDE_EFFORT',
    'CLAUDE_CODE_MESSAGING_SOCKET', 'CLAUDE_CODE_MESSAGING_TOKEN', 'CLAUDE_CODE_SESSION_ATTENDED',
    'CLAUDE_CODE_ENTRYPOINT', 'CLAUDE_CODE_EXECPATH', 'AI_AGENT',
)
# uv run 이 붙이는 변수. PATH 맨 앞의 가상환경 경로는 child_env 가 따로 뺀다
UV_RUN_VARS = ('VIRTUAL_ENV', 'UV', 'UV_RUN_RECURSION_DEPTH', '_')
# 패널이 탭 세션에 넣는 표식. 서버가 패널 탭 안에서 다시 띄워졌으면 그 탭의 값을 물려받는다
TAB_VARS = ('OVERSEER_TAB', 'OVERSEER_PROJECT')
# 보존 사안 본문의 대체 대상: `대체: D-3`
REPLACES = re.compile(r'^대체:\s*([DW]-\d+)', re.M)
# claude 에 붙이는 결정 아카이브 조회와 스펙 도구 MCP 서버 이름. 도구는 mcp__overseer__records 처럼 보인다
MCP_NAME = 'overseer'
# 보류 사안을 패널에서 끝내는 처리. 에이전트에게는 보내지 않는다
CLOSE = 'close'
# 보존 사안을 아카이브에 넣는 처리
KEEP_ACTIONS = ('approve', 'answer')
# 모듈 패널에서 보낸 책임 수정, 새 책임 카드 줄. 책임이 바뀐 모듈을 사용자가 요청한 것인지 가린다
RESP_LINE = re.compile(r'^\[책임 수정\] (\S+): (.*)$', re.M)
CARD_LINE = re.compile(r'^\[새 책임 카드\] (?:([^:\n]+): )?(.*?)(?: → .*)?$', re.M)
# --model 에 넘길 수 있는 값. 별칭(opus)이나 모델 ID(claude-opus-4-8, sonnet[1m]). 실행 인자로 그대로 넘기므로 다른 글자는 받지 않는다
MODEL_VALUE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,63}$')


# 패널 탭 하나. claude 프로세스, 훅 기록, 프로젝트 세션 이력을 묶고 화면에 줄 상태를 만든다
# 사안과 결정은 프로젝트 `.overseer/` 의 세션 파일에 쓰고, 보낸 메시지와 초안은 패널 저장소에 둔다
class AgentTab:
    # records: 프로젝트 결정 아카이브. 승인된 보존 사안을 옮긴다. 없으면 옮기지 않는다
    # link: 보관 프로세스 연결. claude 터미널은 그 프로세스에 맡겨 서버를 다시 띄워도 끊기지 않는다. 없으면 띄우지 못한다
    def __init__(self, tab_id: str, cwd: str, claude_args: str, store: PanelStore, captures_dir: Path,
                 records: RecordStore | None = None, mcp: dict | None = None, link: PtyLink | None = None):
        self.id = tab_id
        self.link = link
        # 결정 아카이브 조회 MCP 서버 실행 명령 {command, args}. 있으면 claude 에 --mcp-config 로 붙인다
        self.mcp = mcp
        self.data_dir = captures_dir.parent
        self.cwd = cwd
        self.claude_args = claude_args
        self.store = store
        self.log = CaptureLog(captures_dir / f'{tab_id}.jsonl')
        self.builder = TurnBuilder()
        self.pty: PtyTerminal | None = None
        # 터미널 창이 붙어 듣는 출력. 다시 띄워 터미널이 바뀌어도 그대로 이어 붙인다
        self.listeners: list = []
        self._sending = False
        self._was_alive = False
        # 사용자가 터미널에서 응답한 시점의 기록 위치. 그보다 앞선 확인 알림은 처리된 것으로 본다
        self._ack_seq = -1
        # 이번 실행을 띄운 시점의 기록 위치. 그 뒤 시작 기록이 오기 전에는 시작 중(확인 창이 떠 있을 수 있다)
        self._start_seq: int | None = None
        # 조립한 턴과 그때의 기록 수. 기록이 늘지 않았으면 다시 조립하지 않는다
        self._built: tuple[int, dict] | None = None
        # 세션 파일에 맞춰 본 턴 수. 그 앞 턴은 바뀌지 않으니 마지막으로 본 턴부터 다시 본다
        self._journaled = 0
        # 마지막 탭 알림에 실은 턴 수. 다음 알림은 그 마지막 턴부터 싣는다
        self._announced = 0
        # 패널에서 고른 모델(--model 값). 없으면 사용자 전역 기본 모델로 뜬다. 패널을 다시 켜도 그 탭에 남는다
        self.model = store.tab_model(tab_id)
        # 지금 세션을 띄울 때 넘긴 설정 {model, effort}. 띄우기 전(복원 직후)에는 None
        self._applied: dict | None = None
        # 쉴 때 이어서 다시 띄우라는 요청. 패널 도구처럼 세션을 새로 띄워야 바뀌는 것을 고쳤을 때(restart_server.ps1 -Tabs)
        self._relaunch = False
        # 쉰 시간을 재는 시계(초). 마지막 활동 시각부터 잰다. 서버를 다시 띄우면 그때부터 다시 잰다
        self.clock = time.monotonic
        self._active_at = self.clock()
        self.gate = PermissionGate(captures_dir.parent / 'permissions', None)
        self.records = records
        self.project = ProjectKey.of(cwd)
        self.journal = ProjectJournal(self.project)
        self.launch = LaunchEnv(cwd)
        self.log.poll()
        self.write_journal()
        self.sync_records()

    # 보관 프로세스에 세션을 띄운다. 띄우지 못하면 RuntimeError
    def start(self, resume: bool = False, rows: int = 40, cols: int = 120) -> None:
        if not self.link:
            raise RuntimeError('보관 프로세스 연결이 없어 띄우지 못한다')
        env = self.launch_env(dict(os.environ))
        argv = self.argv(resume)
        self.log.poll()
        self._start_seq = len(self.log.events)
        self._relaunch = False
        self.pty = self.link.spawn(self.id, argv, self.cwd, env, rows, cols, self._kept(), self.listeners)
        self._was_alive = True

    # 서버를 다시 띄운 뒤: 보관 프로세스에 이 탭의 세션이 떠 있으면 다시 붙고 맡겨 둔 상태를 돌려받는다. 붙었으면 True
    def attach(self) -> bool:
        if not self.link or self.alive:
            return self.alive
        term = self.link.attach(self.id, self.listeners)
        if not term:
            return False
        self.pty = term
        self._start_seq = term.meta.get('start_seq')
        self._applied = term.meta.get('applied')
        self._ack_seq = term.meta.get('ack_seq', -1)
        self._was_alive = True
        logger.info(f"떠 있던 세션에 다시 붙었다: tab={self.id}")
        return True

    # 보관 프로세스에 세션과 함께 맡기는 상태. 서버 메모리에만 두면 서버를 다시 띄울 때 사라진다
    def _kept(self) -> dict:
        return {'start_seq': self._start_seq, 'applied': self._applied, 'ack_seq': self._ack_seq}

    # 탭을 띄울 명령. 프로젝트에 실행 환경 한 줄이 있으면 그 줄을 먼저 실행하는 배치 파일로 띄운다
    def argv(self, resume: bool = False) -> list[str]:
        claude = ['claude', *shlex.split(self.claude_args), *self._launch_args()]
        servers = self._mcp_servers()
        if servers:
            # 붙인 도구는 권한 확인 없이 쓰게 한다. 패널 도구는 기록을 읽고 스펙만 고친다
            claude += ['--mcp-config', str(self._mcp_config(servers)), '--allowedTools', *(f'mcp__{name}' for name in servers)]
        session_id = self._build()['session_id']
        if resume and session_id and self._has_conversation(session_id):
            claude += ['--resume', session_id]
        launch = self.launch.command()
        if not launch:
            return ['cmd.exe', '/c', *claude]
        return ['cmd.exe', '/c', str(self._launch_script(launch, claude))]

    # 실행 환경 한 줄을 먼저 실행하고 claude 를 띄우는 배치 파일. 한 줄은 고치지 않고 그대로 넣는다(따옴표, %PATH% 등)
    # 그 줄이 실패하면 claude 를 띄우지 않고 터미널에 알린다. cmd 가 읽는 OEM 코드 페이지로 쓴다
    def _launch_script(self, launch: str, claude: list[str]) -> Path:
        path = self.data_dir / 'launch' / f'{self.id}.cmd'
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = ['@echo off', f'call {launch}',
                 'if errorlevel 1 (echo [overseer] launch env failed & exit /b 1)',
                 subprocess.list2cmdline(claude)]
        path.write_text('\n'.join(lines) + '\n', encoding='oem' if os.name == 'nt' else 'utf-8', newline='\r\n')
        return path

    # 실행 환경 한 줄을 바꾼다. 떠 있는 세션에는 다시 띄울 때 적용된다
    # 배치 파일에 쓸 수 없는 글자(OEM 코드 페이지 밖)가 있으면 ValueError
    def set_launch(self, command: str) -> None:
        if os.name == 'nt':
            try:
                command.encode('oem')
            except UnicodeEncodeError:
                raise ValueError('실행 환경 한 줄에 cmd 가 읽지 못하는 글자가 있다')
        self.launch.save(command)
        logger.info(f"실행 환경: tab={self.id}, command={self.launch.command()!r}")

    # 이어서 띄울 대화가 있는 세션인가. 첫 입력 전이나 /clear 직후의 세션은 대화가 없어 CLI 가 찾지 못하고 꺼진다
    # 입력이나 응답 기록, 또는 대화가 있는 채로 시작한 기록(transcript_rows)이 있으면 대화가 있다
    def _has_conversation(self, session_id: str) -> bool:
        return any(e.get('session_id') == session_id and (e.get('event') in ('prompt', 'turn') or (e.get('transcript_rows') or 0) > 0)
                   for e in self.log.events)

    # claude 에 덧붙일 실행 인자: 띄울 설정의 모델과 에포트. 넘긴 설정을 남겨 바뀌었는지 가린다(stale)
    def _launch_args(self) -> list[str]:
        want = self._want()
        self._applied = want
        args = ['--model', want['model']] if want['model'] != 'default' else []
        return args + (['--effort', want['effort']] if want['effort'] else [])

    # 붙일 MCP 서버 {이름: 설정}. 패널 도구 서버에는 조회할 프로젝트와 기록 폴더를 서버 환경으로 넘긴다
    def _mcp_servers(self) -> dict[str, dict]:
        if not self.mcp:
            return {}
        return {MCP_NAME: {'type': 'stdio', 'command': self.mcp['command'], 'args': list(self.mcp.get('args', [])),
                           'env': {'OVERSEER_DATA': str(self.data_dir), 'OVERSEER_PROJECT': self.cwd}}}

    # 탭마다 MCP 설정 파일을 쓴다
    def _mcp_config(self, servers: dict[str, dict]) -> Path:
        path = self.data_dir / 'mcp' / f'{self.id}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'mcpServers': servers}, ensure_ascii=False, indent=2), encoding='utf-8')
        return path

    # 이 탭의 claude 를 띄울 환경
    def launch_env(self, environ: dict[str, str]) -> dict[str, str]:
        return self.child_env(environ, self.id, self.cwd)

    # 자식 claude 에 줄 환경. 서버가 물려받은 것 중 자식 세션을 바꿔 놓는 것을 걷어 낸다
    # - 부모 Claude Code 세션 표식
    # - 서버를 uv run 으로 띄우며 생긴 패널 가상환경. 남으면 자식 세션의 python 이 패널 .venv 로 잡힌다
    # 훅이 탭(OVERSEER_TAB)과 그 프로젝트 폴더(OVERSEER_PROJECT)를 알게 한다
    # 탭이 없으면(탭 밖에서 띄우는 claude) 서버가 물려받았을 수 있는 탭 표식도 걷어 낸다. 남으면 훅이 남의 탭 기록에 쓴다
    @staticmethod
    def child_env(environ: dict[str, str], tab_id: str | None = None, project: str | None = None) -> dict[str, str]:
        env = {k: v for k, v in environ.items() if k.upper() not in SESSION_MARKERS + UV_RUN_VARS + TAB_VARS}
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

    @property
    def alive(self) -> bool:
        return bool(self.pty and self.pty.alive)

    # 띄웠는데 아직 시작 기록이 없다. 시작 훅은 폴더 신뢰 같은 시작 확인 창이 닫혀야 불린다
    # 이때 붙여넣으면 입력이 확인 창으로 간다
    @property
    def starting(self) -> bool:
        if not self.alive or self._start_seq is None:
            return False
        return not any(e.get('event') == 'session_start' for e in self.log.events[self._start_seq:])

    # 에이전트가 응답을 마친 횟수(턴 끝 기록 수). 늘었으면 방금 응답이 끝난 것이다
    @property
    def answers(self) -> int:
        return sum(1 for e in self.log.events if e.get('event') == 'turn')

    # 훅 기록을 턴으로 조립한 것. 기록은 덧붙기만 하니 기록 수가 같으면 지난 결과를 쓴다. 받은 쪽은 고치지 않는다
    def _build(self) -> dict:
        n = len(self.log.events)
        if not self._built or self._built[0] != n:
            self._built = (n, self.builder.build(self.log.events))
        return self._built[1]

    # 새 훅 기록이 붙었거나 프로세스가 끝났으면 True
    def poll(self) -> bool:
        seen = len(self.log.events)
        changed = self.log.poll()
        if changed:
            self._sending = False
            self.write_journal()
            if any(not TurnBuilder.status_only(e) for e in self.log.events[seen:]):
                self.touch()
        if self._was_alive and not self.alive:
            self._was_alive = False
            changed = True
        return changed

    # comments: {사안 ID: [카드 글의 한 부분에 단 코멘트]}. 결정과 함께 세션 이력에 남긴다
    async def send(self, message: str, decisions: list[tuple[str, str, str]],
                   comments: dict[str, list[dict]] | None = None) -> None:
        if not self.alive:
            raise RuntimeError('세션이 떠 있지 않다')
        if self.starting:
            raise RuntimeError('세션이 시작 중이다. 시작 확인 창은 터미널에서 처리한다')
        message_id = self.store.add_message(self.id, message)
        self.journal.add_decisions(decisions + self.takeovers(decisions), message_id, comments)
        self.sync_records()
        logger.info(f"전송: tab={self.id}, decisions={len(decisions)}, len={len(message)}")
        self._sending = True
        self.touch()
        try:
            await asyncio.to_thread(self.pty.submit, message, True)
        except RuntimeError:
            self._sending = False
            raise

    # 결정 저장 후 /clear: 고른 처리를 패널에만 저장하고 맥락을 지운다. 곧 지울 맥락이라 에이전트에게는 보내지 않는다
    # 아직 처리하지 않은 사안은 보류로 남겨 보류함에서 꺼낼 수 있게 한다. 보류로 넘긴 사안 ID 를 돌려준다
    async def clear(self, decisions: list[tuple[str, str, str]], comments: dict[str, list[dict]] | None = None) -> list[str]:
        if not self.alive:
            raise RuntimeError('세션이 떠 있지 않다')
        if self.starting:
            raise RuntimeError('세션이 시작 중이다. 시작 확인 창은 터미널에서 처리한다')
        built = self._build()
        if built['pending'] is not None or self._sending:
            raise RuntimeError('에이전트가 작업 중이다')
        sent = self.sent(built)
        decided = {item_id for item_id, _, _ in decisions}
        holds = [i['id'] for t in built['turns'] for i in t['items'] if i['id'] not in sent and i['id'] not in decided]
        self.journal.add_decisions(decisions + self.takeovers(decisions) + [(i, 'hold', '') for i in holds], comments=comments)
        self.sync_records()
        logger.info(f"clear: tab={self.id}, decisions={len(decisions)}, held={holds}")
        self.touch()
        await asyncio.to_thread(self.pty.submit, '/clear', False)
        return holds

    # 모델 교체: 고른 모델을 이 탭에 남긴다. 'default' 는 고른 것을 지운다(전역 기본 모델로 뜬다)
    # 터미널에 /model 을 치지 않는다. /model 은 사용자 전역 설정의 새 세션 기본 모델까지 바꾸고, 대화 중에는 확인 창을 띄운다
    # 떠 있는 세션은 쉴 때 서버가 이어서 다시 띄워 바꾼다(stale)
    def set_model(self, value: str) -> None:
        if not MODEL_VALUE.match(value):
            raise ValueError(f'모델 값이 아니다: {value!r}')
        self.model = None if value == 'default' else value
        self.store.set_tab_model(self.id, self.model)
        logger.info(f"모델 교체: tab={self.id}, value={value}")

    # 띄울 설정 {model, effort}. model 'default' 와 effort '' 는 고르지 않은 것이라 실행 인자로 넘기지 않는다
    def _want(self) -> dict:
        return {'model': self.model or 'default', 'effort': ''}

    # 떠 있는 세션이 지금 띄울 설정과 다르게 떴거나 다시 띄우라는 요청을 받았고, 쉬고 있어 다시 띄워도 된다
    # 시작 중이거나 작업 중이거나 사용자 확인을 기다리면 False
    def stale(self) -> bool:
        changed = self._relaunch or (self._applied is not None and self._want() != self._applied)
        return changed and self._idle()

    # 쉴 때 이어서 다시 띄우라고 표시한다. 떠 있지 않으면 False
    def request_relaunch(self) -> bool:
        if not self.alive:
            return False
        self._relaunch = True
        logger.info(f"쉴 때 다시 띄우기 요청: tab={self.id}")
        return True

    # 쉰 시간(초): 쉬고 있을 때 마지막 활동 뒤로 흐른 시간. 쉬지 않으면(꺼짐, 시작 중, 작업 중, 사용자 확인 대기) None
    # 활동은 새 훅 기록(입력 대기 알림 빼고), 보내기, 터미널 입력, 작성 중인 처리 저장이다
    def quiet(self) -> float | None:
        return self.clock() - self._active_at if self._idle() else None

    # 사용자나 에이전트가 움직였다. 쉰 시간을 처음부터 다시 잰다. 서버는 터미널 입력이 들어올 때 부른다
    def touch(self) -> None:
        self._active_at = self.clock()

    def _idle(self) -> bool:
        if not self.alive or self.starting or self._sending:
            return False
        built = self._build()
        attention = built['attention'] and built['attention']['seq'] > self._ack_seq
        return built['pending'] is None and not built['permission'] and not attention

    # 마지막 응답의 모델 ID. 응답이 없으면 None
    @staticmethod
    def _last_model(built: dict) -> str | None:
        for turn in reversed(built['turns']):
            model = (turn.get('usage') or {}).get('model')
            if model:
                return model
        return None

    # 보류 사안을 이어받은 사안(출처가 보류 사안)을 처리하면 원래 보류 사안을 닫는 결정. 에이전트에게는 보내지 않는다
    def takeovers(self, decisions: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
        held = self.held()
        decided = {item_id for item_id, _, _ in decisions}
        items = {i['id']: i for t in self._build()['turns'] for i in t['items']}
        closes = {}
        for item_id, _, _ in decisions:
            parent = (items.get(item_id) or {}).get('parent')
            if parent in held and parent not in decided and parent not in closes:
                closes[parent] = (parent, CLOSE, f'#{item_id} 로 이어짐')
        return list(closes.values())

    # 이 탭의 세션들에서 사안마다 마지막 결정 {action, note, at}. 코멘트를 단 결정이면 comments 도 있다
    def sent(self, built: dict | None = None) -> dict[str, dict]:
        built = built or self._build()
        return self.journal.sent({t['session'] for t in built['turns']} | {built['session']})

    # 이 탭이 연 세션의 턴을 프로젝트 세션 파일에 쓴다. 번호를 받지 못한 세션(파일 주인이 이 탭이 아님)은 쓰지 않는다
    # 지난번에 본 마지막 턴부터만 본다. 그 앞 턴은 바뀌지 않고, 마지막 턴은 이어진 응답이 붙을 수 있다
    def write_journal(self) -> None:
        turns = self._build()['turns']
        start = max(0, min(self._journaled, len(turns)) - 1)
        self._journaled = len(turns)
        owned: dict[int, bool] = {}
        for t in turns[start:]:
            if t['session'] not in owned:
                owned[t['session']] = self.journal.owner(t['session']) == self.id
            if owned[t['session']]:
                self.journal.write_turn(t)

    # 모듈 지도가 바뀌었을 때 책임이 바뀐 모듈을 지금 세션 파일에 남긴다. 남긴 사건 목록
    # 마지막 턴 뒤에 보낸 메시지가 그 모듈의 책임 수정이나 새 책임 카드면 사용자가 요청한 변경(request)이다
    def note_map(self, before: dict | None, after: dict | None) -> list[dict]:
        old, new = ModuleMap.responsibilities(before), ModuleMap.responsibilities(after)
        if old is None or new is None:
            return []
        built = self._build()
        n = built['session']
        if self.journal.owner(n) != self.id:
            return []
        last = next((t for t in reversed(built['turns']) if t['session'] == n), None)
        message = self.store.last_message(self.id)
        text = message['text'] if message and (not last or (message['created_at'] or '') >= (last['at'] or '')) else ''
        asked = {m.group(1): m.group(2).strip() for m in RESP_LINE.finditer(text)}
        cards = [(m.group(1) or '').strip() for m in CARD_LINE.finditer(text)]
        events = []
        for name, resp in new.items():
            prev = old.get(name)
            if prev == resp or (prev is None and not resp):
                continue
            # 새 책임 카드는 '패키지/끝 이름' 으로 온다. 예전 줄은 끝 이름만
            bare = name.rsplit('/', 1)[-1]
            short = bare.rsplit('.', 1)[-1]
            called = {name, short, name[:len(name) - len(bare)] + short}
            request = asked.get(name, asked.get(bare))
            if request is None and prev is None and any(c in called for c in cards):
                request = next(m.group(2).strip() for m in CARD_LINE.finditer(text) if (m.group(1) or '').strip() in called)
            event = {'module': name, 'before': prev, 'after': resp, 'request': request, 'turn': last['id'] if last else None}
            self.journal.add_module_change(n, event)
            events.append(event)
        if events:
            logger.info(f"책임 변경: tab={self.id}, modules={[e['module'] for e in events]}")
        return events

    # 지금 보류 중인 사안 ID
    def held(self) -> set[str]:
        return {k for k, v in self.sent().items() if v['action'] == 'hold'}

    # 보류함에서 닫기: 보류 중인 사안만 패널에서 끝낸다. 에이전트에게 보내지 않는다. 닫은 ID 를 돌려준다
    def close_held(self, ids: list[str]) -> list[str]:
        closing = [i for i in ids if i in self.held()]
        if closing:
            self.journal.add_decisions([(i, CLOSE, '') for i in closing])
            logger.info(f"보류 닫기: tab={self.id}, ids={closing}")
        return closing

    def close(self) -> None:
        # 결정을 기다리던 권한 훅을 풀어 준다. 안 풀면 훅이 시간이 다 될 때까지 남는다
        permission = self._build()['permission']
        if permission:
            self.gate.decide(permission['request_id'], 'terminal')
        if self.pty:
            self.pty.terminate()

    # 보낸 결정 중 승인(또는 답변)한 보존 사안을 아카이브로 옮긴다. 이미 옮긴 것은 그대로 둔다
    def sync_records(self) -> list[dict]:
        if not self.records:
            return []
        built = self._build()
        sent = self.sent(built)
        added = []
        for turn in built['turns']:
            for item in turn['items']:
                decision = sent.get(item['id'])
                if item.get('tag') not in ('D', 'W') or not decision or decision['action'] not in KEEP_ACTIONS:
                    continue
                replaces = REPLACES.search(item.get('body') or '')
                added.append(self.records.add(self.project, item['tag'], item['title'], item.get('body') or '', decision['note'],
                                              self.id, item['id'], replaces.group(1) if replaces else None))
        return added

    # 화면의 권한 결정. behavior: allow | deny | terminal
    def decide_permission(self, request_id: str, behavior: str, message: str = '') -> None:
        logger.info(f"권한 결정 전달: tab={self.id}, request={request_id}, behavior={behavior}")
        self.gate.decide(request_id, behavior, message)

    # 화면에서 작성 중인 처리. state() 의 draft 로 돌아간다
    def save_draft(self, draft: dict) -> None:
        self.store.save_draft(self.id, draft)
        self.touch()

    # 터미널 창에 입력이 들어오면 떠 있던 확인 알림은 사용자가 본 것으로 친다. 알림을 내렸으면 True
    def acknowledge(self) -> bool:
        attention = self._build()['attention']
        if not attention or attention['seq'] <= self._ack_seq:
            return False
        self._ack_seq = len(self.log.events) - 1
        if self.pty:
            self.pty.set_meta(ack_seq=self._ack_seq)
        return True

    # 탭 알림에 실을 상태. 지난 알림의 마지막 턴부터만 싣는다(turnsFrom 번째부터, 그 앞 턴 ID 는 turnsBefore)
    # 앞 턴은 바뀌지 않는다. 화면은 가진 턴 뒤에 이어 붙이고, 자리가 맞지 않으면 전체 상태를 다시 받는다
    # 초안은 화면이 처음 한 번만 읽으니 싣지 않는다
    def delta(self) -> dict:
        state = self.state(draft=False)
        turns = state['turns']
        k = max(0, min(self._announced, len(turns)) - 1)
        self._announced = len(turns)
        state['turns'] = turns[k:]
        state['turnsFrom'] = k
        state['turnsBefore'] = turns[k - 1]['id'] if k else None
        return state

    def state(self, draft: bool = True) -> dict:
        built = self._build()
        sent = self.sent(built)
        running = built['pending']
        if running is None and self._sending:
            running = (self.store.last_message(self.id) or {}).get('text')
        attention = built['attention'] if built['attention'] and built['attention']['seq'] > self._ack_seq else None
        permission = built['permission'] if self.alive else None
        return {
            'id': self.id, 'project': Path(self.cwd).name, 'cwd': self.cwd, 'agent': 'claude', 'args': self.claude_args,
            # 프로젝트의 실행 환경 한 줄. 비어 있으면 서버 환경 그대로 띄운다
            'launch': self.launch.command(),
            'status': self._status(built, running, permission or attention), 'alive': self.alive, 'starting': self.starting,
            'running': running,
            # 모델 교체 단추: 마지막 응답의 모델 ID, 패널에서 이 탭에 고른 모델(없으면 None)
            'model': self._last_model(built),
            'modelPick': self.model,
            'permission': permission, 'attention': attention,
            # 이 프로젝트의 결정 기록과 용어. 대체된 것도 넣는다(카드의 대체 대상 표시)
            'records': self.records.records_in_scope(self.project) if self.records else [],
            'turns': built['turns'], 'session_id': built['session_id'],
            # 지금 세션 번호(/clear 구간). 화면이 앞 세션의 턴을 접는다
            'session': built['session'],
            # 종합 의견 피드백은 `sum-<턴 ID>` 로 저장한다
            'sent': {k: v for k, v in sent.items() if not k.startswith('sum-')},
            'summarySent': {k[4:]: v['note'] for k, v in sent.items() if k.startswith('sum-')},
            'draft': self.store.draft(self.id) if draft else None,
            # 모듈별 책임 변경 이력. 모듈 패널이 상세 창과 사용자 스펙 칩에 쓴다
            'moduleHistory': self.journal.module_history(),
        }

    def _status(self, built: dict, running: str | None, waiting_user: dict | None) -> str:
        if not self.alive:
            return 'exited'
        # 터미널 확인 창이나 권한 결정을 기다리느라 멈춘 상태
        if waiting_user:
            return 'attention'
        if running is not None:
            return 'working'
        return 'waiting' if built['turns'] else 'idle'

import asyncio
import os
import re
import shlex
import time
from pathlib import Path

from loguru import logger

from ...l0.agent_launch import AgentLaunch
from ...l0.capture_log import CaptureLog
from ...l0.hook_dialect import HookDialect
from ...l0.launch_env import LaunchEnv
from ...l0.module_map import ModuleMap
from ...l0.panel_store import PanelStore
from ...l0.project_journal import ProjectJournal
from ...l0.project_key import ProjectKey
from ...l0.record_store import RecordStore
from ...l1.child_env import ChildEnv
from ...l1.item_decisions import ItemDecisions
from ...l1.pty_link import PtyLink, PtyTerminal
from ...l1.turn_builder import TurnBuilder

# 세션에 붙이는 결정 아카이브 조회와 스펙 도구 MCP 서버 이름. 도구는 mcp__overseer__records 처럼 보인다
MCP_NAME = 'overseer'
# 모듈 패널에서 보낸 책임 수정, 새 책임 카드 줄. 책임이 바뀐 모듈을 사용자가 요청한 것인지 가린다
RESP_LINE = re.compile(r'^\[책임 수정\] (\S+): (.*)$', re.M)
CARD_LINE = re.compile(r'^\[새 책임 카드\] (?:([^:\n]+): )?(.*?)(?: → .*)?$', re.M)
# 터미널 창 제목을 바꾸는 제어 글(OSC 0, 2). BEL 이나 ESC \ 로 끝난다
TITLE = re.compile(r'\x1b\][02];([^\x07\x1b]*)(?:\x07|\x1b\\)')
OSC_START = '\x1b]'
OSC_ENDS = ('\x07', '\x1b\\')
# 세션 시작 기록에 에이전트 종류가 적히기 전의 기록은 모두 이 종류의 세션이다
LEGACY_AGENT = 'claude'
# --model 에 넘길 수 있는 값. 별칭(opus)이나 모델 ID(claude-opus-4-8, sonnet[1m], gemini-4-neon-high). 실행 인자로 그대로 넘기므로 다른 글자는 받지 않는다
MODEL_VALUE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._\[\]-]{0,63}$')


# 패널 탭 하나. CLI 프로세스, 훅 기록, 프로젝트 세션 이력을 묶고 화면에 줄 상태를 만든다
# 사안과 결정은 프로젝트 `.overseer/` 의 세션 파일에 쓰고, 보낸 메시지와 초안은 패널 저장소에 둔다
# CLI 를 띄우는 방법은 launch, 훅 기록의 입력 글 관례는 hooks 로 그 탭의 에이전트 종류(agent)를 따른다
class AgentTab:
    # records: 프로젝트 결정 아카이브. 승인된 보존 사안을 옮긴다. 없으면 옮기지 않는다
    # link: 보관 프로세스 연결. CLI 터미널은 그 프로세스에 맡겨 서버를 다시 띄워도 끊기지 않는다. 없으면 띄우지 못한다
    # agent: 에이전트 종류 이름. 화면이 사용량과 모델 목록을 이 이름으로 찾는다
    def __init__(self, tab_id: str, cwd: str, claude_args: str, store: PanelStore, captures_dir: Path,
                 records: RecordStore | None = None, mcp: dict | None = None, link: PtyLink | None = None, *,
                 agent: str, launch: AgentLaunch, hooks: HookDialect):
        self.id = tab_id
        self.link = link
        self.agent = agent
        self.cli = launch
        self.hooks = hooks
        # 떠 있는 세션을 띄운 CLI 의 훅 규칙. 에이전트 종류를 바꿔도 다시 띄우기 전까지는 앞 CLI 가 떠 있다
        self._running_hooks = hooks
        # 결정 아카이브 조회 MCP 서버 실행 명령 {command, args}. 있으면 claude 에 --mcp-config 로 붙인다
        self.mcp = mcp
        self.data_dir = captures_dir.parent
        self.cwd = cwd
        self.claude_args = claude_args
        self.store = store
        self.log = CaptureLog(captures_dir / f'{tab_id}.jsonl')
        self.builder = TurnBuilder(hooks)
        self.pty: PtyTerminal | None = None
        # 터미널 창이 붙어 듣는 출력. 다시 띄워 터미널이 바뀌어도 그대로 이어 붙인다
        # 터미널 창 제목이 알리는 기다림(띠에 쓸 글). 기다림을 훅으로 알리지 않는 CLI(agy)가 쓴다. 읽기 스레드가 바꾼다
        self._title_wait: str | None = None
        # 마지막으로 화면에 알린 창 제목 기다림. poll 이 바뀐 것을 알린다
        self._title_shown: str | None = None
        # 출력 조각 끝에서 아직 끝나지 않은 제어 글. 다음 조각과 이어 읽는다
        self._title_tail = ''
        self.listeners: list = [self._watch_title]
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
        self.records = records
        self.project = ProjectKey.of(cwd)
        self.journal = ProjectJournal(self.project)
        self.decisions = ItemDecisions(tab_id, self.project, self.journal, records)
        self.launch = LaunchEnv(cwd)
        self.log.poll()
        self.write_journal()
        self.decisions.sync_records(self._build())

    # 보관 프로세스에 세션을 띄운다. 띄우지 못하면 RuntimeError
    def start(self, resume: bool = False, rows: int = 40, cols: int = 120) -> None:
        if not self.link:
            raise RuntimeError('보관 프로세스 연결이 없어 띄우지 못한다')
        env = self.launch_env(dict(os.environ))
        self._running_hooks = self.hooks
        self._title_wait, self._title_tail = None, ''
        try:
            self.cli.prepare(Path(self.cwd))
        except OSError as e:
            logger.warning(f"띄우기 전 파일 맞추기 실패: tab={self.id}, {e}")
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
        # 기다리는 중에 서버를 다시 띄웠으면 보관 프로세스가 남긴 최근 출력의 창 제목으로 되찾는다
        self._watch_title(term.history())
        self._start_seq = term.meta.get('start_seq')
        self._applied = term.meta.get('applied')
        # 에이전트 종류를 남기기 전에 띄운 세션은 이 탭의 종류로 떴다
        if self._applied is not None and 'agent' not in self._applied:
            self._applied = {**self._applied, 'agent': self.agent}
        self._ack_seq = term.meta.get('ack_seq', -1)
        self._was_alive = True
        logger.info(f"떠 있던 세션에 다시 붙었다: tab={self.id}")
        return True

    # 보관 프로세스에 세션과 함께 맡기는 상태. 서버 메모리에만 두면 서버를 다시 띄울 때 사라진다
    def _kept(self) -> dict:
        return {'start_seq': self._start_seq, 'applied': self._applied, 'ack_seq': self._ack_seq}

    # 탭을 띄울 명령. 프로젝트에 실행 환경 한 줄이 있으면 그 줄을 먼저 실행하는 배치 파일로 띄운다
    def argv(self, resume: bool = False) -> list[str]:
        command = [self.cli.command(), *shlex.split(self.claude_args), *self._launch_args()]
        # 패널 장치(MCP 도구)는 탭마다 그 CLI 방식대로 붙인다. 사용자가 고른 폴더는 신뢰 확인 없이 연다(그 CLI 가 받으면)
        place = self.data_dir / 'mcp' / self.id
        command += self.cli.attach(self._mcp_servers(), place)
        command += self.cli.workspace_args(Path(self.cwd), place)
        session_id = self._build()['session_id']
        # 다른 CLI 로 바꿨으면 앞 세션은 그 CLI 의 대화라 이어 갈 수 없다. 새 대화로 띄운다
        if resume and session_id and self._session_agent(session_id) == self.agent and self._has_conversation(session_id):
            command += self.cli.resume_args(session_id)
        # 실행 환경 한 줄이 있으면 그 줄을 먼저 실행하고 CLI 를 띄우는 배치 파일로 띄운다. 그 줄이 실패하면 터미널에 알린다
        script = self.launch.write_script(self.data_dir / 'launch' / f'{self.id}.cmd', command)
        return ['cmd.exe', '/c', str(script)] if script else ['cmd.exe', '/c', *command]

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

    # 그 세션을 띄운 에이전트 종류. 시작 기록이 없으면 이 탭의 종류로 본다
    def _session_agent(self, session_id: str) -> str:
        for e in self.log.events:
            if e.get('event') == 'session_start' and e.get('session_id') == session_id:
                return e.get('agent') or LEGACY_AGENT
        return self.agent

    # CLI 에 덧붙일 실행 인자: 띄울 설정의 모델과 에포트. 넘긴 설정과 에이전트 종류를 남겨 바뀌었는지 가린다(stale)
    def _launch_args(self) -> list[str]:
        want = self._want()
        self._applied = {**want, 'agent': self.agent}
        return self.cli.model_args(want['model'], want['effort'])

    # 붙일 MCP 서버 {이름: 설정}. 패널 도구 서버에는 조회할 프로젝트와 기록 폴더를 서버 환경으로 넘긴다
    def _mcp_servers(self) -> dict[str, dict]:
        if not self.mcp:
            return {}
        return {MCP_NAME: {'type': 'stdio', 'command': self.mcp['command'], 'args': list(self.mcp.get('args', [])),
                           'env': {'OVERSEER_DATA': str(self.data_dir), 'OVERSEER_PROJECT': self.cwd}}}

    # 이 탭의 CLI 를 띄울 환경
    def launch_env(self, environ: dict[str, str]) -> dict[str, str]:
        return ChildEnv.build(environ, self.cli, self.id, self.cwd)

    @property
    def alive(self) -> bool:
        return bool(self.pty and self.pty.alive)

    # 띄웠는데 아직 시작 기록이 없다. 시작 훅은 폴더 신뢰 같은 시작 확인 창이 닫혀야 불린다
    # 이때 붙여넣으면 입력이 확인 창으로 간다
    # 시작 훅이 첫 입력 때 불리는 CLI(agy)는 띄운 뒤 알 길이 없어 시작 중으로 보지 않는다. 시작 확인 창은 터미널에서 본다
    # 떠 있는 세션을 띄운 CLI 의 규칙으로 본다
    @property
    def starting(self) -> bool:
        if not self.alive or self._start_seq is None or not self._running_hooks.starts_on_launch():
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
        wait = self._title_wait
        if wait != self._title_shown:
            self._title_shown = wait
            changed = True
        return changed

    # 읽기 스레드가 터미널 출력마다 부른다. 마지막 창 제목을 떠 있는 CLI 의 규칙으로 읽는다
    def _watch_title(self, data: str) -> None:
        text = self._title_tail + data
        titles = TITLE.findall(text)
        if titles:
            self._title_wait = self._running_hooks.terminal_wait(titles[-1])
        start = text.rfind(OSC_START)
        rest = text[start:] if start >= 0 else ''
        self._title_tail = rest if rest and not any(end in rest for end in OSC_ENDS) else ''

    # 창 제목이 알리는 기다림을 확인 알림 모양으로. 훅 기록의 알림과 달리 터미널에서 답해 제목이 바뀌면 내려간다
    def _title_attention(self) -> dict | None:
        if not self.alive or self._title_wait is None:
            return None
        return {'message': self._title_wait, 'kind': 'terminal_title', 'at': None, 'seq': None}

    # comments: {사안 ID: [카드 글의 한 부분에 단 코멘트]}. 결정과 함께 세션 이력에 남긴다
    async def send(self, message: str, decisions: list[tuple[str, str, str]],
                   comments: dict[str, list[dict]] | None = None) -> None:
        if not self.alive:
            raise RuntimeError('세션이 떠 있지 않다')
        if self.starting:
            raise RuntimeError('세션이 시작 중이다. 시작 확인 창은 터미널에서 처리한다')
        message_id = self.store.add_message(self.id, message)
        self.decisions.save(self._build(), decisions, message_id, comments)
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
        holds = self.decisions.save_and_hold_rest(built, decisions, comments)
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

    # 에이전트 종류 교체: 이 탭을 다른 CLI 로 띄운다. 패널을 다시 켜도 그 탭에 남는다
    # 떠 있는 세션은 쉴 때 서버가 다시 띄운다(stale). 다른 CLI 의 대화는 이어 갈 수 없어 새 대화로 뜬다
    def set_agent(self, agent: str, launch: AgentLaunch, hooks: HookDialect) -> None:
        if agent == self.agent:
            return
        self.agent, self.cli, self.hooks = agent, launch, hooks
        self.builder = TurnBuilder(hooks)
        self._built = None
        self.store.set_tab_agent(self.id, agent)
        logger.info(f"에이전트 교체: tab={self.id}, agent={agent}")

    # 띄울 설정 {model, effort}. model 'default' 와 effort '' 는 고르지 않은 것이라 실행 인자로 넘기지 않는다
    def _want(self) -> dict:
        return {'model': self.model or 'default', 'effort': ''}

    # 떠 있는 세션이 지금 띄울 설정이나 에이전트 종류와 다르게 떴거나 다시 띄우라는 요청을 받았고, 쉬고 있어 다시 띄워도 된다
    # 시작 중이거나 작업 중이거나 사용자 확인을 기다리면 False
    def stale(self) -> bool:
        changed = self._relaunch or (self._applied is not None and {**self._want(), 'agent': self.agent} != self._applied)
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
        return built['pending'] is None and not attention and self._title_wait is None

    # 마지막 응답의 모델 ID. 응답이 없으면 None
    @staticmethod
    def _last_model(built: dict) -> str | None:
        for turn in reversed(built['turns']):
            model = (turn.get('usage') or {}).get('model')
            if model:
                return model
        return None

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

    # 보류함에서 닫기: 보류 중인 사안만 패널에서 끝낸다. 닫은 ID 를 돌려준다
    def close_held(self, ids: list[str]) -> list[str]:
        return self.decisions.close_held(self._build(), ids)

    def close(self) -> None:
        if self.pty:
            self.pty.terminate()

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
        sent = self.decisions.sent(built)
        running = built['pending']
        if running is None and self._sending:
            running = (self.store.last_message(self.id) or {}).get('text')
        attention = built['attention'] if built['attention'] and built['attention']['seq'] > self._ack_seq else None
        attention = attention or self._title_attention()
        return {
            'id': self.id, 'project': Path(self.cwd).name, 'cwd': self.cwd, 'agent': self.agent, 'args': self.claude_args,
            # 프로젝트의 실행 환경 한 줄. 비어 있으면 서버 환경 그대로 띄운다
            'launch': self.launch.command(),
            'status': self._status(built, running, attention), 'alive': self.alive, 'starting': self.starting,
            'running': running,
            # 모델 교체 단추: 마지막 응답의 모델 ID, 패널에서 이 탭에 고른 모델(없으면 None)
            'model': self._last_model(built),
            'modelPick': self.model,
            'attention': attention,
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
        # 터미널 확인 창(권한 확인 등)에서 사용자를 기다리느라 멈춘 상태
        if waiting_user:
            return 'attention'
        if running is not None:
            return 'working'
        return 'waiting' if built['turns'] else 'idle'

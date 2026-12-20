import itertools
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

from loguru import logger

from ...l0.pty_wire import PtyWire
from .pty_pipe import PtyPipe
from .pty_terminal import PtyTerminal

# 보관 프로세스를 띄운 뒤 붙을 때까지 기다리는 시간, 요청의 답을 기다리는 시간(초)
LAUNCH_TIMEOUT = 15.0
REPLY_TIMEOUT = 10.0
CONNECT_TIMEOUT = 2.0
# 서버와 무관한 프로세스로 띄운다(WMI). 서버를 끄거나 작업 스케줄러 작업을 멈춰도 같이 꺼지지 않는다
# 명령과 폴더는 환경변수로 넘겨 따옴표가 섞여도 깨지지 않게 한다
WMI_LAUNCH = (
    "$s = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ ShowWindow = [uint16]0 }; "
    "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ "
    "CommandLine = $env:OVERSEER_HOST_CMD; CurrentDirectory = $env:OVERSEER_HOST_DIR; ProcessStartupInformation = $s }; "
    "exit $r.ReturnValue"
)


# 보관 프로세스에 붙은 연결 하나. 서버에 하나 두고 탭들과 헤드리스 세션들이 함께 쓴다. 보관 프로세스가 없으면 띄운다
# 연결을 끊어도(서버가 꺼져도) 보관 프로세스의 세션은 그대로 남는다
class PtyLink:
    # launch: 보관 프로세스를 띄우는 명령. 없으면 띄우지 않고 떠 있는 것에만 붙는다
    def __init__(self, data_dir: str | Path, launch: list[str] | None = None, reply_timeout: float = REPLY_TIMEOUT):
        self.data_dir = Path(data_dir)
        self.launch = launch
        self.reply_timeout = reply_timeout
        # 붙은 보관 프로세스의 프로세스 번호. 붙기 전에는 None
        self.pid: int | None = None
        # 붙은 세션의 손잡이. 터미널(PtyTerminal)과 헤드리스(PtyPipe)를 함께 둔다
        self.terminals: dict[str, PtyTerminal | PtyPipe] = {}
        self._sock: socket.socket | None = None
        self._lock = threading.RLock()
        self._write_lock = threading.Lock()
        self._req = itertools.count(1)
        self._pending: dict[int, dict] = {}

    @property
    def connected(self) -> bool:
        return self._sock is not None

    # 보관 프로세스에 붙는다. 없으면 띄우고 붙을 때까지 기다린다. 붙지 못하면 RuntimeError
    def connect(self) -> None:
        with self._lock:
            if self._sock:
                return
            info = PtyWire.read_info(self.data_dir)
            if info and self._open(info):
                return
            if not self.launch:
                raise RuntimeError(f'보관 프로세스가 없다: {self.data_dir}')
            self._start_host()
            deadline = time.monotonic() + LAUNCH_TIMEOUT
            while time.monotonic() < deadline:
                time.sleep(0.2)
                fresh = PtyWire.read_info(self.data_dir)
                if fresh and fresh != info and self._open(fresh):
                    return
            raise RuntimeError('보관 프로세스를 띄웠지만 붙지 못했다. 로그: logs/pty_host.log')

    # 세션을 띄워 이 연결에 붙인다. listeners 는 처음 출력부터 받는다. 띄우지 못하면 RuntimeError
    def spawn(self, session_id: str, argv: list[str], cwd: str, env: dict[str, str], rows: int = 40, cols: int = 120,
              meta: dict | None = None, listeners: list[Callable[[str], None]] | None = None) -> PtyTerminal:
        self.connect()
        term = PtyTerminal(self, session_id, rows, cols, meta, listeners)
        with self._lock:
            if session_id in self.terminals:
                raise RuntimeError(f'이미 떠 있는 세션이다: {session_id}')
            self.terminals[session_id] = term
        try:
            reply = self.request(PtyWire.SPAWN, id=session_id, argv=argv, cwd=cwd, env=env, rows=rows, cols=cols, meta=term.meta)
        except Exception:
            self._drop(term)
            raise
        term.pid = reply.get('pid')
        return term

    # 헤드리스 세션을 입출력 통로로 띄워 이 연결에 붙인다. 출력은 log 파일, 오류 출력은 err 파일에 남는다. 띄우지 못하면 RuntimeError
    def spawn_pipe(self, session_id: str, argv: list[str], cwd: str, env: dict[str, str], log: str | Path, err: str | Path,
                   meta: dict | None = None) -> PtyPipe:
        self.connect()
        pipe = PtyPipe(self, session_id, meta)
        with self._lock:
            if session_id in self.terminals:
                raise RuntimeError(f'이미 떠 있는 세션이다: {session_id}')
            self.terminals[session_id] = pipe
        try:
            reply = self.request(PtyWire.SPAWN, id=session_id, argv=argv, cwd=cwd, env=env, meta=pipe.meta,
                                 pipe={'log': str(log), 'err': str(err)})
        except Exception:
            self._drop(pipe)
            raise
        pipe.pid = reply.get('pid')
        return pipe

    # 보관 프로세스에 그 ID 로 떠 있는 헤드리스 세션에 다시 붙는다. 없으면 None. 이미 붙어 있으면 그 손잡이
    def attach_pipe(self, session_id: str) -> PtyPipe | None:
        self.connect()
        pipe = PtyPipe(self, session_id)
        with self._lock:
            held = self.terminals.get(session_id)
            if isinstance(held, PtyPipe):
                return held
            self.terminals[session_id] = pipe
        try:
            reply = self.request(PtyWire.ATTACH, id=session_id)
        except RuntimeError as e:
            self._drop(pipe)
            if self.connected:
                logger.info(f"다시 붙을 헤드리스 세션이 없다: id={session_id}, {e}")
                return None
            raise
        pipe.meta = dict(reply.get('meta') or {})
        pipe.pid = reply.get('pid')
        return pipe

    # 보관 프로세스에 그 ID 로 떠 있는 세션에 다시 붙는다. 없으면 None. 이미 붙어 있으면 그 터미널
    def attach(self, session_id: str, listeners: list[Callable[[str], None]] | None = None) -> PtyTerminal | None:
        self.connect()
        term = PtyTerminal(self, session_id, listeners=listeners)
        with self._lock:
            if session_id in self.terminals:
                return self.terminals[session_id]
            self.terminals[session_id] = term

        # 읽기 스레드에서 답을 받자마자 최근 출력을 넣는다. 그 뒤에 오는 출력이 앞에 끼지 않게
        def opened(reply: dict) -> None:
            if reply.get('ok'):
                term.restore(reply.get('history') or '', int(reply.get('rows') or 40), int(reply.get('cols') or 120),
                             reply.get('meta') or {})
                term.pid = reply.get('pid')
        try:
            self.request(PtyWire.ATTACH, on_reply=opened, id=session_id)
        except RuntimeError as e:
            self._drop(term)
            if self.connected:
                logger.info(f"다시 붙을 세션이 없다: id={session_id}, {e}")
                return None
            raise
        return term

    # 답을 기다리는 요청. 실패하거나 답이 없으면 RuntimeError
    # on_reply: 읽기 스레드에서 답을 받자마자 부른다. 뒤따르는 출력보다 먼저 처리해야 하는 일
    def request(self, op: str, on_reply: Callable[[dict], None] | None = None, **fields) -> dict:
        req = next(self._req)
        slot = {'event': threading.Event(), 'reply': None, 'on_reply': on_reply}
        self._pending[req] = slot
        try:
            self._write({'op': op, 'req': req, **fields})
            if not slot['event'].wait(self.reply_timeout):
                raise RuntimeError(f'보관 프로세스가 답하지 않는다: {op}')
        finally:
            self._pending.pop(req, None)
        reply = slot['reply'] or {}
        if not reply.get('ok'):
            raise RuntimeError(reply.get('error') or f'보관 프로세스와 연결이 끊겼다: {op}')
        return reply

    # 답을 기다리지 않는 알림. 붙어 있지 않으면 RuntimeError
    def send(self, op: str, **fields) -> None:
        self._write({'op': op, **fields})

    # 연결만 끊는다. 보관 프로세스의 세션은 그대로 남는다
    def close(self) -> None:
        with self._lock:
            sock, self._sock = self._sock, None
        if sock:
            logger.info("보관 프로세스 연결을 끊는다. 세션은 남는다")
            self._shut(sock)
            self._lost()

    def _write(self, message: dict) -> None:
        data = PtyWire.encode(message)
        with self._write_lock:
            sock = self._sock
            if not sock:
                raise RuntimeError('보관 프로세스에 붙어 있지 않다')
            try:
                sock.sendall(data)
            except OSError as e:
                raise RuntimeError(f'보관 프로세스에 보내지 못했다: {e}') from e

    # 연결 정보의 포트로 붙어 인사를 나눈다. 받아 주는 곳이 없으면 False, 규약 판이 다르면 RuntimeError
    def _open(self, info: dict) -> bool:
        try:
            sock = socket.create_connection(('127.0.0.1', info['port']), timeout=CONNECT_TIMEOUT)
        except OSError:
            return False
        try:
            sock.settimeout(CONNECT_TIMEOUT)
            stream = sock.makefile('rb')
            sock.sendall(PtyWire.encode({'op': PtyWire.HELLO, 'req': 0, 'token': info['token'], 'version': PtyWire.VERSION}))
            line = stream.readline(PtyWire.LINE_LIMIT)
            reply = PtyWire.decode(line) if line else {}
        except (OSError, ValueError):
            self._shut(sock)
            return False
        if reply.get('op') != PtyWire.REPLY:
            self._shut(sock)
            return False
        if not reply.get('ok'):
            self._shut(sock)
            raise RuntimeError(f"{reply.get('error')}. 보관 프로세스까지 다시 띄운다(restart_server.ps1 -Full)")
        sock.settimeout(None)
        self._sock = sock
        self.pid = reply.get('pid')
        logger.info(f"보관 프로세스에 붙었다: pid={self.pid}, 떠 있는 세션 {len(reply.get('sessions') or [])}개")
        threading.Thread(target=self._read_loop, args=(sock, stream), daemon=True).start()
        return True

    def _read_loop(self, sock: socket.socket, stream) -> None:
        while True:
            try:
                line = stream.readline(PtyWire.LINE_LIMIT)
            except (OSError, ValueError):
                break
            if not line:
                break
            try:
                message = PtyWire.decode(line)
            except ValueError:
                logger.warning("보관 프로세스의 메시지를 읽지 못해 버린다")
                continue
            try:
                self._dispatch(message)
            except Exception:
                logger.exception("보관 프로세스 메시지 처리 실패")
        with self._lock:
            mine = self._sock is sock
            if mine:
                self._sock = None
        if mine:
            logger.warning("보관 프로세스와 연결이 끊겼다. 세션을 꺼진 것으로 본다")
            self._shut(sock)
            self._lost()

    def _dispatch(self, message: dict) -> None:
        op = message.get('op')
        if op == PtyWire.REPLY:
            slot = self._pending.get(message.get('req'))
            if slot:
                if slot['on_reply']:
                    slot['on_reply'](message)
                slot['reply'] = message
                slot['event'].set()
            return
        term = self.terminals.get(str(message.get('id')))
        if op == PtyWire.OUTPUT and term:
            term.receive(str(message.get('data') or ''))
        elif op == PtyWire.EXIT and term:
            self._drop(term)
            term.ended()

    # 연결이 끊겼다: 붙어 있던 세션을 모두 꺼진 것으로 보고, 답을 기다리던 요청을 풀어 준다
    def _lost(self) -> None:
        with self._lock:
            terms = list(self.terminals.values())
            self.terminals.clear()
        for term in terms:
            term.ended()
        for slot in list(self._pending.values()):
            slot['event'].set()

    def _drop(self, term: PtyTerminal | PtyPipe) -> None:
        with self._lock:
            if self.terminals.get(term.id) is term:
                del self.terminals[term.id]

    @staticmethod
    def _shut(sock: socket.socket) -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        sock.close()

    # 보관 프로세스를 서버와 무관한 프로세스로 띄운다. WMI 가 안 되면 따로 떼어 띄운다
    def _start_host(self) -> None:
        command = subprocess.list2cmdline(self.launch)
        logger.info(f"보관 프로세스를 띄운다: {command}")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if os.name == 'nt':
            env = {**os.environ, 'OVERSEER_HOST_CMD': command, 'OVERSEER_HOST_DIR': str(self.data_dir)}
            try:
                result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', WMI_LAUNCH],
                                        env=env, capture_output=True, timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
                if result.returncode == 0:
                    return
                logger.warning(f"WMI 로 띄우지 못했다(종료코드 {result.returncode}): {result.stderr.decode(errors='replace')[:300]}")
            except (OSError, subprocess.SubprocessError) as e:
                logger.warning(f"WMI 로 띄우지 못했다: {e!r}")
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
            try:
                subprocess.Popen(self.launch, cwd=self.data_dir, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                # 작업 개체가 떼어 내기를 막으면 떼지 않고 띄운다. 그때는 작업을 멈추면 함께 꺼질 수 있다
                subprocess.Popen(self.launch, cwd=self.data_dir, creationflags=flags,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        subprocess.Popen(self.launch, cwd=self.data_dir, start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 이 파이썬으로 보관 프로세스를 띄우는 명령. Windows 에서는 창이 뜨지 않게 pythonw 를 쓴다
    @staticmethod
    def host_command(script: str | Path, data_dir: str | Path) -> list[str]:
        python = Path(sys.executable)
        windowless = python.with_name('pythonw.exe')
        if os.name == 'nt' and windowless.is_file():
            python = windowless
        return [str(python), str(script), '--data', str(Path(data_dir).resolve())]

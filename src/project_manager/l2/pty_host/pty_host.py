import argparse
import asyncio
import os
import socket
from pathlib import Path

from loguru import logger

from ...l0.pipe_process import PipeProcess
from ...l0.pty_wire import PtyWire
from ...l1.pty_session import PtySession
from ._hosted_session import HostedSession

# 붙여넣은 뒤 Enter 까지 기다리는 시간. 바로 치면 붙여넣기 처리 전에 제출될 수 있다
SUBMIT_DELAY = 0.3
# 서버가 출력을 받아 가지 않아 쌓인 양이 이만큼 넘으면 그 연결을 끊는다. 세션은 그대로 둔다
WRITE_BUFFER_LIMIT = 32 * 1024 * 1024
# 띄울 때 이미 떠 있는 보관 프로세스를 찾는 시간(초)
PROBE_TIMEOUT = 2.0


# 보관 프로세스. 패널 서버와 따로 떠서 탭들의 CLI 터미널과 치프·태스크의 헤드리스 CLI 를 열어 둔다
# 서버를 다시 띄워도 세션은 끊기지 않고 새 서버가 다시 붙는다
# 서버가 붙어 있지 않아도 터미널 출력을 계속 읽는다. 읽지 않으면 출력 통로가 차서 CLI 가 멈춘다. 헤드리스 CLI 의 출력은 파일로 바로 간다
# 훅 기록, DB, 프로젝트 기록은 읽지도 쓰지도 않는다. 서버 쪽 라이브러리를 불러오지 않아야 서버 라이브러리를 올릴 때 파일이 잠기지 않는다
class PtyHost:
    # port: 0 이면 빈 포트를 고른다. 고른 포트와 토큰은 기록 폴더의 연결 정보 파일에 적는다
    def __init__(self, data_dir: str | Path, port: int = 0):
        self.data_dir = Path(data_dir)
        self.port = port
        self.token = PtyWire.new_token()
        self.sessions: dict[str, HostedSession] = {}
        self.info: dict | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: asyncio.Server | None = None

    # 연결을 받기 시작하고 연결 정보를 적는다. 같은 기록 폴더에 이미 떠 있는 보관 프로세스가 있으면 False
    async def start(self) -> bool:
        if await asyncio.to_thread(self.running_elsewhere, self.data_dir):
            logger.info(f"보관 프로세스가 이미 떠 있어 끝낸다: data={self.data_dir}")
            return False
        self._loop = asyncio.get_running_loop()
        self._server = await asyncio.start_server(self._client, '127.0.0.1', self.port, limit=PtyWire.LINE_LIMIT)
        port = self._server.sockets[0].getsockname()[1]
        self.info = PtyWire.write_info(self.data_dir, port, self.token)
        logger.info(f"보관 프로세스 시작: port={port}, pid={os.getpid()}, data={self.data_dir}")
        return True

    async def serve(self) -> None:
        if not await self.start():
            return
        try:
            async with self._server:
                await self._server.serve_forever()
        finally:
            self.stop()

    # 연결을 그만 받고 세션을 모두 끝낸다. 연결 정보 파일이 이 프로세스의 것이면 지운다
    def stop(self) -> None:
        if self._server:
            self._server.close()
        for session in list(self.sessions.values()):
            # 헤드리스는 입력을 닫고 기다리지 않는다. 이 프로세스가 곧 끝나 기다려 줄 스레드가 없다
            session.pty.kill() if session.pipe else session.pty.terminate()
        info = PtyWire.read_info(self.data_dir)
        if self.info and info and info.get('token') == self.token:
            PtyWire.info_path(self.data_dir).unlink(missing_ok=True)

    # 그 기록 폴더의 연결 정보가 가리키는 보관 프로세스가 살아서 토큰을 받아 주면 True
    @staticmethod
    def running_elsewhere(data_dir: str | Path) -> bool:
        info = PtyWire.read_info(data_dir)
        if not info or info.get('pid') == os.getpid():
            return False
        try:
            with socket.create_connection(('127.0.0.1', info['port']), timeout=PROBE_TIMEOUT) as sock:
                sock.settimeout(PROBE_TIMEOUT)
                sock.sendall(PtyWire.encode({'op': PtyWire.HELLO, 'req': 0, 'token': info['token'], 'version': info.get('version')}))
                line = sock.makefile('rb').readline()
            return bool(line) and PtyWire.decode(line).get('op') == PtyWire.REPLY
        except (OSError, ValueError):
            return False

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            hello = PtyWire.decode(await reader.readline())
            if hello.get('op') != PtyWire.HELLO or hello.get('token') != self.token:
                logger.warning("토큰이 맞지 않는 연결을 끊는다")
                return
            if hello.get('version') != PtyWire.VERSION:
                self._reply(writer, hello, error=f'규약 판이 다르다: 보관 프로세스 {PtyWire.VERSION}, 서버 {hello.get("version")}')
                return
            self._reply(writer, hello, pid=os.getpid(), version=PtyWire.VERSION,
                        sessions=[s.info() for s in self.sessions.values()])
            logger.info(f"서버가 붙었다: 세션 {len(self.sessions)}개")
            while line := await reader.readline():
                try:
                    message = PtyWire.decode(line)
                except ValueError:
                    logger.warning("읽지 못한 메시지를 버린다")
                    continue
                await self._handle(writer, message)
        except (ConnectionError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as e:
            logger.info(f"연결이 끊겼다: {e!r}")
        finally:
            for session in self.sessions.values():
                session.writers.discard(writer)
            writer.close()
            logger.info("서버 연결을 정리했다")

    async def _handle(self, writer: asyncio.StreamWriter, message: dict) -> None:
        op = message.get('op')
        session = self.sessions.get(str(message.get('id')))
        try:
            if op == PtyWire.SPAWN:
                started = await self._spawn(writer, message)
                self._reply(writer, message, pid=started.pid)
            elif op == PtyWire.ATTACH:
                if not session or not session.pty.alive:
                    raise LookupError(f'떠 있는 세션이 없다: {message.get("id")}')
                # 최근 출력을 돌려주는 답과 이 연결을 붙이는 것 사이에 다른 일이 끼지 않는다. 출력이 빠지거나 겹치지 않게
                info = session.info()
                self._reply(writer, message, history=session.history(), rows=info['rows'], cols=info['cols'],
                            meta=session.meta, pid=info['pid'], pipe=info['pipe'])
                session.writers.add(writer)
            elif session is None:
                raise LookupError(f'없는 세션이다: {message.get("id")}')
            elif op == PtyWire.INPUT:
                session.pty.write(str(message.get('data') or ''))
                self._reply(writer, message)
            elif session.pipe and op in (PtyWire.SUBMIT, PtyWire.RESIZE):
                raise ValueError(f'헤드리스 세션은 받지 않는 요청이다: {op}')
            elif op == PtyWire.SUBMIT:
                text = str(message.get('text') or '')
                if message.get('paste'):
                    session.pty.paste(text)
                else:
                    session.pty.write(text)
                await asyncio.sleep(SUBMIT_DELAY)
                session.pty.write('\r')
                self._reply(writer, message)
            elif op == PtyWire.RESIZE:
                session.pty.resize(int(message['rows']), int(message['cols']))
            elif op == PtyWire.TERMINATE:
                logger.info(f"세션 끝내기: id={session.id}")
                session.pty.terminate()
            elif op == PtyWire.META:
                session.meta.update(message.get('meta') or {})
            else:
                raise ValueError(f'모르는 요청이다: {op}')
        except Exception as e:
            if op != PtyWire.ATTACH:
                logger.warning(f"요청 실패: op={op}, id={message.get('id')}, {e!r}")
            self._reply(writer, message, error=str(e) or repr(e))

    # 세션을 띄우고 이 연결에 붙인다. 같은 ID 의 세션이 떠 있으면 거절한다. pipe 가 있으면 터미널 대신 입출력 통로로 띄운다
    async def _spawn(self, writer: asyncio.StreamWriter, message: dict) -> HostedSession:
        session_id = str(message['id'])
        old = self.sessions.get(session_id)
        if old and old.pty.alive:
            raise RuntimeError(f'이미 떠 있는 세션이다: {session_id}')
        pipe = message.get('pipe')
        if pipe:
            pty = PipeProcess(list(message['argv']), str(message['cwd']), dict(message['env']), pipe['log'], pipe['err'])
        else:
            pty = PtySession(list(message['argv']), str(message['cwd']), dict(message['env']),
                             int(message.get('rows') or 40), int(message.get('cols') or 120))
        session = HostedSession(session_id, pty, message.get('meta'))
        session.writers.add(writer)
        loop = self._loop
        if not pipe:
            pty.listeners = [lambda data: loop.call_soon_threadsafe(self._output, session, data)]
        pty.on_exit = lambda: loop.call_soon_threadsafe(self._exited, session)
        self.sessions[session_id] = session
        try:
            await asyncio.to_thread(pty.start)
        except Exception:
            if self.sessions.get(session_id) is session:
                del self.sessions[session_id]
            raise
        logger.info(f"세션 띄움: id={session_id}, cwd={pty.cwd}{', 헤드리스' if pipe else ''}")
        return session

    def _output(self, session: HostedSession, data: str) -> None:
        session.add_output(data)
        for writer in list(session.writers):
            self._send(writer, {'op': PtyWire.OUTPUT, 'id': session.id, 'data': data})

    # 세션이 끝났다. 같은 ID 로 새로 띄운 세션이 있으면 그 세션은 그대로 둔다
    def _exited(self, session: HostedSession) -> None:
        logger.info(f"세션 끝남: id={session.id}")
        for writer in list(session.writers):
            self._send(writer, {'op': PtyWire.EXIT, 'id': session.id})
        if self.sessions.get(session.id) is session:
            del self.sessions[session.id]

    def _reply(self, writer: asyncio.StreamWriter, request: dict, error: str | None = None, **fields) -> None:
        if 'req' not in request:
            return
        reply = {'op': PtyWire.REPLY, 'req': request['req'], 'ok': error is None, **fields}
        if error is not None:
            reply['error'] = error
        self._send(writer, reply)

    def _send(self, writer: asyncio.StreamWriter, message: dict) -> None:
        if writer.is_closing():
            return
        if writer.transport.get_write_buffer_size() > WRITE_BUFFER_LIMIT:
            logger.warning("서버가 출력을 받아 가지 않아 연결을 끊는다")
            writer.close()
            return
        writer.write(PtyWire.encode(message))

    @staticmethod
    def main() -> None:
        parser = argparse.ArgumentParser(prog='overseer-pty-host', description='Overseer 보관 프로세스: 탭들의 CLI 터미널을 서버와 따로 열어 둔다')
        parser.add_argument('--data', type=Path, required=True, help='패널 기록 폴더. 연결 정보와 로그를 둔다')
        args = parser.parse_args()
        logger.add(args.data / 'logs' / 'pty_host.log', rotation='1 MB', encoding='utf-8')
        try:
            asyncio.run(PtyHost(args.data).serve())
        except Exception:
            logger.exception("보관 프로세스가 멈췄다")
            raise

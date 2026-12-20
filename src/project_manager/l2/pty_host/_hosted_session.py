import asyncio

from ...l0.pipe_process import PipeProcess
from ...l0.pty_wire import PtyWire
from ...l1.pty_session import PtySession


# 보관 프로세스가 열어 둔 세션 하나. 터미널(PtySession)이나 입출력 통로(PipeProcess, 헤드리스 claude -p) 가운데 하나를 쥔다
# 최근 출력과 서버가 맡긴 상태를 들고, 붙은 서버 연결들에 출력과 끝남을 흘린다. 통로의 출력은 파일에 남아 연결로는 흐르지 않는다
# 이벤트 루프 스레드에서만 고친다. 터미널 읽기 스레드는 call_soon_threadsafe 로 넘긴다
class HostedSession:
    def __init__(self, session_id: str, pty: PtySession | PipeProcess, meta: dict | None = None):
        self.id = session_id
        self.pty = pty
        self.pipe = isinstance(pty, PipeProcess)
        self.meta = dict(meta or {})
        self.writers: set[asyncio.StreamWriter] = set()
        self._chunks: list[str] = []
        self._size = 0

    @property
    def pid(self) -> int | None:
        if self.pipe:
            return self.pty.pid
        proc = getattr(self.pty, '_proc', None)
        return getattr(proc, 'pid', None)

    def add_output(self, data: str) -> None:
        self._chunks.append(data)
        self._size += len(data)
        while self._size > PtyWire.HISTORY_LIMIT and len(self._chunks) > 1:
            self._size -= len(self._chunks.pop(0))

    def history(self) -> str:
        return ''.join(self._chunks)

    def info(self) -> dict:
        return {'id': self.id, 'alive': self.pty.alive, 'rows': getattr(self.pty, 'rows', 0), 'cols': getattr(self.pty, 'cols', 0),
                'meta': self.meta, 'pid': self.pid, 'pipe': self.pipe}

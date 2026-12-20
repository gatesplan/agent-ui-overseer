import asyncio

from ...l0.pty_wire import PtyWire
from ...l1.pty_session import PtySession


# 보관 프로세스가 열어 둔 세션 하나. 최근 출력과 서버가 맡긴 상태를 들고, 붙은 서버 연결들에 출력을 흘린다
# 이벤트 루프 스레드에서만 고친다. 터미널 읽기 스레드는 call_soon_threadsafe 로 넘긴다
class HostedSession:
    def __init__(self, session_id: str, pty: PtySession, meta: dict | None = None):
        self.id = session_id
        self.pty = pty
        self.meta = dict(meta or {})
        self.writers: set[asyncio.StreamWriter] = set()
        self._chunks: list[str] = []
        self._size = 0

    def add_output(self, data: str) -> None:
        self._chunks.append(data)
        self._size += len(data)
        while self._size > PtyWire.HISTORY_LIMIT and len(self._chunks) > 1:
            self._size -= len(self._chunks.pop(0))

    def history(self) -> str:
        return ''.join(self._chunks)

    def info(self) -> dict:
        return {'id': self.id, 'alive': self.pty.alive, 'rows': self.pty.rows, 'cols': self.pty.cols, 'meta': self.meta}

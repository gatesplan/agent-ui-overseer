import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from loguru import logger

from ...l0.pty_wire import PtyWire

if TYPE_CHECKING:
    from .pty_link import PtyLink


# 보관 프로세스에 맡긴 터미널 하나를 서버에서 쓰는 손잡이. 출력은 연결의 읽기 스레드가 넘겨주고, 최근 출력을 남겨 둔다
# 연결이 끊기거나 세션이 끝나면 꺼진 것으로 본다
class PtyTerminal:
    def __init__(self, link: 'PtyLink', session_id: str, rows: int = 40, cols: int = 120, meta: dict | None = None,
                 listeners: list[Callable[[str], None]] | None = None):
        self.link = link
        self.id = session_id
        self.rows, self.cols = rows, cols
        # 서버가 보관 프로세스에 맡긴 상태. 다시 붙을 때 돌려받는다
        self.meta = dict(meta or {})
        # 출력을 받는 쪽. 연결의 읽기 스레드에서 불린다. asyncio 쪽은 call_soon_threadsafe 로 넘겨 받는다
        self.listeners: list[Callable[[str], None]] = listeners if listeners is not None else []
        self.on_exit: Callable[[], None] | None = None
        # 보관 프로세스가 띄운 터미널 프로세스 번호. 탭이 일하는 중인지(돌고 있는 셸 명령) 볼 때 쓴다
        self.pid: int | None = None
        self._history: list[str] = []
        self._size = 0
        self._lock = threading.Lock()
        self._ended = False

    @property
    def alive(self) -> bool:
        return not self._ended and self.link.connected

    def history(self) -> str:
        with self._lock:
            return ''.join(self._history)

    # 키 입력 그대로. 꺼졌거나 보내지 못하면 버린다
    def write(self, data: str) -> None:
        self._notify(PtyWire.INPUT, data=data)

    # 글을 넣고 잠시 뒤 Enter 를 친다. 보관 프로세스가 한 번에 하므로 그 사이에 서버가 꺼져도 글이 입력칸에 남지 않는다
    # paste: 여러 줄을 한 입력으로 넣는다(bracketed paste). 줄바꿈이 제출로 읽히지 않는다. 넣지 못하면 RuntimeError
    def submit(self, text: str, paste: bool = True) -> None:
        if not self.alive:
            raise RuntimeError('세션이 떠 있지 않다')
        self.link.request(PtyWire.SUBMIT, id=self.id, text=text, paste=paste)

    def resize(self, rows: int, cols: int) -> None:
        self.rows, self.cols = rows, cols
        self._notify(PtyWire.RESIZE, rows=rows, cols=cols)

    def terminate(self) -> None:
        if self.alive:
            logger.info(f"세션 끝내기 요청: id={self.id}")
        self._notify(PtyWire.TERMINATE)

    # 맡긴 상태를 고친다. 준 칸만 바뀐다
    def set_meta(self, **values) -> None:
        self.meta.update(values)
        self._notify(PtyWire.META, meta=values)

    def _notify(self, op: str, **fields) -> None:
        if not self.alive:
            return
        try:
            self.link.send(op, id=self.id, **fields)
        except RuntimeError as e:
            logger.warning(f"보관 프로세스에 보내지 못했다: op={op}, id={self.id}, {e}")

    # 아래는 연결(PtyLink)의 읽기 스레드가 부른다
    def receive(self, data: str) -> None:
        with self._lock:
            self._history.append(data)
            self._size += len(data)
            while self._size > PtyWire.HISTORY_LIMIT and len(self._history) > 1:
                self._size -= len(self._history.pop(0))
        for listener in list(self.listeners):
            listener(data)

    # 다시 붙었다: 보관 프로세스가 남겨 둔 최근 출력과 상태로 바꾼다
    def restore(self, history: str, rows: int, cols: int, meta: dict) -> None:
        with self._lock:
            self._history = [history] if history else []
            self._size = len(history)
        self.rows, self.cols = rows, cols
        self.meta = dict(meta or {})

    def ended(self) -> None:
        if self._ended:
            return
        self._ended = True
        if self.on_exit:
            self.on_exit()

from collections.abc import Callable
from typing import TYPE_CHECKING

from loguru import logger

from ...l0.pty_wire import PtyWire

if TYPE_CHECKING:
    from .pty_link import PtyLink


# 보관 프로세스에 맡긴 헤드리스 CLI 하나(입출력 통로로 띄운 claude -p)를 서버에서 쓰는 손잡이
# 출력은 보관 프로세스가 파일에 바로 남기므로 이 손잡이로는 흐르지 않는다. 입력과 끝내기, 끝남 알림만 오간다
# 연결이 끊기거나 세션이 끝나면 꺼진 것으로 본다
class PtyPipe:
    def __init__(self, link: 'PtyLink', session_id: str, meta: dict | None = None):
        self.link = link
        self.id = session_id
        # 서버가 보관 프로세스에 맡긴 상태. 다시 붙을 때 돌려받는다
        self.meta = dict(meta or {})
        self.pid: int | None = None
        self.on_exit: Callable[[], None] | None = None
        self._ended = False

    @property
    def alive(self) -> bool:
        return not self._ended and self.link.connected

    # 한 줄을 입력 통로에 넣는다. 넣지 못하면 RuntimeError
    def write(self, line: str) -> None:
        if not self.alive:
            raise RuntimeError('세션이 떠 있지 않다')
        self.link.request(PtyWire.INPUT, id=self.id, data=line)

    # 입력을 닫아 하던 일을 마치고 끝나게 한다. 보관 프로세스가 잠시 기다린 뒤 트리째 끝낸다
    def terminate(self) -> None:
        if not self.alive:
            return
        logger.info(f"헤드리스 세션 끝내기 요청: id={self.id}")
        try:
            self.link.send(PtyWire.TERMINATE, id=self.id)
        except RuntimeError as e:
            logger.warning(f"보관 프로세스에 보내지 못했다: id={self.id}, {e}")

    # 맡긴 상태를 고친다. 준 칸만 바뀐다
    def set_meta(self, **values) -> None:
        self.meta.update(values)
        if not self.alive:
            return
        try:
            self.link.send(PtyWire.META, id=self.id, meta=values)
        except RuntimeError as e:
            logger.warning(f"보관 프로세스에 보내지 못했다: op=meta, id={self.id}, {e}")

    # 아래는 연결(PtyLink)의 읽기 스레드가 부른다
    def receive(self, data: str) -> None:
        pass

    def ended(self) -> None:
        if self._ended:
            return
        self._ended = True
        if self.on_exit:
            self.on_exit()

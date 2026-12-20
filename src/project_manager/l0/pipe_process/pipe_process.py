import os
import queue
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

# 입력을 닫은 뒤 스스로 끝나기를 기다리는 시간(초). 넘으면 프로세스 트리째 끝낸다
CLOSE_GRACE = 5.0


# 입출력 통로로 붙잡은 CLI 프로세스 하나(헤드리스 claude -p). 입력은 통로로 넣고, 출력은 파일에 그대로 남긴다
# 출력을 파일에 두므로 붙잡은 쪽이 출력을 읽지 않아도 통로가 차지 않고, 패널 서버가 꺼진 동안의 출력도 남는다
# 입력은 쓰기 스레드가 넣는다. 받는 쪽이 바빠 통로가 차도 부른 쪽이 멈추지 않는다
class PipeProcess:
    # log: 표준 출력을 덧붙일 파일. err: 표준 오류를 덧붙일 파일
    def __init__(self, argv: list[str], cwd: str, env: dict[str, str], log: str | Path, err: str | Path):
        self.argv = argv
        self.cwd = cwd
        self.env = env
        self.log = Path(log)
        self.err = Path(err)
        self.on_exit: Callable[[], None] | None = None
        self._proc: subprocess.Popen | None = None
        self._inbox: queue.Queue[str | None] = queue.Queue()
        self._closing = False

    @property
    def pid(self) -> int | None:
        return self._proc.pid if self._proc else None

    @property
    def alive(self) -> bool:
        return bool(self._proc and self._proc.poll() is None)

    def start(self) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        with self.log.open('ab') as out, self.err.open('ab') as err:
            self._proc = subprocess.Popen(self.argv, cwd=self.cwd, env=self.env, stdin=subprocess.PIPE, stdout=out,
                                          stderr=err, creationflags=flags, start_new_session=os.name != 'nt')
        threading.Thread(target=self._write_loop, daemon=True).start()
        threading.Thread(target=self._wait, daemon=True).start()

    # 글 하나를 입력 통로에 넣는다. 줄바꿈으로 끝나지 않으면 붙인다. 끝났거나 닫는 중이면 RuntimeError
    def write(self, text: str) -> None:
        if not self.alive or self._closing:
            raise RuntimeError('프로세스가 떠 있지 않다')
        self._inbox.put(text if text.endswith('\n') else text + '\n')

    # 입력을 닫아 하던 일을 마치고 끝나게 한다. CLOSE_GRACE 안에 끝나지 않으면 트리째 끝낸다. 기다리지 않는다
    def terminate(self) -> None:
        if not self.alive or self._closing:
            return
        self._closing = True
        self._inbox.put(None)
        threading.Thread(target=self._reap, daemon=True).start()

    def _reap(self) -> None:
        deadline = time.monotonic() + CLOSE_GRACE
        while self.alive and time.monotonic() < deadline:
            time.sleep(0.1)
        if self.alive:
            self.kill()

    # 프로세스 트리째 바로 끝낸다. claude 가 띄운 MCP 서버와 셸 명령도 함께 끝난다
    def kill(self) -> None:
        if not self.alive:
            return
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(self._proc.pid)], capture_output=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        else:
            try:
                os.killpg(self._proc.pid, 9)
            except OSError:
                self._proc.kill()

    def _write_loop(self) -> None:
        stdin = self._proc.stdin
        while True:
            text = self._inbox.get()
            try:
                if text is None:
                    stdin.close()
                    return
                stdin.write(text.encode('utf-8'))
                stdin.flush()
            except (OSError, ValueError):
                return

    def _wait(self) -> None:
        self._proc.wait()
        self._inbox.put(None)
        if self.on_exit:
            self.on_exit()

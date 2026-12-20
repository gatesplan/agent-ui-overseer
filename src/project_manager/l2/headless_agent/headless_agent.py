import json
import re
import shutil
from pathlib import Path

from loguru import logger

from ...l0.headless_log import HeadlessLog
from ...l0.launch_env import LaunchEnv
from ...l1.pty_link import PtyLink, PtyPipe

# 헤드리스로 띄우는 공통 인자. 입력과 출력을 줄마다 JSON 으로 주고받고, 넣은 입력을 출력에 되돌려 받아 턴이 시작된 것을 안다
HEADLESS = ['-p', '--input-format', 'stream-json', '--output-format', 'stream-json', '--verbose', '--replay-user-messages']


# 보관 프로세스에 띄운 헤드리스 CLI 세션 하나(claude -p). 치프와 태스크가 이것으로 돈다
# 사람이 치는 터미널이 없다. 서버가 글을 데이터로 넣고, 출력 파일을 읽어 턴이 도는 중인지와 턴의 결과를 안다
# 세션은 보관 프로세스가 쥐므로 서버를 다시 띄워도 끊기지 않는다. 다시 띄운 서버는 attach 로 다시 붙는다
class HeadlessAgent:
    # key: 세션 이름표('chief:이름', 'task:T-3'). logs_dir: 출력 파일을 둘 폴더. claude: claude 실행 명령
    def __init__(self, key: str, cwd: str, link: PtyLink, logs_dir: str | Path, claude: str = 'claude'):
        self.key = key
        self.cwd = cwd
        self.link = link
        self.logs_dir = Path(logs_dir)
        self.claude = claude
        self.pipe: PtyPipe | None = None
        self.log: HeadlessLog | None = None
        self.session_id: str | None = None
        # 넣었지만 아직 출력에 되돌아오지 않은 입력 수. 그동안에도 턴은 도는 중이다
        self._awaiting = 0
        # 끝내라고 한 뒤 아직 끝나지 않았다. 이때 넣은 글은 닫히는 입력 통로로 가서 사라진다
        self.stopping = False

    # 보관 프로세스 세션 ID. 탭 ID 와 겹치지 않게 접두어를 붙이고 파일 이름에 못 쓰는 글자는 바꾼다
    @property
    def host_id(self) -> str:
        return 'hl-' + self.safe(self.key)

    @staticmethod
    def safe(key: str) -> str:
        return re.sub(r'[^0-9A-Za-z가-힣._-]', '_', key)

    @property
    def alive(self) -> bool:
        return bool(self.pipe and self.pipe.alive)

    # 턴이 도는 중: 넣은 입력보다 끝난 턴이 적다
    @property
    def busy(self) -> bool:
        if not self.log:
            return False
        return self.log.inputs + self._awaiting > self.log.results

    # 띄운다. resume 이면 그 대화를 이어서, 아니면 그 ID 로 새 대화를 연다. 띄우지 못하면 RuntimeError
    # args: 모델, 에포트, 권한, 시스템 글, MCP 설정 같은 덧붙일 인자. launch: 프로젝트 실행 환경. 한 줄이 있으면 먼저 실행한다
    def start(self, session_id: str, resume: bool, args: list[str], env: dict[str, str], launch: LaunchEnv | None = None) -> None:
        exe = shutil.which(self.claude, path=env.get('PATH') or env.get('Path'))
        if not exe:
            raise RuntimeError(f'{self.claude} 명령을 찾지 못했다')
        log = self.logs_dir / f'{self.safe(self.key)}-{session_id}.jsonl'
        err = log.with_suffix('.err')
        log.parent.mkdir(parents=True, exist_ok=True)
        offset = log.stat().st_size if log.exists() else 0
        argv = [exe, *HEADLESS, '--resume' if resume else '--session-id', session_id, *args]
        script = launch.write_script(self.logs_dir.parent / 'launch' / f'{self.host_id}.cmd', argv) if launch else None
        if script:
            argv = ['cmd.exe', '/c', str(script)]
        meta = {'key': self.key, 'session_id': session_id, 'log': str(log), 'offset': offset}
        self.pipe = self.link.spawn_pipe(self.host_id, argv, self.cwd, env, log, err, meta)
        self.log = HeadlessLog(log, offset)
        self.session_id = session_id
        self._awaiting = 0
        self.stopping = False
        logger.info(f"헤드리스 세션 띄움: key={self.key}, session={session_id}, resume={resume}, cwd={self.cwd}")

    # 서버를 다시 띄운 뒤: 보관 프로세스에 떠 있으면 다시 붙고 이번 실행의 출력을 처음부터 다시 읽는다. 붙었으면 True
    def attach(self) -> bool:
        pipe = self.link.attach_pipe(self.host_id)
        if not pipe or not pipe.meta.get('log'):
            return False
        self.pipe = pipe
        self.session_id = pipe.meta.get('session_id')
        self.log = HeadlessLog(pipe.meta['log'], int(pipe.meta.get('offset') or 0))
        self.log.poll()
        self._awaiting = 0
        self.stopping = False
        return True

    # 프로세스 없이 지난 실행의 출력만 다시 읽는다. 서버가 꺼진 동안 끝난 세션의 마지막 결과를 거두려고 쓴다
    def reopen(self, session_id: str, log: str | Path, offset: int) -> None:
        self.pipe = None
        self.session_id = session_id
        self.log = HeadlessLog(log, offset)
        self.log.poll()
        self._awaiting = 0

    # 사용자 글 하나를 넣는다. 도는 턴이 있으면 CLI 가 그 턴이 끝난 뒤 받는다. 넣지 못하면 RuntimeError
    def send(self, text: str) -> None:
        if not self.alive:
            raise RuntimeError('헤드리스 세션이 떠 있지 않다')
        line = json.dumps({'type': 'user', 'message': {'role': 'user', 'content': text}}, ensure_ascii=False)
        self._awaiting += 1
        try:
            self.pipe.write(line)
        except RuntimeError:
            self._awaiting -= 1
            raise

    # 새 출력 줄. 되돌아온 입력만큼 기다리는 입력 수를 줄인다
    def poll(self) -> list[dict]:
        if not self.log:
            return []
        events = self.log.poll()
        back = sum(1 for e in events if HeadlessLog.is_input(e))
        self._awaiting = max(0, self._awaiting - back)
        return events

    # 이번 실행에서 끝난 턴(result 줄)들. 오래된 것부터
    def results(self) -> list[dict]:
        return [e for e in self.log.events if e.get('type') == 'result'] if self.log else []

    def terminate(self) -> None:
        if self.pipe and self.pipe.alive:
            self.stopping = True
            self.pipe.terminate()

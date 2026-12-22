import time
import uuid
from collections.abc import Callable
from pathlib import Path

from loguru import logger

from ...l0.agent_launch import AgentLaunch
from ...l0.director_record import DirectorRecord
from ...l0.headless_dialect import HeadlessDialect
from ...l0.headless_log import HeadlessLog
from ...l0.launch_env import LaunchEnv
from ...l0.record_store import RecordStore
from ...l0.project_key import ProjectKey
from ...l0.work_ledger import SessionKey, WorkLedger
from ...l1.pty_link import PtyLink
from ...l2.headless_agent import HeadlessAgent

# 치프 도구 MCP 서버 이름. 도구는 mcp__chief__report 처럼 보인다
CHIEF_MCP = 'chief'
# 태스크 세션에 붙이는 결정 아카이브·스펙 도구 MCP 서버 이름(탭과 같은 것)
OVERSEER_MCP = 'overseer'
# 태스크를 띄우는 모델
TASK_MODEL = 'opus'
# 끊긴 세션을 다시 띄우는 횟수. 넘으면 맡긴 쪽에 실패로 알린다
MAX_ATTEMPTS = 1
# 세션이 끊겨 다시 띄울 때 넣는 알림
RESUMED = '세션이 끊겨 같은 대화로 다시 띄웠다. 끊기기 전의 턴은 끝나지 않았다.'
# 치프가 턴을 마쳤는데 열린 작업에 보고도 기다리는 태스크도 없을 때 한 번 넣는 알림
REMIND = '{job} 은(는) 아직 report 로 보고하지 않았고 진행 중인 태스크도 없다.'
# 맥락을 비운 치프에게 앞서 맡았던 작업에 이어서 지시할 때 붙이는 머리
EARLIER = '[지난 작업 내용] 맥락을 비우기 전에 맡았던 작업이라 지시와 마지막 보고를 붙인다'


# 작업 기록을 받아 치프·태스크 세션을 띄우고 내리며, 그 사이의 글을 받는 세션에 넣고, 턴의 결과를 작업 기록에 남긴다
# 세션은 보관 프로세스에 헤드리스로 띄운다. 서버를 다시 띄우면 restore 로 다시 붙고, 그동안 끝난 턴의 결과도 거둔다
# 디렉터에게 갈 글은 넣지 않는다. 디렉터 탭은 서버가 쉬는 때를 보고 넣는다
class WorkDispatcher:
    # 치프가 맡은 일 없이 이만큼(초) 쉬면 세션을 내리고 맥락을 비운다. 다음 지시는 새 대화로 받는다
    REST_SECONDS = 300

    # data_dir: 패널 기록 폴더. 작업 기록과 헤드리스 출력은 그 안 work/ 에 둔다
    # root: 프로젝트들이 모인 폴더. 치프의 작업 폴더다
    # env: 헤드리스 CLI 에 줄 환경(부모 세션과 탭 표식을 걷어 낸 것). options: 치프 설정을 실행 인자로 넘길 꼴로 고친다
    # chief_mcp, overseer_mcp: MCP 서버 실행 명령 {command, args}. chief_protocol, task_protocol: 세션에 넣는 규약 파일
    # launch, headless: 치프와 태스크를 띄울 CLI 의 실행 방법과 헤드리스 입출력 규칙
    # 사람이 보지 않는 동안 일을 이어 가야 하므로 치프와 태스크는 권한 확인 없이 띄운다
    def __init__(self, ledger: WorkLedger, director: DirectorRecord, link: PtyLink, data_dir: str | Path, root: str | Path,
                 env: Callable[[], dict[str, str]], chief_mcp: dict, overseer_mcp: dict, chief_protocol: str | Path,
                 task_protocol: str | Path, records: RecordStore | None = None,
                 options: Callable[[dict], dict] | None = None, *, launch: AgentLaunch, headless: HeadlessDialect):
        self.ledger = ledger
        self.director = director
        self.link = link
        self.data_dir = Path(data_dir)
        self.work_dir = self.data_dir / 'work'
        self.root = Path(root)
        self.env = env
        self.chief_mcp = chief_mcp
        self.overseer_mcp = overseer_mcp
        self.chief_protocol = Path(chief_protocol)
        self.task_protocol = Path(task_protocol)
        self.records = records
        self.options = options or (lambda s: s)
        self.launch = launch
        self.headless = headless
        self.clock = time.monotonic
        # 전체 재시작을 기다리는 동안: 새 세션을 띄우지 않고 글도 넣지 않는다. 결과는 계속 거둔다
        self.hold = False
        self.agents: dict[str, HeadlessAgent] = {}
        self._alive: set[str] = set()
        self._active: dict[str, float] = {}
        self._relaunch: set[str] = set()

    # 서버를 다시 띄운 뒤: 작업 기록에 남은 세션마다 보관 프로세스에 다시 붙는다. 그동안 끝난 세션은 출력만 다시 읽는다
    def restore(self) -> None:
        for key, s in self.ledger.sessions().items():
            if not s.get('session_id') or not s.get('log') or s.get('closed'):
                continue
            cwd = self._cwd(key)
            if cwd is None:
                continue
            agent = self._agent(key, cwd)
            try:
                if agent.attach():
                    self._alive.add(key)
                else:
                    agent.reopen(s['session_id'], s['log'], int(s.get('offset') or 0))
            except RuntimeError as e:
                logger.error(f"헤드리스 세션에 다시 붙지 못했다: key={key}, {e}")
                agent.reopen(s['session_id'], s['log'], int(s.get('offset') or 0))
            self._active[key] = self.clock()
        logger.info(f"헤드리스 세션 복원: {len(self.agents)}개, 떠 있던 세션에 다시 붙음 {len(self._alive)}개")

    # 한 바퀴: 출력을 읽어 턴의 결과를 남기고, 끝난 세션을 정리하고, 쉬는 세션에 글을 넣고, 쉬는 치프를 내린다. 바뀐 것이 있으면 True
    def tick(self) -> bool:
        changed = False
        for key, agent in list(self.agents.items()):
            if agent.poll():
                self._active[key] = self.clock()
                changed = True
            changed |= self._harvest(key, agent)
            if key in self._alive and not agent.alive:
                self._alive.discard(key)
                self._exited(key, agent)
                changed = True
            changed |= self._sweep(key, agent)
        if not self.hold:
            for to in self.ledger.recipients():
                if to != WorkLedger.DIRECTOR:
                    changed |= self._deliver(to)
            changed |= self._rest()
        return changed

    # 헤드리스 세션 가운데 턴을 도는 것이 있다. 전체 재시작은 이것이 없을 때까지 기다린다
    @property
    def busy(self) -> bool:
        return any(a.alive and a.busy for a in self.agents.values())

    # 쉴 때 이어서 다시 띄운다(패널 도구나 규약을 고쳤을 때). 쉬는 치프는 바로 내리고 다음 글을 받을 때 같은 대화로 띄운다
    def request_relaunch(self) -> None:
        self._relaunch = {k for k, a in self.agents.items() if a.alive}

    # 닫힌 태스크의 세션을 내리고, 내려 있으면 더 살피지 않는다. 진행 줄을 보려고 출력 파일 자리는 남긴다
    def _sweep(self, key: str, agent: HeadlessAgent) -> bool:
        task_id = SessionKey.task_of(key)
        if task_id is None:
            return False
        task = self.ledger.task(task_id)
        if task and task['status'] != 'closed':
            return False
        if agent.alive:
            if not agent.stopping:
                agent.terminate()
            return False
        del self.agents[key]
        self._active.pop(key, None)
        self.ledger.set_session(key, closed=True)
        return True

    # 결과 거두기 -------------------------------------------------------------

    # 이번 실행에서 아직 다루지 않은 턴 결과를 다룬다
    def _harvest(self, key: str, agent: HeadlessAgent) -> bool:
        results = agent.results()
        state = self.ledger.session(key)
        handled = int(state.get('handled') or 0)
        if len(results) <= handled:
            return False
        task_id, chief = SessionKey.task_of(key), SessionKey.chief_of(key)
        for result in results[handled:]:
            if task_id is not None:
                self._task_result(task_id, agent, result)
            elif chief is not None:
                self._chief_result(chief)
        self.ledger.set_session(key, handled=len(results), attempts=0)
        return True

    def _task_result(self, task_id: str, agent: HeadlessAgent, result: dict) -> None:
        text = result['text'].strip()
        error = result['error']
        if error and not text:
            text = f'턴이 실패로 끝났다: {result.get("reason")}'
        self.ledger.task_report(task_id, text, error=error)
        logger.info(f"태스크 보고: task={task_id}, error={error}, len={len(text)}")
        # 일 하나를 마쳤으니 내린다. 이어서 시키면 같은 대화로 다시 띄운다
        agent.terminate()

    # 치프가 턴을 마쳤다. 열린 작업에 보고도 기다리는 태스크도 없으면 한 번 알린다
    def _chief_result(self, chief: str) -> None:
        if self.ledger.pending(SessionKey.chief(chief)):
            return
        for job in self.ledger.jobs(chief=chief, status='open'):
            if job.get('reminded') or self.ledger.tasks(chief=chief, job=job['id'], status='open'):
                continue
            self.ledger.notice(SessionKey.chief(chief), REMIND.format(job=job['id']), job=job['id'])
            self.ledger.mark_reminded(job['id'])
            logger.info(f"보고를 빠뜨린 작업을 알린다: chief={chief}, job={job['id']}")

    # 세션이 끝났다. 턴을 마치지 못하고 끊겼으면 같은 대화로 한 번 다시 띄운다. 또 끊기면 맡긴 쪽에 알린다
    def _exited(self, key: str, agent: HeadlessAgent) -> None:
        self._relaunch.discard(key)
        if not agent.busy:
            return
        attempts = int(self.ledger.session(key).get('attempts') or 0) + 1
        self.ledger.set_session(key, attempts=attempts)
        err = self._err_tail(agent)
        logger.warning(f"헤드리스 세션이 턴을 마치지 못하고 끝났다: key={key}, attempts={attempts}, err={err!r}")
        task_id, chief = SessionKey.task_of(key), SessionKey.chief_of(key)
        if task_id is not None:
            task = self.ledger.task(task_id)
            if not task or task['status'] != 'open':
                return
            if attempts <= MAX_ATTEMPTS:
                self.ledger.notice(key, RESUMED, job=task['job'])
            else:
                self.ledger.task_report(task_id, f'세션이 거듭 끊겨 그만뒀다.{" 오류 출력: " + err if err else ""}', error=True)
        elif chief is not None and self.ledger.jobs(chief=chief, status='open'):
            if attempts <= MAX_ATTEMPTS:
                self.ledger.notice(key, RESUMED)
            else:
                self.ledger.notice(WorkLedger.DIRECTOR, f'치프 {chief} 의 세션이 거듭 끊겼다.{" 오류 출력: " + err if err else ""}')

    def _err_tail(self, agent: HeadlessAgent) -> str:
        if not agent.log:
            return ''
        try:
            return agent.log.path.with_suffix('.err').read_text(encoding='utf-8', errors='replace').strip()[-300:]
        except OSError:
            return ''

    # 글 넣기 ------------------------------------------------------------------

    # 받는 쪽 세션에 아직 넣지 않은 글을 넣는다. 세션이 없으면 띄우고, 턴을 도는 중이면 다음에 넣는다
    def _deliver(self, to: str) -> bool:
        mails = self.ledger.pending(to)
        if not mails:
            return False
        cwd = self._cwd(to)
        if cwd is None:
            return False
        agent = self._agent(to, cwd)
        if agent.alive and (agent.busy or agent.stopping):
            return False
        try:
            if not agent.alive:
                self._start(to, agent)
            text = self._compose(to, mails)
            agent.send(text)
        except RuntimeError as e:
            logger.error(f"헤드리스 세션에 글을 넣지 못했다: to={to}, {e}")
            return False
        self.ledger.mark_delivered([m['id'] for m in mails])
        seen = self.ledger.session(to).get('jobs_seen') or []
        jobs = [m['job'] for m in mails if m.get('job') and m['job'] not in seen]
        self.ledger.set_session(to, started=True, jobs_seen=seen + jobs)
        self._active[to] = self.clock()
        logger.info(f"헤드리스 세션에 글을 넣었다: to={to}, mails={[m['id'] for m in mails]}")
        return True

    # 넣을 글. 맥락을 비운 치프에게 앞서 맡았던 작업에 이어서 지시하면 그 작업의 지시와 마지막 보고를 붙인다
    def _compose(self, to: str, mails: list[dict]) -> str:
        text = WorkLedger.letters(mails, self._project_name)
        if SessionKey.chief_of(to) is None:
            return text
        seen = set(self.ledger.session(to).get('jobs_seen') or [])
        earlier = []
        for m in mails:
            if m['kind'] == 'follow' and m.get('job') and m['job'] not in seen and m['job'] not in {e['id'] for e in earlier}:
                job = self.ledger.job(m['job'])
                if job:
                    earlier.append(job)
        if not earlier:
            return text
        blocks = []
        for job in earlier:
            last = job['reports'][-1]['text'] if job['reports'] else '(보고 없음)'
            blocks.append(f'{job["id"]} 지시:\n{job["instruction"]}\n\n{job["id"]} 마지막 보고:\n{last}')
        return f'{text}\n\n{EARLIER}\n\n' + '\n\n'.join(blocks)

    def _project_name(self, task_id: str) -> str:
        task = self.ledger.task(task_id)
        return Path(task['project']).name if task else ''

    # 세션을 띄운다. 작업 기록에 대화가 있으면 이어서, 없으면 새 대화로
    def _start(self, key: str, agent: HeadlessAgent) -> None:
        state = self.ledger.session(key)
        resume = bool(state.get('session_id') and state.get('started'))
        session_id = state['session_id'] if resume else str(uuid.uuid4())
        chief, task_id = SessionKey.chief_of(key), SessionKey.task_of(key)
        if chief is not None:
            args, launch = self._chief_args(chief), None
        else:
            args, launch = self._task_args(task_id, agent.cwd), LaunchEnv(agent.cwd)
        agent.start(session_id, resume, args, self.env(), launch)
        self.ledger.set_session(key, session_id=session_id, log=str(agent.log.path), offset=agent.log.start, handled=0,
                                started=resume, jobs_seen=state.get('jobs_seen') if resume else [])
        self._alive.add(key)

    def _chief_args(self, chief: str) -> list[str]:
        settings = next((c for c in self.director.chiefs() if c['name'] == chief), None) or {}
        servers = {CHIEF_MCP: {'type': 'stdio', 'command': self.chief_mcp['command'], 'args': list(self.chief_mcp.get('args', [])),
                               'env': {'OVERSEER_DATA': str(self.data_dir), 'OVERSEER_CHIEF': chief,
                                       'OVERSEER_PROJECTS_ROOT': str(self.root)}}}
        return [*self._model_args(settings), self.launch.skip_permissions(), *self.launch.instructions_args(self.chief_protocol),
                *self._attach(SessionKey.chief(chief), servers)]

    # 태스크는 TASK_MODEL 과 맡긴 치프의 에포트로 띄운다. 규약에 그 프로젝트의 결정 기록과 용어를 붙여 넣는다
    def _task_args(self, task_id: str, cwd: str) -> list[str]:
        task = self.ledger.task(task_id) or {}
        chief = next((c for c in self.director.chiefs() if c['name'] == task.get('chief')), None) or {}
        settings = {'model': TASK_MODEL, 'effort': chief.get('effort') or ''}
        servers = {OVERSEER_MCP: {'type': 'stdio', 'command': self.overseer_mcp['command'],
                                  'args': list(self.overseer_mcp.get('args', [])),
                                  'env': {'OVERSEER_DATA': str(self.data_dir), 'OVERSEER_PROJECT': cwd}}}
        prompt = self.work_dir / 'prompts' / f'{HeadlessAgent.safe(SessionKey.task(task_id))}.md'
        prompt.parent.mkdir(parents=True, exist_ok=True)
        parts = [self.task_protocol.read_text(encoding='utf-8') if self.task_protocol.exists() else '']
        if self.records:
            briefing = self.records.briefing(ProjectKey.of(cwd))
            if briefing:
                parts.append(briefing)
        prompt.write_text('\n\n'.join(p for p in parts if p), encoding='utf-8')
        return [*self._model_args(settings), self.launch.skip_permissions(), *self.launch.instructions_args(prompt),
                *self._attach(SessionKey.task(task_id), servers)]

    def _model_args(self, settings: dict) -> list[str]:
        want = self.options({'model': settings.get('model') or 'default', 'effort': settings.get('effort') or ''})
        return self.launch.model_args(want.get('model') or 'default', want.get('effort') or '')

    # 세션마다 MCP 서버를 그 CLI 방식대로 붙인다
    def _attach(self, key: str, servers: dict) -> list[str]:
        return self.launch.attach(servers, self.work_dir / 'mcp' / HeadlessAgent.safe(key))

    # 쉬는 치프 ----------------------------------------------------------------

    # 맡은 작업도 떠 있는 태스크도 넣을 글도 없이 REST_SECONDS 를 쉰 치프는 내리고 맥락을 비운다
    # 다시 띄우라고 표시한 세션은 쉬는 즉시 내리고 대화는 남긴다
    def _rest(self) -> bool:
        changed = False
        now = self.clock()
        for key, agent in list(self.agents.items()):
            if not agent.alive or agent.busy or agent.stopping or self.ledger.pending(key):
                continue
            if key in self._relaunch:
                self._relaunch.discard(key)
                logger.info(f"다시 띄우려고 쉬는 헤드리스 세션을 내린다: key={key}")
                agent.terminate()
                changed = True
                continue
            chief = SessionKey.chief_of(key)
            if chief is None or now - self._active.get(key, now) < self.REST_SECONDS:
                continue
            if self.ledger.jobs(chief=chief, status='open') or self.ledger.tasks(chief=chief, status='open'):
                continue
            logger.info(f"맡은 일이 끝나 쉬는 치프를 내리고 맥락을 비운다: chief={chief}")
            agent.terminate()
            self.ledger.set_session(key, session_id=None, started=False, jobs_seen=[], handled=0)
            changed = True
        return changed

    # 화면 ----------------------------------------------------------------------

    # 오버시어 페이지가 그릴 것: 치프 작업 폴더, 치프마다 상태와 지금 하는 작업, 작업과 태스크 목록
    def snapshot(self) -> dict:
        jobs = self.ledger.jobs()
        tasks = self.ledger.tasks()
        chiefs = []
        for c in self.director.chiefs():
            key = SessionKey.chief(c['name'])
            agent = self.agents.get(key)
            open_jobs = [j for j in jobs if j['chief'] == c['name'] and j['status'] == 'open']
            running = [t for t in tasks if t['chief'] == c['name'] and t['status'] == 'open']
            chiefs.append({**c, 'status': self._status(agent, bool(open_jobs) or bool(running) or bool(self.ledger.pending(key))),
                           'doing': open_jobs[0]['instruction'] if open_jobs else '', 'job': open_jobs[0]['id'] if open_jobs else None,
                           'jobs': len(open_jobs), 'tasks': len(running)})
        for t in tasks:
            t['state'] = self._status(self.agents.get(SessionKey.task(t['id'])), t['status'] == 'open')
        return {'hold': self.hold, 'busy': self.busy, 'root': str(self.root), 'chiefs': chiefs, 'jobs': jobs[:100], 'tasks': tasks[:200]}

    # working: 턴을 도는 중. waiting: 떠 있거나 맡은 일이 있지만 지금은 쉼(보고나 차례를 기다림). idle: 맡은 일 없이 떠 있음. off: 내려 있음
    @staticmethod
    def _status(agent: HeadlessAgent | None, has_work: bool) -> str:
        if agent and agent.alive and agent.busy:
            return 'working'
        if has_work:
            return 'waiting'
        return 'idle' if agent and agent.alive else 'off'

    # 세션 하나의 진행 줄(넣은 글, 답 글, 도구 호출, 턴 끝). 출력 파일 전체에서 최근 것 limit 개
    def entries(self, key: str, limit: int = 200) -> list[dict]:
        state = self.ledger.session(key)
        log = state.get('log')
        if not log:
            return []
        reader = HeadlessLog(log, 0)
        reader.poll()
        rows = self.headless.entries(reader.events)
        return rows[-limit:] if limit > 0 else rows

    # 내부 --------------------------------------------------------------------

    def _agent(self, key: str, cwd: str) -> HeadlessAgent:
        agent = self.agents.get(key)
        if agent is None:
            agent = HeadlessAgent(key, cwd, self.link, self.work_dir / 'logs', self.launch, self.headless)
            self.agents[key] = agent
        return agent

    # 세션의 작업 폴더. 치프는 프로젝트들이 모인 폴더, 태스크는 그 프로젝트. 모르는 세션이면 None
    def _cwd(self, key: str) -> str | None:
        if SessionKey.chief_of(key) is not None:
            return str(self.root)
        task_id = SessionKey.task_of(key)
        task = self.ledger.task(task_id) if task_id is not None else None
        return task['project'] if task else None

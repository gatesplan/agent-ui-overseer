import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .session_key import SessionKey

# 작업 기록 폴더(패널 기록 폴더 안 work/)
#   ledger.json  {next: {job, task, mail}, jobs: [...], tasks: [...], mail: [...], sessions: {...}}
#   ledger.lock  읽거나 고치는 동안만 있는 잠금 파일. 디렉터·치프의 MCP 프로세스와 패널 서버가 함께 쓴다
#                읽기도 잠근다. 다른 프로세스가 파일을 바꿔 끼우는 동안 읽으면 Windows 에서 읽기나 바꿔 끼우기가 실패한다
# 작업(J-n): 디렉터가 치프에게 맡긴 일 하나 {id, chief, instruction, status, at, updated, reports, followups, reminded}
# 태스크(T-n): 치프가 프로젝트 폴더에 맡긴 일 하나 {id, chief, job, project, instruction, status, at, updated, reports, followups, attempts}
# 글(m-n): 디렉터, 치프, 태스크 사이에 오갈 글 하나 {id, to, sender, kind, job, task, status, text, at, delivered}
#   to, sender: 'director' | 치프나 태스크의 이름표(SessionKey) | 'server'. 서버가 받는 쪽 세션에 넣으면 delivered 에 시각을 적는다
# sessions: 서버가 띄운 헤드리스 세션의 상태 {이름표(SessionKey): {...}}. 서버를 다시 띄워도 이어 가려고 둔다
# 번호는 지운 뒤에도 다시 쓰지 않는다. 쓰기는 임시 파일을 만든 뒤 바꿔 끼워 읽는 쪽이 반쯤 쓴 파일을 보지 않게 한다


# 디렉터가 치프에게 맡긴 작업, 치프가 연 태스크, 그 사이에 오갈 글을 작업 기록 폴더에 지킨다
# 글머리(누가 보낸 글인지 밝히는 첫 줄)도 여기서 정한다. 받는 세션은 이 줄로 보낸 쪽을 안다
class WorkLedger:
    DIRECTOR = 'director'
    SERVER = 'server'
    # 치프 보고의 상태
    REPORTS = {'done': '끝남', 'blocked': '막힘', 'question': '물을 것 있음'}
    JOB_STATUS = {'open': '진행 중', 'reported': '보고함'}
    TASK_STATUS = {'open': '진행 중', 'reported': '보고함', 'closed': '닫힘'}
    # 보낸 지 이만큼 지난, 받는 쪽에 넣은 글은 지운다. 그래도 이 수만큼은 남긴다
    MAIL_KEEP_DAYS = 7
    MAIL_KEEP = 200
    # 잠금을 기다리는 시간과, 이보다 오래된 잠금 파일은 쓰다 죽은 것으로 보고 치우는 시간(초)
    LOCK_WAIT = 10.0
    LOCK_STALE = 15.0

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)
        self.path = self.folder / 'ledger.json'
        self._lock = self.folder / 'ledger.lock'

    # 작업 --------------------------------------------------------------------

    # 디렉터가 치프에게 새 작업을 맡긴다. 치프에게 갈 지시 글을 함께 남긴다
    def assign(self, chief: str, instruction: str) -> dict:
        chief, instruction = self._text('chief', chief), self._text('instruction', instruction)

        def change(d: dict) -> dict:
            job = {'id': self._next(d, 'job', 'J'), 'chief': chief, 'instruction': instruction, 'status': 'open',
                   'at': self._now(), 'updated': self._now(), 'reports': [], 'followups': [], 'reminded': False}
            d['jobs'].append(job)
            self._mail(d, SessionKey.chief(chief), self.DIRECTOR, 'assign', instruction, job=job['id'])
            return job
        return self._change(change)

    # 디렉터가 맡긴 작업에 이어서 지시한다(고쳐 달라, 사용자의 답 등). 보고한 작업이면 다시 연다. 없는 작업이면 None
    def follow_up(self, job_id: str, text: str) -> dict | None:
        text = self._text('text', text)

        def change(d: dict) -> dict | None:
            job = self._find(d['jobs'], job_id)
            if job is None:
                return None
            job['followups'].append({'at': self._now(), 'text': text})
            job.update(status='open', updated=self._now(), reminded=False)
            self._mail(d, SessionKey.chief(job['chief']), self.DIRECTOR, 'follow', text, job=job['id'])
            return job
        return self._change(change)

    # 치프가 작업을 보고한다. 작업을 보고함으로 두고 디렉터에게 갈 보고 글을 남긴다
    # 그 치프의 작업이 아니거나 없는 작업이면 LookupError, 상태가 잘못되면 ValueError
    def report(self, job_id: str, chief: str, status: str, text: str) -> dict:
        if status not in self.REPORTS:
            raise ValueError(f'모르는 보고 상태다: {status}. {", ".join(self.REPORTS)} 중 하나')
        text = self._text('text', text)

        def change(d: dict) -> dict:
            job = self._find(d['jobs'], job_id)
            if job is None or job['chief'] != chief:
                raise LookupError(f'이 치프가 맡은 작업이 아니다: {job_id}')
            job['reports'].append({'at': self._now(), 'status': status, 'text': text})
            job.update(status='reported', updated=self._now())
            self._mail(d, self.DIRECTOR, SessionKey.chief(chief), 'report', text, job=job['id'], status=status)
            return job
        return self._change(change)

    # 보고를 빠뜨린 작업에 한 번 알렸다고 적는다. 다음 지시가 오면 다시 알릴 수 있다
    def mark_reminded(self, job_id: str) -> None:
        def change(d: dict) -> None:
            job = self._find(d['jobs'], job_id)
            if job:
                job['reminded'] = True
        self._change(change)

    def job(self, job_id: str) -> dict | None:
        return self._find(self._view()['jobs'], job_id)

    # 최근 것부터
    def jobs(self, chief: str | None = None, status: str | None = None) -> list[dict]:
        return [j for j in reversed(self._view()['jobs'])
                if (chief is None or j['chief'] == chief) and (status is None or j['status'] == status)]

    # 태스크 --------------------------------------------------------------------

    # 치프가 맡은 작업 하나를 위해 프로젝트 폴더에 태스크를 연다. 태스크에게 갈 지시 글을 함께 남긴다
    def open_task(self, chief: str, job_id: str, project: str, instruction: str) -> dict:
        instruction, project = self._text('instruction', instruction), self._text('project', project)

        def change(d: dict) -> dict:
            job = self._find(d['jobs'], job_id)
            if job is None or job['chief'] != chief:
                raise LookupError(f'이 치프가 맡은 작업이 아니다: {job_id}')
            task = {'id': self._next(d, 'task', 'T'), 'chief': chief, 'job': job['id'], 'project': project,
                    'instruction': instruction, 'status': 'open', 'at': self._now(), 'updated': self._now(),
                    'reports': [], 'followups': [], 'attempts': 0}
            d['tasks'].append(task)
            self._mail(d, SessionKey.task(task['id']), SessionKey.chief(chief), 'task', instruction, job=job['id'], task=task['id'])
            return task
        return self._change(change)

    # 치프가 태스크에 이어서 지시한다. 보고한 태스크면 다시 연다. 닫힌 태스크나 그 치프의 것이 아니면 LookupError
    def task_send(self, task_id: str, chief: str, text: str) -> dict:
        text = self._text('text', text)

        def change(d: dict) -> dict:
            task = self._find(d['tasks'], task_id)
            if task is None or task['chief'] != chief:
                raise LookupError(f'이 치프가 연 태스크가 아니다: {task_id}')
            if task['status'] == 'closed':
                raise LookupError(f'닫힌 태스크다: {task_id}. 새 태스크를 연다')
            task['followups'].append({'at': self._now(), 'text': text})
            task.update(status='open', updated=self._now())
            self._mail(d, SessionKey.task(task['id']), SessionKey.chief(chief), 'task_follow', text, job=task['job'], task=task['id'])
            return task
        return self._change(change)

    # 치프가 태스크를 닫는다. 더 시킬 일이 없다는 뜻이다. 그 치프의 것이 아니면 LookupError
    def close_task(self, task_id: str, chief: str | None = None) -> dict:
        def change(d: dict) -> dict:
            task = self._find(d['tasks'], task_id)
            if task is None or (chief is not None and task['chief'] != chief):
                raise LookupError(f'이 치프가 연 태스크가 아니다: {task_id}')
            task.update(status='closed', updated=self._now())
            # 아직 넣지 못한 지시는 거둔다
            for m in d['mail']:
                if m['to'] == SessionKey.task(task_id) and not m['delivered']:
                    m['delivered'] = self._now()
            return task
        return self._change(change)

    # 태스크가 일을 마치고 보고했다(턴의 마지막 답). 태스크를 보고함으로 두고 치프에게 갈 보고 글을 남긴다
    # error: 보고가 아니라 세션이 끊기거나 실패한 것. 치프에게 그렇게 알린다
    def task_report(self, task_id: str, text: str, error: bool = False) -> dict | None:
        def change(d: dict) -> dict | None:
            task = self._find(d['tasks'], task_id)
            if task is None or task['status'] == 'closed':
                return None
            body = str(text or '').strip() or '(답 글이 비었다)'
            task['reports'].append({'at': self._now(), 'text': body, 'error': error})
            task.update(status='reported', updated=self._now())
            self._mail(d, SessionKey.chief(task['chief']), SessionKey.task(task_id), 'task_report', body, job=task['job'], task=task_id,
                       status='error' if error else 'done')
            return task
        return self._change(change)

    # 끊긴 태스크를 다시 띄운 횟수를 하나 올린다. 올린 뒤의 횟수
    def add_attempt(self, task_id: str) -> int:
        def change(d: dict) -> int:
            task = self._find(d['tasks'], task_id)
            if task is None:
                return 0
            task['attempts'] = int(task.get('attempts') or 0) + 1
            return task['attempts']
        return self._change(change)

    def task(self, task_id: str) -> dict | None:
        return self._find(self._view()['tasks'], task_id)

    # 최근 것부터
    def tasks(self, chief: str | None = None, job: str | None = None, status: str | None = None) -> list[dict]:
        return [t for t in reversed(self._view()['tasks'])
                if (chief is None or t['chief'] == chief) and (job is None or t['job'] == job)
                and (status is None or t['status'] == status)]

    # 글 ------------------------------------------------------------------------

    # 서버가 남기는 알림 글. 받는 쪽: 치프나 태스크의 이름표(SessionKey), 'director'
    def notice(self, to: str, text: str, job: str | None = None) -> dict:
        text = self._text('text', text)
        return self._change(lambda d: self._mail(d, to, self.SERVER, 'notice', text, job=job))

    # 받는 쪽에 아직 넣지 않은 글. 오래된 것부터
    def pending(self, to: str | None = None) -> list[dict]:
        return [m for m in self._view()['mail'] if not m['delivered'] and (to is None or m['to'] == to)]

    # 아직 넣지 않은 글이 있는 받는 쪽들
    def recipients(self) -> list[str]:
        out: list[str] = []
        for m in self.pending():
            if m['to'] not in out:
                out.append(m['to'])
        return out

    # 받는 쪽 세션에 넣었다고 적는다
    def mark_delivered(self, ids: list[str]) -> None:
        wanted = set(ids)

        def change(d: dict) -> None:
            for m in d['mail']:
                if m['id'] in wanted and not m['delivered']:
                    m['delivered'] = self._now()
        self._change(change)

    # 받는 쪽에 넣은 글. 최근 것부터
    def delivered(self, to: str, limit: int = 0) -> list[dict]:
        out = [m for m in reversed(self._view()['mail']) if m['to'] == to and m['delivered']]
        return out[:limit] if limit > 0 else out

    # 디렉터가 일을 마치지 않았다: 보고를 기다리는 작업이 있거나 아직 넣지 않은 보고가 있다
    def director_waiting(self) -> bool:
        d = self._view()
        return any(j['status'] == 'open' for j in d['jobs']) or any(not m['delivered'] and m['to'] == self.DIRECTOR for m in d['mail'])

    # 글을 받는 세션에 넣을 글. 첫 줄 글머리로 누가 보냈는지 밝힌다. 여러 글이면 빈 줄로 잇는다
    @classmethod
    def letters(cls, mails: list[dict], project_name: Callable[[str], str] | None = None) -> str:
        return '\n\n'.join(cls.letter(m, project_name) for m in mails)

    @classmethod
    def letter(cls, m: dict, project_name: Callable[[str], str] | None = None) -> str:
        kind, job, task = m['kind'], m.get('job'), m.get('task')
        if kind == 'assign':
            head = f'[디렉터 지시: {job}]'
        elif kind == 'follow':
            head = f'[디렉터 지시: {job} 이어서]'
        elif kind == 'report':
            head = f'[치프 보고: {SessionKey.chief_of(m["sender"]) or m["sender"]} · {job} · {cls.REPORTS.get(m.get("status"), m.get("status"))}]'
        elif kind == 'task':
            head = f'[치프 지시: {task} · {job}]'
        elif kind == 'task_follow':
            head = f'[치프 지시: {task} 이어서]'
        elif kind == 'task_report':
            project = project_name(task) if project_name else ''
            state = '실패' if m.get('status') == 'error' else '보고'
            head = f'[태스크 {state}: {task}{" · " + project if project else ""} · {job}]'
        else:
            head = '[서버 알림]' + (f' {job}' if job else '')
        return f'{head}\n{m["text"]}'

    # 세션 상태 ---------------------------------------------------------------

    def session(self, key: str) -> dict:
        return dict(self._view()['sessions'].get(key) or {})

    def sessions(self) -> dict[str, dict]:
        return {k: dict(v) for k, v in self._view()['sessions'].items()}

    # 준 칸만 바꾼다. 값이 None 인 칸은 지운다
    def set_session(self, key: str, **fields) -> dict:
        def change(d: dict) -> dict:
            s = d['sessions'].setdefault(key, {})
            for k, v in fields.items():
                if v is None:
                    s.pop(k, None)
                else:
                    s[k] = v
            return dict(s)
        return self._change(change)

    def drop_session(self, key: str) -> None:
        self._change(lambda d: d['sessions'].pop(key, None))

    # 바뀌었는지 보는 서명
    def signature(self) -> tuple:
        try:
            st = self.path.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return (None, None)

    # 내부 --------------------------------------------------------------------

    # 잠근 채로 읽는다. 바깥에서 읽는 것은 모두 이것으로 한다
    def _view(self) -> dict:
        with self._locked():
            return self._read()

    # 잠근 쪽에서만 부른다. 파일이 없으면 빈 기록. 읽지 못하면 그대로 실패한다. 빈 기록으로 보고 이어 가면 남의 기록을 덮어쓴다
    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            data = {}
        if not isinstance(data, dict):
            data = {}
        for key in ('jobs', 'tasks', 'mail'):
            if not isinstance(data.get(key), list):
                data[key] = []
        if not isinstance(data.get('sessions'), dict):
            data['sessions'] = {}
        if not isinstance(data.get('next'), dict):
            data['next'] = {}
        return data

    # 잠근 채로 읽고 고쳐 쓴다. change 가 돌려준 것을 돌려준다
    def _change(self, change):
        with self._locked():
            d = self._read()
            out = change(d)
            self._prune(d)
            self._dump(d)
        return out

    # 같은 폴더의 다른 파일(탭 상태)도 이 잠금으로 읽고 쓴다
    @contextmanager
    def locked(self):
        with self._locked():
            yield

    @contextmanager
    def _locked(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.LOCK_WAIT
        while True:
            try:
                fd = os.open(self._lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                break
            except FileExistsError:
                try:
                    if time.time() - self._lock.stat().st_mtime > self.LOCK_STALE:
                        self._lock.unlink(missing_ok=True)
                        continue
                except OSError:
                    continue
                if time.monotonic() > deadline:
                    raise RuntimeError(f'작업 기록이 잠겨 있다: {self._lock}')
                time.sleep(0.02)
        try:
            yield
        finally:
            self._lock.unlink(missing_ok=True)

    def _dump(self, data: dict) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.folder, prefix='.ledger.', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def _prune(self, d: dict) -> None:
        cut = (datetime.now(timezone.utc) - timedelta(days=self.MAIL_KEEP_DAYS)).isoformat(timespec='seconds')
        mail = d['mail']
        keep_from = max(0, len(mail) - self.MAIL_KEEP)
        d['mail'] = [m for i, m in enumerate(mail) if not m['delivered'] or i >= keep_from or m['at'] >= cut]

    def _mail(self, d: dict, to: str, sender: str, kind: str, text: str, job: str | None = None, task: str | None = None,
              status: str | None = None) -> dict:
        m = {'id': self._next(d, 'mail', 'm'), 'to': to, 'sender': sender, 'kind': kind, 'job': job, 'task': task,
             'status': status, 'text': text, 'at': self._now(), 'delivered': None}
        d['mail'].append(m)
        return m

    @staticmethod
    def _next(d: dict, key: str, prefix: str) -> str:
        pools = {'job': d['jobs'], 'task': d['tasks'], 'mail': d['mail']}
        used = [int(x['id'].split('-')[1]) for x in pools[key] if re.fullmatch(rf'{prefix}-\d+', str(x.get('id')))]
        n = max([d['next'].get(key, 1) if isinstance(d['next'].get(key), int) else 1, *(u + 1 for u in used)])
        d['next'][key] = n + 1
        return f'{prefix}-{n}'

    @staticmethod
    def _find(items: list[dict], ref: str) -> dict | None:
        return next((x for x in items if x.get('id') == ref), None)

    @staticmethod
    def _text(name: str, value) -> str:
        text = str(value or '').strip()
        if not text:
            raise ValueError(f'{name} 이(가) 비었다')
        return text

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat(timespec='seconds')

from pathlib import Path

from ...l0.tab_activity import TabActivity
from ...l0.work_ledger import WorkLedger

# 목록 한 줄에 넣는 글 길이
LINE = 120


# 작업 기록과 패널 탭 상태를 받아 디렉터와 치프의 도구가 보일 글을 돌려준다
# 작업과 태스크는 한 줄 목록과 자세히 보기, 프로젝트는 탭이 일하는 중인지와 그 프로젝트에 떠 있는 태스크
class WorkView:
    def __init__(self, ledger: WorkLedger, tabs: TabActivity | None = None):
        self.ledger = ledger
        self.tabs = tabs

    # 작업 한 줄: 번호 [상태] 치프 · 지시 · 마지막 보고
    @staticmethod
    def job_line(j: dict) -> str:
        last = j['reports'][-1] if j['reports'] else None
        report = f' · 보고({WorkLedger.REPORTS.get(last["status"], last["status"])}): {WorkView._clip(last["text"])}' if last else ''
        return f'{j["id"]} [{WorkLedger.JOB_STATUS.get(j["status"], j["status"])}] {j["chief"]} · {WorkView._clip(j["instruction"])}{report}'

    # 태스크 한 줄: 번호 [상태] 프로젝트 · 작업 · 지시 · 마지막 보고
    @staticmethod
    def task_line(t: dict) -> str:
        last = t['reports'][-1] if t['reports'] else None
        report = f' · {"실패" if last.get("error") else "보고"}: {WorkView._clip(last["text"])}' if last else ''
        return (f'{t["id"]} [{WorkLedger.TASK_STATUS.get(t["status"], t["status"])}] {Path(t["project"]).name} · {t["job"]} · '
                f'{WorkView._clip(t["instruction"])}{report}')

    def jobs_text(self, chief: str | None = None, status: str | None = None) -> str:
        jobs = self.ledger.jobs(chief, status)
        return '\n'.join(self.job_line(j) for j in jobs) or '작업이 없다'

    def tasks_text(self, chief: str | None = None, job: str | None = None) -> str:
        tasks = self.ledger.tasks(chief, job)
        return '\n'.join(self.task_line(t) for t in tasks) or '태스크가 없다'

    # 작업 하나: 지시, 이어서 한 지시, 보고, 그 작업의 태스크. chief 를 주면 그 치프의 작업만 보인다
    def job_text(self, job_id: str, chief: str | None = None) -> str:
        j = self.ledger.job(job_id)
        if j is None or (chief is not None and j['chief'] != chief):
            return f'실패: 없는 작업이다: {job_id}'
        lines = [f'{j["id"]} [{WorkLedger.JOB_STATUS.get(j["status"], j["status"])}] 담당 치프: {j["chief"]} ({j["at"]})',
                 '', '## 지시', j['instruction']]
        for f in j['followups']:
            lines += ['', f'## 이어서 한 지시 ({f["at"]})', f['text']]
        for r in j['reports']:
            lines += ['', f'## 보고: {WorkLedger.REPORTS.get(r["status"], r["status"])} ({r["at"]})', r['text']]
        tasks = self.ledger.tasks(job=j['id'])
        if tasks:
            lines += ['', '## 태스크'] + [f'- {self.task_line(t)}' for t in reversed(tasks)]
        return '\n'.join(lines)

    def task_text(self, task_id: str, chief: str | None = None) -> str:
        t = self.ledger.task(task_id)
        if t is None or (chief is not None and t['chief'] != chief):
            return f'실패: 없는 태스크다: {task_id}'
        lines = [f'{t["id"]} [{WorkLedger.TASK_STATUS.get(t["status"], t["status"])}] {t["project"]} · {t["job"]} ({t["at"]})',
                 '', '## 지시', t['instruction']]
        for f in t['followups']:
            lines += ['', f'## 이어서 한 지시 ({f["at"]})', f['text']]
        for r in t['reports']:
            lines += ['', f'## {"실패" if r.get("error") else "보고"} ({r["at"]})', r['text']]
        return '\n'.join(lines)

    # 프로젝트마다 사용자 탭이 일하는 중인지와 그 프로젝트에 떠 있는 태스크
    # 일하는 중: 에이전트가 턴을 도는 중이거나 에이전트가 띄운 셸 명령이 아직 돈다. 탭을 열어만 둔 것은 일하는 중이 아니다
    def projects_text(self) -> str:
        rows: dict[str, dict] = {}
        for t in self.tabs.report() if self.tabs else []:
            if not t.get('cwd'):
                continue
            key = str(Path(t['cwd'])).lower()
            row = rows.setdefault(key, {'name': t.get('project') or Path(t['cwd']).name, 'tab': None, 'tasks': []})
            row['tab'] = t
        for task in self.ledger.tasks(status='open'):
            key = str(Path(task['project'])).lower()
            rows.setdefault(key, {'name': Path(task['project']).name, 'tab': None, 'tasks': []})['tasks'].append(task)
        if not rows:
            return '열린 탭도 떠 있는 태스크도 없다'
        lines = []
        for row in rows.values():
            tab = row['tab']
            if tab is None:
                state = '탭 없음'
            elif tab['working']:
                state = '사용자 탭이 일하는 중' + (f' (명령: {"; ".join(tab["commands"])})' if tab['commands'] else '')
            else:
                state = '사용자 탭 열려 있음(쉬는 중)' if tab['status'] != 'exited' else '사용자 탭 꺼짐'
            tasks = ', '.join(f'{t["id"]}({t["chief"]})' for t in row['tasks'])
            lines.append(f'- {row["name"]}: {state}{" · 태스크 " + tasks if tasks else ""}')
        return '\n'.join(lines)

    @staticmethod
    def _clip(text: str) -> str:
        one = ' '.join(str(text).split())
        return one if len(one) <= LINE else one[:LINE] + '…'

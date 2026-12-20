from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from ...l0.work_ledger import WorkLedger
from ...l1.work_view import WorkView

INSTRUCTIONS = (
    '치프 세션의 작업과 태스크를 다루는 도구다. 작업(J-n)은 디렉터가 보낸 일, 태스크(T-n)는 이 세션이 프로젝트 폴더에 연 일이다. '
    '디렉터에게는 report 로만 보고한다. 턴을 끝내는 것만으로는 보고가 아니다. '
    '태스크의 보고는 [태스크 보고: ...] 로 시작하는 새 입력으로 온다.'
)
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
WRITE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)
STATUS_HELP = 'status: done(끝남), blocked(막힘), question(디렉터나 사용자의 판단이 필요함).'


# 치프 세션에게 맡은 작업, 태스크 열기와 이어서 지시하기, 디렉터에게 보고하기를 MCP 도구로 내준다
# 치프 하나의 세션에만 붙는다. 그 치프의 작업과 태스크만 다룬다
class ChiefMcp:
    # chief: 이 세션의 치프 이름. root: 프로젝트들이 모인 폴더(치프의 작업 폴더). 프로젝트 이름은 이 폴더 기준으로 푼다
    def __init__(self, ledger: WorkLedger, view: WorkView, chief: str, root: str | Path):
        self.ledger = ledger
        self.view = view
        self.chief = chief
        self.root = Path(root)
        self.server = MCPServer(name='overseer-chief', instructions=INSTRUCTIONS)
        add = self.server.add_tool
        add(self.jobs, name='jobs', annotations=READ_ONLY, description='이 치프가 맡은 작업 목록. 최근 것부터 한 줄씩.')
        add(self.job_view, name='job_view', annotations=READ_ONLY, description='작업 하나(예: J-3)의 지시, 이어서 한 지시, 보고, 태스크를 본다.')
        add(self.task_open, name='task_open', annotations=WRITE,
            description='작업 하나를 위해 프로젝트 폴더에 태스크 세션을 연다. project: 프로젝트 폴더 이름이나 경로. '
                        'instruction: 맡길 일. 태스크 세션은 이 글과 그 프로젝트의 규칙만 본다.')
        add(self.task_send, name='task_send', annotations=WRITE,
            description='태스크에 이어서 보낸다. 같은 대화로 이어서 띄운다.')
        add(self.task_close, name='task_close', annotations=WRITE, description='태스크를 닫는다. 닫은 태스크에는 더 보낼 수 없다.')
        add(self.tasks, name='tasks', annotations=READ_ONLY, description='이 치프가 연 태스크 목록. job 으로 거른다.')
        add(self.task_view, name='task_view', annotations=READ_ONLY, description='태스크 하나(예: T-5)의 지시와 보고를 본다.')
        add(self.report, name='report', annotations=WRITE,
            description='작업 하나를 디렉터에게 보고한다. ' + STATUS_HELP +
                        ' text: 결과, 확인한 것, 남은 것, 관련 태스크 번호. question 이면 무엇을 왜 묻는지.')
        add(self.project_activity, name='project_activity', annotations=READ_ONLY,
            description='프로젝트마다 사용자 탭이 일하는 중인지(턴을 도는 중이거나 셸 명령이 도는 중)와 떠 있는 태스크.')

    def jobs(self) -> str:
        return self.view.jobs_text(chief=self.chief)

    def job_view(self, job: str) -> str:
        return self.view.job_text(job, chief=self.chief)

    def task_open(self, job: str, project: str, instruction: str) -> str:
        folder = self._project(project)
        if folder is None:
            return f'실패: 프로젝트 폴더가 없다: {project}. {self.root} 아래 폴더 이름이나 경로를 준다'
        try:
            t = self.ledger.open_task(self.chief, job, str(folder), instruction)
        except (LookupError, ValueError) as e:
            return f'실패: {e}'
        return f'열었다: {WorkView.task_line(t)}. 보고는 새 입력으로 온다'

    def task_send(self, task: str, text: str) -> str:
        try:
            t = self.ledger.task_send(task, self.chief, text)
        except (LookupError, ValueError) as e:
            return f'실패: {e}'
        return f'보냈다: {WorkView.task_line(t)}'

    def task_close(self, task: str) -> str:
        try:
            t = self.ledger.close_task(task, self.chief)
        except LookupError as e:
            return f'실패: {e}'
        return f'닫았다: {WorkView.task_line(t)}'

    def tasks(self, job: str = '') -> str:
        return self.view.tasks_text(chief=self.chief, job=job or None)

    def task_view(self, task: str) -> str:
        return self.view.task_text(task, chief=self.chief)

    def report(self, job: str, status: str, text: str) -> str:
        try:
            j = self.ledger.report(job, self.chief, status, text)
        except (LookupError, ValueError) as e:
            return f'실패: {e}'
        return f'보고했다: {WorkView.job_line(j)}'

    def project_activity(self) -> str:
        return self.view.projects_text()

    def run(self) -> None:
        self.server.run()

    # 프로젝트 이름이나 경로를 폴더로. 없으면 None
    def _project(self, project: str) -> Path | None:
        given = Path(str(project or '').strip())
        if not str(given):
            return None
        folder = given if given.is_absolute() else self.root / given
        return folder.resolve() if folder.is_dir() else None

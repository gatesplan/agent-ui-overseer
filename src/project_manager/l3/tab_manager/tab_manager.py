import time
import uuid
from collections.abc import Callable
from pathlib import Path

from loguru import logger

from ...l0.panel_store import PanelStore
from ...l0.project_key import ProjectKey
from ...l0.record_store import RecordStore
from ...l1.pty_link import PtyLink
from ...l2.agent_kinds import AgentKinds
from ...l2.agent_tab import AgentTab

# 다시 띄울 때 앞 세션이 끝나기를 기다리는 최대 시간(초)
RESTART_WAIT = 5.0


# 열린 탭 목록. 새 탭을 띄우고, 패널을 다시 켜면 닫지 않은 탭을 되살린다
# 탭의 CLI 는 보관 프로세스에서 돈다. 되살릴 때 그 프로세스에 떠 있는 세션에는 다시 붙고, 없으면 꺼진 상태로 둔다
# 한 프로젝트 폴더에는 탭을 하나만 연다. 두 에이전트가 같은 코드와 같은 세션 이력을 함께 고치지 않게 하려는 것
class TabManager:
    # mcp: 결정 아카이브 조회 MCP 서버 실행 명령 {command, args}. 탭마다 CLI 에 붙인다
    # makers: 따로 만드는 탭 {프로젝트 키: (탭 ID, CLI 실행 인자) -> 탭}. 그 폴더의 탭은 복원할 때도 열 때도 이것으로 만든다
    # link: 보관 프로세스 연결. 탭마다 넘긴다
    # kinds: 에이전트 종류. 탭은 그 탭에서 고른 종류로, 고른 것이 없으면 기본 종류로 띄운다
    def __init__(self, store: PanelStore, captures_dir: Path, claude_args: str = '', records: RecordStore | None = None,
                 mcp: dict | None = None, makers: dict[str, Callable[[str, str], AgentTab]] | None = None,
                 link: PtyLink | None = None, *, kinds: AgentKinds):
        self.store = store
        self.kinds = kinds
        self.link = link
        self.records = records
        self.mcp = mcp
        self.makers = makers or {}
        self.captures_dir = captures_dir
        self.claude_args = claude_args
        self.tabs: dict[str, AgentTab] = {}

    # 닫지 않은 탭을 되살리고, 보관 프로세스에 떠 있는 세션에 다시 붙는다. 다시 붙은 탭 ID
    def restore(self) -> list[str]:
        for row in self.store.open_tabs():
            self.tabs[row['id']] = self._make(row['id'], row['cwd'], row['claude_args'])
        attached = self._attach_all()
        logger.info(f"탭 복원: {len(self.tabs)}개, 떠 있던 세션에 다시 붙음 {len(attached)}개")
        return attached

    def _attach_all(self) -> list[str]:
        if not self.link or not self.tabs:
            return []
        try:
            self.link.connect()
        except RuntimeError as e:
            logger.error(f"보관 프로세스에 붙지 못해 탭을 꺼진 상태로 둔다: {e}")
            return []
        attached = []
        for tab in self.tabs.values():
            try:
                if tab.attach():
                    attached.append(tab.id)
            except RuntimeError as e:
                logger.error(f"세션에 다시 붙지 못했다: tab={tab.id}, {e}")
        return attached

    # skip_permissions: 권한 확인 없이 띄운다. 탭 인자로 남아 이어서 띄울 때도 쓴다
    # launch: 프로젝트의 실행 환경 한 줄. None 이면 저장된 것을 그대로 쓴다
    # 그 폴더에 이미 열린 탭이 있으면 새로 띄우지 않고 그 탭을 돌려준다
    def open(self, cwd: str, rows: int = 40, cols: int = 120, skip_permissions: bool = False,
             launch: str | None = None) -> AgentTab:
        path = Path(cwd).expanduser()
        if not path.is_dir():
            raise ValueError(f'폴더가 없다: {cwd}')
        opened = self.find(str(path))
        if opened:
            logger.info(f"이미 열린 프로젝트: {path} → 탭 {opened.id}")
            return opened
        tab_id = uuid.uuid4().hex[:8]
        skip = self.kinds.get().launch.skip_permissions() if skip_permissions else ''
        args = ' '.join(a for a in (self.claude_args, skip) if a)
        tab = self._make(tab_id, str(path), args)
        if launch is not None:
            tab.set_launch(launch)
        self.store.add_tab(tab_id, str(path), args)
        # 띄우지 못해도 탭은 남는다. 꺼진 탭으로 보이고 이어서 띄울 수 있다
        self.tabs[tab_id] = tab
        tab.start(rows=rows, cols=cols)
        return tab

    # 꺼진 탭을 마지막 세션으로 이어서 띄운다. 기록된 세션이 없으면 새로 띄운다
    def resume(self, tab_id: str, rows: int = 40, cols: int = 120) -> AgentTab:
        tab = self.get(tab_id)
        if not tab.alive:
            tab.start(resume=True, rows=rows, cols=cols)
        return tab

    # 떠 있는 세션을 끝내고 마지막 세션으로 다시 띄운다. 바꾼 실행 환경을 바로 적용할 때 쓴다
    def restart(self, tab_id: str, rows: int = 40, cols: int = 120) -> AgentTab:
        tab = self.get(tab_id)
        tab.close()
        deadline = time.monotonic() + RESTART_WAIT
        while tab.alive and time.monotonic() < deadline:
            time.sleep(0.1)
        if tab.alive:
            raise RuntimeError('세션이 끝나지 않아 다시 띄우지 못했다')
        tab.start(resume=True, rows=rows, cols=cols)
        return tab

    def close(self, tab_id: str) -> None:
        tab = self.tabs.pop(tab_id, None)
        if tab:
            tab.close()
            self.store.close_tab(tab_id)

    # 모델 교체: 고른 모델이 다른 에이전트 종류의 것이면 그 탭의 종류도 바꾼다. 떠 있는 세션은 쉴 때 다시 띄운다
    # 모르는 종류면 KeyError, 모델 값이 아니면 ValueError
    def choose_model(self, tab_id: str, agent: str, value: str) -> AgentTab:
        tab = self.get(tab_id)
        kind = self.kinds.get(agent)
        tab.set_model(value)
        tab.set_agent(kind.name, kind.launch, kind.hooks)
        return tab

    def _make(self, tab_id: str, cwd: str, args: str) -> AgentTab:
        maker = self.makers.get(ProjectKey.of(cwd))
        if maker:
            return maker(tab_id, args)
        kind = self._kind(tab_id)
        return AgentTab(tab_id, cwd, args, self.store, self.captures_dir, self.records, self.mcp, self.link,
                        agent=kind.name, launch=kind.launch, hooks=kind.hooks)

    # 탭에서 고른 에이전트 종류. 고른 것이 없거나 이제 없는 종류면 기본 종류
    def _kind(self, tab_id: str):
        try:
            return self.kinds.get(self.store.tab_agent(tab_id))
        except KeyError:
            return self.kinds.get()

    # 그 프로젝트 폴더를 연 탭. 없으면 None
    def find(self, cwd: str) -> AgentTab | None:
        key = ProjectKey.of(cwd)
        return next((t for t in self.tabs.values() if t.project == key), None)

    def get(self, tab_id: str) -> AgentTab:
        if tab_id not in self.tabs:
            raise KeyError(tab_id)
        return self.tabs[tab_id]

    def poll(self) -> list[AgentTab]:
        return [tab for tab in self.tabs.values() if tab.poll()]

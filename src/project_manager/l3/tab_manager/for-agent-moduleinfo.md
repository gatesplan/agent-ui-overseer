---
sources:
  tab_manager.py: 3037ad13ce0f
---
# tab_manager

열린 탭 목록. 새 탭 띄우기, 패널 재시작 때 닫지 않은 탭 복원과 보관 프로세스에 떠 있는 세션에 다시 붙기, 이어서 띄우기, 닫기.
한 프로젝트 폴더에는 탭을 하나만 연다. 같은 코드와 같은 세션 이력(`.overseer/`)을 두 에이전트가 함께 고치지 않게 하려는 것.

## TabManager

### Properties
tabs: dict[str, AgentTab]

### __init__
__init__(store: PanelStore, captures_dir: Path, claude_args: str = '', records: RecordStore | None = None, mcp: dict | None = None, makers: dict | None = None, link: PtyLink | None = None, kinds: AgentKinds | None = None)
    claude_args 는 새로 여는 탭에 쓴다. 복원한 탭은 DB 에 남은 자기 인자를 쓴다.
    탭은 그 탭에서 고른 에이전트 종류(PanelStore.tab_agent)로 만든다. 고른 것이 없거나 이제 없는 종류면 기본 종류.

### Methods

restore() -> list[str]
    닫지 않은 탭을 되살린다. 보관 프로세스에 떠 있는 세션이 있는 탭은 다시 붙는다(AgentTab.attach). 다시 붙은 탭 ID 를 돌려준다.
    나머지 탭은 꺼진 상태다. 프로세스는 띄우지 않는다. 보관 프로세스가 없으면 띄우고, 붙지 못하면 모두 꺼진 상태로 둔다.
open(cwd: str, rows: int = 40, cols: int = 120, skip_permissions: bool = False) -> AgentTab
    raise ValueError    # 폴더가 없을 때
    skip_permissions 면 서버 기본 인자 뒤에 --dangerously-skip-permissions 를 붙인다. 탭 인자로 DB 에 남아 이어서 띄울 때도 쓴다.
    그 폴더에 이미 열린 탭이 있으면 띄우지 않고 그 탭을 돌려준다(화면은 그 탭으로 옮긴다).
find(cwd: str) -> AgentTab | None
    그 프로젝트 폴더(ProjectKey 가 같은 폴더)를 연 탭.
resume(tab_id: str, rows: int = 40, cols: int = 120) -> AgentTab
    raise KeyError
    꺼진 탭을 마지막 claude 세션으로 이어서 띄운다. 기록된 세션이 없으면 새로 띄운다.
close(tab_id: str) -> None
    프로세스를 끝내고 DB 에 닫은 시각을 남긴다.
choose_model(tab_id: str, agent: str, value: str) -> AgentTab
    raise KeyError      # 없는 탭이나 모르는 종류
    raise ValueError    # 모델 값이 아닐 때
    탭에 모델을 고른다. 그 모델이 다른 에이전트 종류의 것이면 탭의 종류도 바꾼다(AgentTab.set_agent).
get(tab_id: str) -> AgentTab
    raise KeyError
poll() -> list[AgentTab]
    상태가 바뀐 탭.

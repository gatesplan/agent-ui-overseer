from project_manager.l0.panel_store import PanelStore
from project_manager.l0.project_key import ProjectKey
from project_manager.l2.agent_tab import AgentTab
from project_manager.l3.tab_manager import TabManager


class SpecialTab(AgentTab):
    started = False

    def start(self, resume=False, rows=40, cols=120):
        self.started = True


# 정해 둔 폴더의 탭은 그 폴더에 맞는 방법으로 만든다. 복원할 때도, 새로 열 때도
def test_makers_build_tabs_for_their_folder(tmp_path):
    store = PanelStore(tmp_path / 'o.db')
    captures = tmp_path / 'captures'
    captures.mkdir()
    plain = tmp_path / 'plain'
    plain.mkdir()
    special = tmp_path / 'special'
    special.mkdir()
    store.add_tab('p1', str(plain), '')

    def maker(tab_id, args):
        return SpecialTab(tab_id, str(special), args, store, captures)

    tabs = TabManager(store, captures, '--x', makers={ProjectKey.of(str(special)): maker})
    tabs.restore()
    assert type(tabs.get('p1')) is AgentTab

    tab = tabs.open(str(special))
    assert isinstance(tab, SpecialTab) and tab.started
    assert tab.claude_args == '--x'
    assert tabs.find(str(special)) is tab

    again = TabManager(store, captures, '--x', makers={ProjectKey.of(str(special)): maker})
    again.restore()
    assert isinstance(again.get(tab.id), SpecialTab)


class FakeTerm:
    alive = True

    def __init__(self, meta):
        self.meta = meta
        self.listeners = None


class FakeLink:
    def __init__(self, live):
        self.live = live
        self.connected = False

    def connect(self):
        self.connected = True

    def attach(self, tab_id, listeners=None):
        meta = self.live.get(tab_id)
        if meta is None:
            return None
        term = FakeTerm(meta)
        term.listeners = listeners
        return term


# 패널을 다시 켜면 보관 프로세스에 떠 있는 세션에는 다시 붙고, 맡겨 둔 상태(시작 위치, 띄운 설정, 확인한 알림)를 돌려받는다
# 떠 있지 않은 탭은 꺼진 채로 남는다
def test_restore_reattaches_live_sessions_with_kept_state(tmp_path):
    store = PanelStore(tmp_path / 'o.db')
    captures = tmp_path / 'captures'
    captures.mkdir()
    for name in ('a', 'b'):
        (tmp_path / name).mkdir()
        store.add_tab(name, str(tmp_path / name), '')
    # 시작 기록이 시작 위치 뒤에 있어 시작 중이 아니다
    (captures / 'a.jsonl').write_text('{"event": "prompt"}\n{"event": "session_start", "session_id": "s"}\n', encoding='utf-8')
    link = FakeLink({'a': {'start_seq': 1, 'applied': {'model': 'opus', 'effort': ''}, 'ack_seq': 5}})
    tabs = TabManager(store, captures, link=link)
    assert tabs.restore() == ['a']
    a, b = tabs.get('a'), tabs.get('b')
    assert a.alive and not b.alive
    assert a.pty.listeners is a.listeners
    assert (a._start_seq, a._applied, a._ack_seq) == (1, {'model': 'opus', 'effort': ''}, 5)
    # 다시 붙은 탭은 쉬고 있어도 띄운 설정과 고른 설정이 같으면 다시 띄우지 않는다. 다시 띄우라는 요청을 받으면 쉴 때 띄운다
    a.model = 'opus'
    assert not a.stale()
    assert a.request_relaunch() and a.stale()
    assert not b.request_relaunch()

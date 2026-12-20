from project_manager.l0.panel_store import PanelStore


def test_tabs_messages_and_drafts(tmp_path):
    store = PanelStore(tmp_path / 'o.db')
    store.add_tab('t1', 'C:/p', '--x')
    store.add_tab('t2', 'C:/q')
    store.close_tab('t2')
    assert [t['id'] for t in store.open_tabs()] == ['t1']
    assert [t['id'] for t in store.tabs()] == ['t1', 't2']

    first = store.add_message('t1', '첫 메시지')
    second = store.add_message('t1', '둘째')
    assert second > first
    assert store.last_message('t1')['text'] == '둘째'
    assert store.last_message('t2') is None

    assert store.draft('t1') == {}
    store.save_draft('t1', {'extra': '가'})
    store.save_draft('t1', {'extra': '나'})
    assert store.draft('t1') == {'extra': '나'}


# 탭에서 고른 모델은 그 탭에 남는다. None 이면 고른 것을 지운다(전역 기본 모델로 뜬다)
def test_tab_model_is_kept_per_tab(tmp_path):
    store = PanelStore(tmp_path / 'o.db')
    store.add_tab('t1', 'C:/p')
    assert store.tab_model('t1') is None
    store.set_tab_model('t1', 'fable')
    store.set_tab_model('t1', 'opus')
    assert PanelStore(tmp_path / 'o.db').tab_model('t1') == 'opus'
    assert store.tab_model('t2') is None
    store.set_tab_model('t1', None)
    assert store.tab_model('t1') is None

import asyncio

from project_manager.l0.work_ledger import WorkLedger
from project_manager.l1.work_view import WorkView
from project_manager.l2.chief_mcp import ChiefMcp


def tools(tmp_path, chief='design'):
    w = WorkLedger(tmp_path / 'work')
    (tmp_path / 'root' / 'shop').mkdir(parents=True)
    return ChiefMcp(w, WorkView(w), chief, tmp_path / 'root'), w


def test_tool_names(tmp_path):
    mcp, _ = tools(tmp_path)
    names = {t.name for t in asyncio.run(mcp.server.list_tools())}
    assert names == {'jobs', 'job_view', 'task_open', 'task_send', 'task_close', 'tasks', 'task_view', 'report', 'project_activity'}


# 프로젝트는 작업 폴더 기준 이름이나 경로로 받는다. 다른 치프의 작업에는 태스크를 열지도 보고하지도 못한다
def test_task_and_report_flow(tmp_path):
    mcp, w = tools(tmp_path)
    w.assign('design', '목업')
    w.assign('other', '남의 일')
    assert mcp.task_open('J-1', 'nope', '고친다').startswith('실패: 프로젝트 폴더가 없다')
    assert mcp.task_open('J-2', 'shop', '고친다').startswith('실패:')
    opened = mcp.task_open('J-1', 'shop', '버튼을 고친다')
    assert opened.startswith('열었다: T-1') and w.task('T-1')['project'] == str((tmp_path / 'root' / 'shop').resolve())
    assert mcp.task_open('J-1', str(tmp_path / 'root' / 'shop'), '둘째').startswith('열었다: T-2')
    assert mcp.task_send('T-1', '색도').startswith('보냈다')
    assert mcp.task_close('T-2').startswith('닫았다')
    assert mcp.task_send('T-2', '또').startswith('실패:')
    assert 'J-2' not in mcp.jobs() and 'J-1' in mcp.jobs()
    assert mcp.report('J-1', 'done', '그렸다').startswith('보고했다: J-1 [보고함]')
    assert mcp.report('J-2', 'done', '남의 것').startswith('실패:')
    assert mcp.report('J-1', 'finished', 'x').startswith('실패:')
    assert w.pending('director')[0]['text'] == '그렸다'

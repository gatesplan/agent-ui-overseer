from project_manager.l0.tab_activity import TabActivity
from project_manager.l0.work_ledger import WorkLedger
from project_manager.l1.work_view import WorkView


def setup(tmp_path):
    w = WorkLedger(tmp_path / 'work')
    w.assign('design', '목업을 그린다')
    w.open_task('design', 'J-1', str(tmp_path / 'shop'), '버튼 목업')
    return w


# 작업 한 줄과 자세히 보기. 다른 치프에게는 없는 작업으로 보인다
def test_job_text(tmp_path):
    w = setup(tmp_path)
    v = WorkView(w)
    w.report('J-1', 'design', 'done', '그렸다')
    assert v.jobs_text() == 'J-1 [보고함] design · 목업을 그린다 · 보고(끝남): 그렸다'
    text = v.job_text('J-1')
    assert '## 지시\n목업을 그린다' in text and '## 보고: 끝남' in text and 'T-1 [진행 중] shop · J-1 · 버튼 목업' in text
    assert v.job_text('J-1', chief='other').startswith('실패:')
    assert v.task_text('T-1', chief='design').startswith('T-1 [진행 중]')
    assert v.tasks_text(job='J-9') == '태스크가 없다'


# 프로젝트마다 사용자 탭이 일하는 중인지와 떠 있는 태스크. 대소문자와 구분자가 달라도 같은 폴더로 본다
def test_projects_text(tmp_path):
    w = setup(tmp_path)
    tabs = TabActivity(tmp_path / 'work')
    tabs.write([{'id': 't1', 'project': 'shop', 'cwd': str(tmp_path / 'SHOP'), 'status': 'working', 'pid': None},
                {'id': 't2', 'project': 'blog', 'cwd': str(tmp_path / 'blog'), 'status': 'waiting', 'pid': None}])
    text = WorkView(w, tabs).projects_text()
    assert '- shop: 사용자 탭이 일하는 중 · 태스크 T-1(design)' in text
    assert '- blog: 사용자 탭 열려 있음(쉬는 중)' in text
    assert WorkView(WorkLedger(tmp_path / 'none')).projects_text() == '열린 탭도 떠 있는 태스크도 없다'

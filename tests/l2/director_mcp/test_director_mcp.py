import asyncio

from project_manager.l0.director_record import DirectorRecord
from project_manager.l1.reaction_stats import ReactionStats
from project_manager.l2.director_mcp import DirectorMcp


def tools(tmp_path):
    record = DirectorRecord(tmp_path / 'director', ('low', 'medium', 'high', 'xhigh', 'max'))
    return DirectorMcp(record, ReactionStats(record, lambda: [])), record


# 디렉터 세션에 내놓는 도구 이름
def test_tool_names(tmp_path):
    mcp, _ = tools(tmp_path)
    names = {t.name for t in asyncio.run(mcp.server.list_tools())}
    assert names == {'experience_add', 'experience_search', 'experience_view', 'experience_edit', 'experience_remove',
                     'memory_view', 'memory_add', 'memory_edit', 'memory_remove', 'reactions', 'chief_create', 'chief_edit', 'chiefs'}


# 경험: 남기고, 찾고, 보고, 고치고, 지운다. 잘못된 값은 실패 글로 돌려준다
def test_experience_tools(tmp_path):
    mcp, record = tools(tmp_path)
    assert mcp.experience_add('분수 표기를 정한다', 'math-engine', '가분수로 고쳤다', 'neg', '되돌리라고 했다').startswith('남김: E-1')
    assert mcp.experience_add('그림 시간을 잰다', 'fishmathpics', '6분').startswith('남김: E-2')
    assert mcp.experience_add('', 'x', 'y').startswith('실패:')
    found = mcp.experience_search('분수')
    assert 'E-1' in found and 'E-2' not in found and '부정 반응' in found
    assert '찾은 경험이 없다' in mcp.experience_search('없는말')
    view = mcp.experience_view('E-1')
    assert '분수 표기를 정한다' in view and 'math-engine' in view and '되돌리라고 했다' in view
    assert mcp.experience_view('E-9').startswith('실패:')
    assert mcp.experience_edit('E-2', reaction='pos', reaction_text='빠르다고 했다').startswith('고침: E-2')
    assert record.experience('E-2')['reaction'] == {'kind': 'pos', 'text': '빠르다고 했다'}
    assert mcp.experience_edit('E-2', reaction='great').startswith('실패:')
    assert mcp.experience_remove('E-1').startswith('지움: E-1')
    assert mcp.experience_remove('E-1').startswith('실패:')


# 기억: 보고, 더하고, 고치고, 지운다
def test_memory_tools(tmp_path):
    mcp, record = tools(tmp_path)
    assert '아직 없다' in mcp.memory_view()
    assert mcp.memory_add('value', '확인된 결과를 앞세운다').startswith('더함: M-1')
    assert mcp.memory_add('rule', '항상 테스트').startswith('실패:')
    assert mcp.memory_edit('M-1', line='빨리보다 확인된 결과를 앞세운다').startswith('고침: M-1')
    assert 'M-1 [추구하는 가치] 빨리보다 확인된 결과를 앞세운다' in mcp.memory_view()
    assert mcp.memory_remove('M-1').startswith('지움: M-1')
    assert record.memory() == []


# 반응 통계와 치프 조직
def test_reactions_and_chiefs(tmp_path):
    mcp, record = tools(tmp_path)
    record.add_experience('x', '화면', '끝', 'pos')
    assert '긍정 반응 1건' in mcp.reactions()
    assert '아직 없다' in mcp.chiefs()
    assert mcp.chief_create('화면', '패널 화면의 배치', 'sonnet', 'medium').startswith('만듦: 화면')
    assert mcp.chief_create('화면', '다른 일', 'opus', 'high').startswith('실패:')
    assert mcp.chief_create('UI/UX', '화면', 'opus', 'high').startswith('실패:')
    assert mcp.chief_create('빈 일', '', 'opus', 'high').startswith('실패:')
    assert '화면 (sonnet, medium): 패널 화면의 배치' in mcp.chiefs()
    assert mcp.chief_edit('화면', '패널 화면의 배치와 스타일') == '고침: 화면 (sonnet, medium): 패널 화면의 배치와 스타일'
    assert mcp.chief_edit('없는 치프', '맡은 일').startswith('실패:')
    assert mcp.chief_edit('화면', '두 줄\n맡은 일').startswith('실패:')
    assert '화면 (sonnet, medium): 패널 화면의 배치와 스타일' in mcp.chiefs()


# 작업 기록을 받으면 치프에게 일을 맡기는 도구가 더해진다. 없는 치프에게는 맡기지 않는다
def test_work_tools(tmp_path):
    from project_manager.l0.work_ledger import WorkLedger
    record = DirectorRecord(tmp_path / 'director', ('low', 'medium', 'high', 'xhigh', 'max'))
    record.add_chief('design', '화면 설계', 'default', '')
    work = WorkLedger(tmp_path / 'work')
    mcp = DirectorMcp(record, ReactionStats(record, lambda: []), work)
    names = {t.name for t in asyncio.run(mcp.server.list_tools())}
    assert {'chief_assign', 'job_follow', 'jobs', 'job_view', 'project_activity'} <= names
    assert mcp.chief_assign('nobody', '일').startswith('실패: 없는 치프다')
    assert mcp.chief_assign('design', '목업을 그린다').startswith('맡겼다: J-1 [진행 중] design')
    assert work.pending('chief:design')[0]['text'] == '목업을 그린다'
    assert mcp.job_follow('J-1', '파란색').startswith('보냈다')
    assert mcp.job_follow('J-9', '파란색').startswith('실패:')
    assert 'J-1' in mcp.jobs() and mcp.jobs(status='reported') == '작업이 없다'
    assert '## 이어서 한 지시' in mcp.job_view('J-1')

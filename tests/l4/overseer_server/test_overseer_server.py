import asyncio
import dataclasses
import json
import os
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from project_manager.l4.overseer_server import OverseerServer

ROW = {'kind': 'weekly_all', 'label': '주간 전체', 'percent': 76.0, 'resets_at': None, 'severity': 'warning'}


# 정해 둔 결과를 차례로 내는 가짜 계정 조회(사용량, 모델 목록). 부른 횟수를 센다
class FakePlan:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def usage(self, env=None):
        self.calls += 1
        return self.results.pop(0)

    models = usage


class FakeTab:
    def __init__(self, tab_id, answers):
        self.id = tab_id
        self.answers = answers
        self.agent = 'claude'


def server_with(tmp_path, plan):
    server = OverseerServer(tmp_path)
    kind = server.kinds.get()
    # 다른 종류는 빼서 시험이 진짜 CLI 를 띄우지 않게 한다
    server.kinds._kinds = {kind.name: dataclasses.replace(kind, account=plan)}
    sent = []

    async def broadcast(message):
        sent.append(message)

    async def announce(tab):
        pass

    server._broadcast = broadcast
    server._announce = announce
    return server, sent


# 받기 전에 온 요청은 그 받기로 채운다. 받는 중에 온 요청은 끝난 뒤 한 번만 더 받는다
# 실패하면 지난 막대를 남기고 실패만 표시한다
def test_usage_requests_coalesce_and_failure_keeps_last_rows(tmp_path):
    plan = FakePlan({'status': 'ok', 'limits': [ROW], 'at': 't1', 'message': ''},
                    {'status': 'error', 'limits': [], 'at': 't2', 'message': '시간 초과'})
    server, sent = server_with(tmp_path, plan)

    async def scenario():
        server._check_usage()
        server._check_usage()
        # 받기 작업이 CLI 를 띄우고 기다리는 중
        await asyncio.sleep(0)
        server._check_usage()
        server._check_usage()
        await server._usage_task

    asyncio.run(scenario())
    assert plan.calls == 2
    assert [m['type'] for m in sent] == ['usage', 'usage']
    assert server.usage['claude'] == {'status': 'error', 'limits': [ROW], 'at': 't1', 'message': '시간 초과'}


# 응답 수가 는 탭이 있을 때만 다시 받는다. 입력만 붙은 알림이나 처음 보는 빈 탭에는 받지 않는다
def test_usage_is_fetched_after_an_answer_ends(tmp_path):
    plan = FakePlan(*[{'status': 'ok', 'limits': [ROW], 'at': 't', 'message': ''}] * 3)
    server, sent = server_with(tmp_path, plan)
    server._answers = {'a': 2}
    changed = []
    server.tabs.poll = lambda: changed

    async def tick(*tabs):
        changed[:] = tabs
        await server._poll_once()
        if server._usage_task:
            await server._usage_task

    asyncio.run(tick(FakeTab('a', 2), FakeTab('new', 0)))
    assert plan.calls == 0
    asyncio.run(tick(FakeTab('a', 3)))
    assert plan.calls == 1
    asyncio.run(tick(FakeTab('a', 3)))
    assert plan.calls == 1


class SpecTab:
    def __init__(self, cwd):
        self.id = 't1'
        self.cwd = str(cwd)


def spec_server(tmp_path):
    project = tmp_path / 'shop'
    project.mkdir()
    server = OverseerServer(tmp_path / 'data')
    tab = SpecTab(project)
    server._tab = lambda request: tab
    return server, project


async def resolve(server, path):
    request = make_mocked_request('GET', path, app=server.app)
    match = await server.app.router.resolve(request)
    request._match_info = match
    return match, request


# 스펙 패널은 탭 프로젝트의 spec.json 을 받는다. 그 뒤 파일이 바뀌거나 지워지면 바뀐 것만 알림으로 간다
def test_spec_route_and_changes_after_first_read(tmp_path):
    server, project = spec_server(tmp_path)
    (project / 'spec.json').write_text(json.dumps({'title': '가게'}, ensure_ascii=False), encoding='utf-8')

    async def scenario():
        match, request = await resolve(server, '/api/tabs/t1/spec')
        body = json.loads((await match.handler(request)).text)
        assert body == {'cwd': str(project), 'spec': {'status': 'ok', 'spec': {'title': '가게'}}}
        assert server._spec_changes([str(project)]) == []
        (project / 'spec.json').write_text(json.dumps({'title': '가게 2호점'}, ensure_ascii=False), encoding='utf-8')
        os.utime(project / 'spec.json', ns=(1, 1))
        assert server._spec_changes([str(project)]) == [(str(project), {'status': 'ok', 'spec': {'title': '가게 2호점'}})]
        assert server._spec_changes([str(project)]) == []
        (project / 'spec.json').unlink()
        assert server._spec_changes([str(project)]) == [(str(project), {'status': 'none'})]
        # 탭이 닫힌 프로젝트는 그만 본다
        assert server._spec_changes([]) == []
        assert server.specs == {}

    asyncio.run(scenario())


# 신경망 패널은 탭 프로젝트의 nnview/ 를 받는다. 그 뒤 도면이 생기거나 바뀌거나 지워지면 알림으로 간다
def test_nets_route_and_changes_after_first_read(tmp_path):
    server, project = spec_server(tmp_path)
    net = {'v': 1, 'name': '망', 'root': '', 'groups': {}, 'nodes': [], 'edges': []}

    async def scenario():
        match, request = await resolve(server, '/api/tabs/t1/nets')
        body = json.loads((await match.handler(request)).text)
        assert body['cwd'] == str(project) and body['nets'] == {'status': 'none'}
        assert body['recorder'].endswith('nn_record.py')
        assert server._net_changes([str(project)]) == []
        (project / 'nnview').mkdir()
        (project / 'nnview' / 'a.json').write_text(json.dumps(net, ensure_ascii=False), encoding='utf-8')
        assert server._net_changes([str(project)]) == [(str(project), {'status': 'ok', 'diagrams': [{'file': 'a.json', 'diagram': net}]})]
        assert server._net_changes([str(project)]) == []
        (project / 'nnview' / 'a.json').unlink()
        assert server._net_changes([str(project)]) == [(str(project), {'status': 'none'})]

    asyncio.run(scenario())


# 스펙 패널에서 사용자가 고치거나 더한 것은 spec.json 에 쓰고 바뀐 스펙을 돌려준다. 안 되면 까닭을 409 로 알린다
def test_spec_write_route_edits_and_adds(tmp_path):
    server, project = spec_server(tmp_path)
    (project / 'spec.json').write_text(json.dumps({'title': '가게', 'components': [{'name': '장바구니'}]}, ensure_ascii=False), encoding='utf-8')

    async def post(body):
        request = make_mocked_request('POST', '/api/tabs/t1/spec', app=server.app)
        match = await server.app.router.resolve(request)
        request._match_info = match

        async def read_json():
            return body
        request.json = read_json
        response = await match.handler(request)
        return response.status, json.loads(response.text)

    async def scenario():
        status, body = await post({'op': 'add', 'path': ['components', 0], 'expect': '장바구니', 'kind': 'do', 'text': '상품을 담는다'})
        assert status == 200
        assert body['path'] == ['components', 0, 'does', 0]
        assert body['spec'] == {'status': 'ok', 'spec': {'title': '가게', 'components': [{'name': '장바구니', 'does': ['상품을 담는다']}]}}
        status, body = await post({'op': 'edit', 'changes': [{'path': ['components', 0, 'name'], 'old': '장바구니', 'new': '카트'}]})
        assert status == 200 and body['spec']['spec']['components'][0]['name'] == '카트'
        assert json.loads((project / 'spec.json').read_text(encoding='utf-8'))['components'][0]['name'] == '카트'
        status, body = await post({'op': 'edit', 'changes': [{'path': ['components', 0, 'name'], 'old': '장바구니', 'new': '바구니'}]})
        assert status == 409 and '바뀌었다' in body['error']
        status, body = await post({'op': 'remove', 'path': ['components', 0, 'does', 0], 'expect': '상품을 담는다'})
        assert status == 200 and body['spec']['spec'] == {'title': '가게', 'components': [{'name': '카트'}]}
        # 실행취소로 지운 개체를 되살릴 때는 순번(at)에 끼운다
        await post({'op': 'add', 'path': ['components', 0], 'expect': '카트', 'kind': 'do', 'text': '수량을 합친다'})
        status, body = await post({'op': 'add', 'path': ['components', 0], 'expect': '카트', 'kind': 'do', 'text': '상품을 담는다', 'at': 0})
        assert status == 200 and body['path'] == ['components', 0, 'does', 0]
        assert body['spec']['spec']['components'][0]['does'] == ['상품을 담는다', '수량을 합친다']
        # 끌어서 다른 개체 아래로 옮긴다. 기능을 기능 위에 놓으면 이어서 기능이 된다
        status, body = await post({'op': 'move', 'path': ['components', 0, 'does', 1], 'expect': '수량을 합친다',
                                   'to': ['components', 0, 'does', 0], 'toExpect': '상품을 담는다'})
        assert status == 200 and body['path'] == ['components', 0, 'does', 0, 'then', 0]
        assert body['spec']['spec']['components'][0]['does'] == [{'text': '상품을 담는다', 'then': ['수량을 합친다']}]
        status, body = await post({'op': 'move', 'path': ['components', 0], 'expect': '카트', 'to': ['components', 0, 'does', 0], 'toExpect': '상품을 담는다'})
        assert status == 409
        status, body = await post({'op': 'rename'})
        assert status == 400

    asyncio.run(scenario())


# 목업 라벨의 프로젝트 안 파일은 경로째 내준다. 상대 경로로 읽는 css 도 같은 자리에서 풀린다
def test_file_route_serves_project_files_only(tmp_path):
    server, project = spec_server(tmp_path)
    (project / 'web').mkdir()
    (project / 'web' / 'mock.html').write_text('<link rel="stylesheet" href="style.css">', encoding='utf-8')
    (project / '.env').write_text('KEY=1', encoding='utf-8')

    async def scenario():
        match, request = await resolve(server, '/api/tabs/t1/files/web/mock.html')
        response = await match.handler(request)
        assert Path(response._path) == (project / 'web' / 'mock.html').resolve()
        match, request = await resolve(server, '/api/tabs/t1/files/.env')
        with pytest.raises(web.HTTPNotFound):
            await match.handler(request)

    asyncio.run(scenario())


MODEL = {'value': 'fable', 'resolvedModel': 'claude-fable-5-2', 'displayName': 'Fable 5.2', 'description': ''}


# 모델 목록은 받는 대로 알린다. 받지 못하면 지난 목록을 남기고 실패만 표시한다
def test_models_fetch_announces_and_failure_keeps_last_list(tmp_path):
    catalog = FakePlan({'status': 'ok', 'models': [MODEL], 'at': 't1', 'message': ''},
                       {'status': 'error', 'models': [], 'at': 't2', 'message': '시간 초과'})
    server, sent = server_with(tmp_path, catalog)

    async def scenario():
        server._check_models()
        # 받는 중에 온 요청은 더 띄우지 않는다
        server._check_models()
        await server._models_task
        server._check_models()
        await server._models_task

    asyncio.run(scenario())
    assert catalog.calls == 2
    assert [m['type'] for m in sent] == ['models', 'models']
    assert server.models['claude'] == {'status': 'error', 'models': [MODEL], 'at': 't1', 'message': '시간 초과'}


class ModelTab:
    id = 't1'
    agent = 'claude'

    def __init__(self, error=None):
        self.error = error
        self.values = []

    def set_model(self, value):
        if self.error:
            raise self.error
        self.values.append(value)


# 모델 교체는 CLI 가 알려 준 목록의 값만 탭에 넘긴다. 탭이 받지 않는 값이면 400
# 다른 에이전트 종류의 모델이면 그 종류의 목록에서 찾고 종류와 함께 넘긴다
def test_model_route_passes_only_listed_values(tmp_path):
    server, sent = server_with(tmp_path, FakePlan())
    server.models['claude'] = {'status': 'ok', 'models': [MODEL]}
    server.models['agy'] = {'status': 'ok', 'models': [{**MODEL, 'value': 'gemini-4-neon-high'}]}
    tab = ModelTab()
    server._tab = lambda request: tab
    chosen = []

    def choose(tab_id, agent, value):
        tab.set_model(value)
        chosen.append((tab_id, agent, value))
    server.tabs.choose_model = choose

    async def post(value, agent=None):
        request = make_mocked_request('POST', '/api/tabs/t1/model', app=server.app)
        match = await server.app.router.resolve(request)
        request._match_info = match

        async def read_json():
            return {'value': value, **({'agent': agent} if agent else {})}
        request.json = read_json
        response = await match.handler(request)
        return response.status, json.loads(response.text)

    async def scenario():
        assert (await post('fable'))[0] == 200
        status, body = await post('opus')
        assert status == 400 and '목록에 없는' in body['error']
        assert (await post('gemini-4-neon-high'))[0] == 400
        assert (await post('gemini-4-neon-high', 'agy'))[0] == 200
        tab.error = ValueError('모델 값이 아니다')
        assert (await post('fable'))[0] == 400

    asyncio.run(scenario())
    assert tab.values == ['fable', 'gemini-4-neon-high']
    assert chosen == [('t1', 'claude', 'fable'), ('t1', 'agy', 'gemini-4-neon-high')]


# 결정에 딸린 코멘트는 화면이 쓰는 칸만 남긴다. 글이 빈 코멘트와 코멘트 없는 결정은 뺀다
def test_comments_keep_known_fields_only():
    rows = [
        {'id': '1S-1-1', 'action': 'comment', 'note': '', 'comments': [
            {'n': 2, 'start': 4, 'end': 9, 'quote': '새 값', 'before': '가격은 ', 'after': '', 'text': '왜?', 'extra': 'x'},
            {'n': 3, 'start': 1, 'end': 2, 'quote': '가', 'text': '  '}, 'junk']},
        {'id': '1S-1-2', 'action': 'approve', 'note': ''},
        {'id': '1S-1-3', 'action': 'hold', 'note': '', 'comments': []},
    ]
    assert OverseerServer._comments(rows) == {
        '1S-1-1': [{'n': 2, 'start': 4, 'end': 9, 'quote': '새 값', 'before': '가격은 ', 'after': '', 'text': '왜?'}]}


# 디렉터 기록: 화면이 그릴 것을 내주고, 모델과 에포트는 CLI 가 알려 준 값만 받는다
def test_director_routes(tmp_path):
    server, sent = server_with(tmp_path, FakePlan())
    server.models['claude'] = {'status': 'ok', 'models': [
        {'value': 'opus', 'resolvedModel': 'claude-opus-5-5', 'displayName': 'Opus 5.5', 'description': '', 'efforts': ['low', 'high', 'max']},
        {'value': 'haiku-4-5', 'resolvedModel': 'claude-haiku-4-5', 'displayName': 'Haiku 4.5', 'description': '', 'efforts': []},
    ]}
    server.director.add_memory('pos', '좋게 본다')

    async def call(method, path, body=None):
        request = make_mocked_request(method, path, app=server.app)
        match = await server.app.router.resolve(request)
        request._match_info = match

        async def read_json():
            return body
        request.json = read_json
        response = await match.handler(request)
        return response.status, json.loads(response.text)

    async def scenario():
        status, body = await call('GET', '/api/director')
        assert status == 200 and body['memory'][0]['line'] == '좋게 본다'
        assert body['settings'] == {'model': 'default', 'effort': ''} and len(body['goals']) == 2
        assert (await call('PUT', '/api/director/settings', {'model': 'opus', 'effort': 'max'})) == (200, {'model': 'opus', 'effort': 'max'})
        status, body = await call('PUT', '/api/director/settings', {'model': 'fable'})
        assert status == 400 and '목록에 없는' in body['error']
        status, body = await call('PUT', '/api/director/settings', {'model': 'opus', 'effort': 'xhigh'})
        assert status == 400 and 'xhigh' in body['error']
        # 에포트를 고르지 않는 모델로 바꿔도 고른 에포트는 남겨 둔다. 고르는 모델로 되돌리면 다시 쓴다
        assert (await call('PUT', '/api/director/settings', {'model': 'haiku-4-5'})) == (200, {'model': 'haiku-4-5', 'effort': 'max'})
        assert (await call('PUT', '/api/director/settings', {'prompt': '너는 꼼꼼한 디렉터다'}))[0] == 400

    asyncio.run(scenario())
    assert server.director.settings() == {'model': 'haiku-4-5', 'effort': 'max'}


# 디렉터 기록이 바뀌면(디렉터 세션이 도구로 쓴 것 포함) 한 번만 알린다
def test_director_changes_are_noticed_once(tmp_path):
    server, sent = server_with(tmp_path, FakePlan())
    assert server._director_changed() is False
    server.director.add_experience('그림 시간을 잰다', '화면', '6분')
    assert server._director_changed() is True
    assert server._director_changed() is False


# 디렉터 세션과 함께 띄운 서버는 디렉터 폴더에 디렉터 탭 하나를 띄운다. 다시 불러도 하나뿐이고, 꺼져 있으면 이어서 띄운다
# 디렉터 탭이 받는 설정은 고른 모델이 받는 에포트만 남긴다
def test_director_session_runs_in_the_director_folder(tmp_path, monkeypatch):
    from project_manager.l2.agent_tab import AgentTab
    from project_manager.l3.director_tab import DirectorTab
    started = []
    monkeypatch.setattr(AgentTab, 'start', lambda self, resume=False, rows=40, cols=120: started.append((self.id, resume)))
    server = OverseerServer(tmp_path, director_session=True)
    server._run_director()
    tab = server.tabs.find(str(tmp_path / 'director'))
    assert isinstance(tab, DirectorTab) and started == [(tab.id, False)]
    assert tab.state()['director'] is True
    server._run_director()
    assert started[-1] == (tab.id, True) and len(server.tabs.tabs) == 1

    server.models['claude'] = {'status': 'ok', 'models': [
        {'value': 'opus', 'efforts': ['low', 'high']}, {'value': 'haiku', 'efforts': []}]}
    server.director.set_settings(model='opus', effort='high')
    assert tab.settings() == {'model': 'opus', 'effort': 'high'}
    server.director.set_settings(model='haiku')
    assert tab.settings() == {'model': 'haiku', 'effort': ''}
    # 모델 목록을 아직 받지 못했으면 고른 그대로
    server.models.clear()
    assert tab.settings() == {'model': 'haiku', 'effort': 'high'}


class StaleTab:
    def __init__(self, tab_id, stale):
        self.id = tab_id
        self._stale = stale
        self.pty = type('Pty', (), {'rows': 30, 'cols': 100})()

    def stale(self):
        return self._stale


# 띄울 설정(고른 모델 등)과 다르게 떠 있는 탭만 쉴 때 이어서 다시 띄우고 알린다
def test_stale_tabs_are_relaunched(tmp_path):
    server, sent = server_with(tmp_path, FakePlan())
    tabs = {'a': StaleTab('a', True), 'b': StaleTab('b', False)}
    server.tabs.tabs = tabs
    restarted, announced = [], []
    server.tabs.restart = lambda tab_id, rows=40, cols=120: restarted.append((tab_id, rows, cols))

    async def announce(tab):
        announced.append(tab.id)
    server._announce = announce
    asyncio.run(server._relaunch_stale())
    assert restarted == [('a', 30, 100)] and announced == ['a']


# 쉬는 시간 정리: 디렉터 탭에 쉴 때인지 묻고, 정리 지시를 넣었거나 맥락을 비웠으면 알린다. 다른 탭에는 묻지 않는다
def test_director_rest_is_checked_and_announced(tmp_path, monkeypatch):
    from project_manager.l3.director_tab import DirectorTab
    server, sent = server_with(tmp_path, FakePlan())
    director = server._director_tab('d', '')
    answers = ['review', None, 'clear']
    asked = []

    async def rest(self):
        asked.append(self.id)
        return answers[len(asked) - 1]
    monkeypatch.setattr(DirectorTab, 'rest', rest)
    server.tabs.tabs = {'d': director, 'x': StaleTab('x', False)}
    announced = []

    async def announce(tab):
        announced.append(tab.id)
    server._announce = announce
    for _ in answers:
        asyncio.run(server._rest_director())
    assert asked == ['d', 'd', 'd'] and announced == ['d', 'd']
    assert director.record is server.director


# 작업 경로: 치프별 상태와 작업, 세션 진행, 전체 재시작을 기다리는 동안의 멈춤. 치프는 정한 작업 폴더에서 돈다
def test_work_routes(tmp_path):
    root = tmp_path / 'D-Projects'
    root.mkdir()
    server = OverseerServer(tmp_path / 'data', work_root=str(root))
    sent = []

    async def broadcast(message):
        sent.append(message)
    server._broadcast = broadcast
    assert server.dispatcher.root == root
    server.director.add_chief('design', '화면 설계', 'default', '')
    server.work.assign('design', '목업을 그린다')

    async def call(method, path, body=None):
        request = make_mocked_request(method, path, app=server.app)
        match = await server.app.router.resolve(request)
        request._match_info = match

        async def read_json():
            return body
        request.json = read_json
        response = await match.handler(request)
        return response.status, json.loads(response.text)

    async def scenario():
        status, body = await call('GET', '/api/work')
        assert status == 200 and body['hold'] is False and body['busy'] is False and body['root'] == str(root)
        [chief] = body['chiefs']
        assert chief['name'] == 'design' and chief['job'] == 'J-1' and chief['doing'] == '목업을 그린다' and chief['status'] == 'waiting'
        assert body['jobs'][0]['id'] == 'J-1'
        assert (await call('GET', '/api/work/log?key=chief:design')) == (200, {'key': 'chief:design', 'entries': []})
        assert (await call('GET', '/api/work/log?key=tab:x'))[0] == 400
        assert (await call('POST', '/api/work/hold', {'hold': True})) == (200, {'hold': True, 'busy': False})
        assert server.dispatcher.hold and sent[-1] == {'type': 'work'}
        assert (await call('POST', '/api/work/relaunch', {}))[1] == {'ok': True}

    asyncio.run(scenario())

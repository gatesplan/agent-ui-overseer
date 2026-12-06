import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from aiohttp import WSMsgType, web
from loguru import logger

from ...l0.conda_envs import CondaEnvs
from ...l0.install_layout import InstallLayout
from ...l0.launch_env import LaunchEnv
from ...l0.model_catalog import ModelCatalog
from ...l0.module_map import ModuleMap
from ...l0.panel_store import PanelStore
from ...l0.plan_usage import PlanUsage
from ...l0.project_finder import ProjectFinder
from ...l0.project_key import ProjectKey
from ...l0.project_spec import ProjectSpec
from ...l0.record_store import RecordStore
from ...l1.map_watcher import MapWatcher
from ...l2.agent_tab import AgentTab
from ...l3.tab_manager import TabManager

# 화면, 규약, MCP 스크립트가 있는 곳. 저장소에서 돌 때와 설치한 패키지로 돌 때가 다르다
LAYOUT = InstallLayout()
POLL_INTERVAL = 0.4
# 모듈 지도의 소스 변경을 살피는 간격
MAP_INTERVAL = 1.0


# 패널 서버. 화면 파일(web/), API, 상태 알림과 터미널 WebSocket 을 한 포트에서 맡는다
class OverseerServer:
    # project_roots: 새 세션 창에 보일 프로젝트 루트들. 없으면 드라이브마다 루트의 Projects 폴더
    def __init__(self, data_dir: Path, claude_args: str = '', project_roots: list[str] | None = None):
        self.store = PanelStore(data_dir / 'overseer.db')
        self.records = RecordStore()
        # 결정 아카이브 조회 MCP 서버. 이 서버와 같은 파이썬으로 띄운다
        mcp = {'command': sys.executable, 'args': [str(LAYOUT.mcp_script)]}
        self.tabs = TabManager(self.store, data_dir / 'captures', claude_args, self.records, mcp)
        self.finder = ProjectFinder(roots=project_roots)
        # 모듈 패널의 지도. 화면이 연 프로젝트만 지켜본다
        self.maps = MapWatcher(ModuleMap())
        # 스펙 패널이 한 번이라도 받은 프로젝트의 spec.json 서명: {프로젝트 키: {cwd, sig}}. 바뀌면 알린다
        self.specs: dict[str, dict] = {}
        # 탭 아래 사용량 막대. 계정 단위라 에이전트 종류마다 하나: {'claude': PlanUsage.fetch 결과}
        self.plan = PlanUsage(env=AgentTab.child_env(dict(os.environ)))
        self.usage: dict[str, dict] = {}
        self._usage_task: asyncio.Task | None = None
        self._usage_again = False
        # 커맨드 패널 머리줄의 모델 교체 목록. 에이전트 종류마다 하나: {'claude': ModelCatalog.fetch 결과}
        # CLI 가 업데이트될 때만 바뀌므로 서버가 시작할 때와 새 탭을 띄울 때 받는다
        self.catalog = ModelCatalog(env=AgentTab.child_env(dict(os.environ)))
        self.models: dict[str, dict] = {}
        self._models_task: asyncio.Task | None = None
        # 탭마다 마지막으로 본 응답 수. 늘면 응답이 끝난 것이라 사용량을 다시 받는다
        self._answers: dict[str, int] = {}
        self.clients: set[web.WebSocketResponse] = set()
        self.app = web.Application(middlewares=[self._no_cache])
        self.app.add_routes([
            web.get('/', self._index),
            web.get('/api/health', self._health),
            web.get('/api/projects', self._projects),
            web.get('/api/usage', self._usage),
            web.get('/api/models', self._models),
            web.get('/api/launch', self._launch),
            web.post('/api/tabs/{id}/permission', self._permission),
            web.post('/api/tabs/{id}/close-held', self._close_held),
            web.get('/api/tabs', self._list),
            web.post('/api/tabs', self._open),
            web.post('/api/tabs/{id}/resume', self._resume),
            web.put('/api/tabs/{id}/launch', self._set_launch),
            web.delete('/api/tabs/{id}', self._close),
            web.post('/api/tabs/{id}/send', self._send),
            web.post('/api/tabs/{id}/clear', self._clear),
            web.post('/api/tabs/{id}/model', self._set_model),
            web.put('/api/tabs/{id}/draft', self._draft),
            web.post('/api/tabs/{id}/records/retire', self._retire_record),
            web.get('/api/tabs/{id}/modules', self._modules),
            web.get('/api/tabs/{id}/spec', self._spec),
            web.post('/api/tabs/{id}/spec', self._spec_write),
            web.get('/api/tabs/{id}/files/{path:.+}', self._file),
            web.get('/ws/events', self._events),
            web.get('/ws/term/{id}', self._term),
        ])
        self.app.router.add_static('/', LAYOUT.web)
        self.app.on_startup.append(self._startup)
        self.app.on_cleanup.append(self._cleanup)

    @staticmethod
    def cli() -> None:
        parser = argparse.ArgumentParser(prog='overseer', description='Overseer 패널 서버')
        parser.add_argument('--host', default='127.0.0.1')
        parser.add_argument('--port', type=int, default=47310)
        parser.add_argument('--claude-args', default='', help='새 탭의 claude 실행 인자. 예: "--dangerously-skip-permissions"')
        parser.add_argument('--data', type=Path, default=InstallLayout.data(),
                            help='이 컴퓨터의 패널 기록 폴더(탭, 캡처, 로그). 기본은 환경변수 OVERSEER_DATA, 없으면 ~/.overseer')
        parser.add_argument('--projects', action='append', metavar='DIR',
                            help='새 세션 창에 보일 프로젝트 루트. 여러 번 줄 수 있다. 환경변수 OVERSEER_PROJECTS(; 로 구분)로도 된다. '
                                 '없으면 드라이브마다 루트의 Projects 폴더')
        args = parser.parse_args()
        env_roots = [p for p in os.environ.get('OVERSEER_PROJECTS', '').split(os.pathsep) if p.strip()]
        roots = args.projects or env_roots or None
        logger.add(args.data / 'logs' / 'overseer.log', rotation='1 MB', encoding='utf-8')
        # 자식 claude 의 훅이 권한 결정을 물을 곳(이 서버)과 기록 폴더. child_env 가 환경을 그대로 넘긴다
        os.environ['OVERSEER_PORT'] = str(args.port)
        os.environ['OVERSEER_DATA'] = str(args.data.resolve())
        server = OverseerServer(args.data, args.claude_args, roots)
        print(f'Overseer: http://{args.host}:{args.port}/', flush=True)
        web.run_app(server.app, host=args.host, port=args.port, print=None)

    async def _startup(self, app: web.Application) -> None:
        self.tabs.restore()
        self._answers = {tab.id: tab.answers for tab in self.tabs.tabs.values()}
        app['poller'] = asyncio.create_task(self._poll_loop())
        app['mapper'] = asyncio.create_task(self._map_loop())
        self._check_usage()
        self._check_models()

    async def _cleanup(self, app: web.Application) -> None:
        app['poller'].cancel()
        app['mapper'].cancel()
        for task in (self._usage_task, self._models_task):
            if task:
                task.cancel()
        self.tabs.shutdown()

    # 훅 기록과 프로세스 종료를 살펴 바뀐 탭 상태를 알린다. 응답이 끝난 탭이 있으면 사용량을 다시 받는다
    async def _poll_loop(self) -> None:
        while True:
            await asyncio.sleep(POLL_INTERVAL)
            try:
                await self._poll_once()
            except Exception:
                logger.exception("poll 실패")

    async def _poll_once(self) -> None:
        for tab in self.tabs.poll():
            await self._announce(tab)
            answers = tab.answers
            if answers > self._answers.get(tab.id, 0):
                self._check_usage()
            self._answers[tab.id] = answers

    # 사용량을 다시 받는다. 받는 중이면 끝난 뒤 한 번 더 받는다. 여러 탭의 응답이 겹쳐도 CLI 를 하나만 띄운다
    def _check_usage(self) -> None:
        if self._usage_task and not self._usage_task.done():
            self._usage_again = True
            return
        self._usage_task = asyncio.create_task(self._fetch_usage())

    # 받지 못하면 지난 값을 남기고 실패만 표시한다. 막대가 사라지지 않게
    async def _fetch_usage(self) -> None:
        while True:
            self._usage_again = False
            try:
                result = await asyncio.to_thread(self.plan.fetch)
            except Exception as e:
                logger.exception("사용량 받기 실패")
                result = {'status': 'error', 'limits': [], 'message': str(e)}
            last = self.usage.get('claude')
            if result['status'] != 'ok':
                logger.info(f"사용량 받기 실패: {result['status']} {result.get('message')}")
                if last and last.get('limits'):
                    result = {**last, 'status': result['status'], 'message': result.get('message', '')}
            self.usage['claude'] = result
            await self._broadcast({'type': 'usage', 'usage': self.usage})
            if not self._usage_again:
                return

    # 모델 목록을 다시 받는다. 받는 중이면 그대로 둔다
    def _check_models(self) -> None:
        if self._models_task and not self._models_task.done():
            return
        self._models_task = asyncio.create_task(self._fetch_models())

    # 받지 못하면 지난 목록을 남기고 실패만 표시한다
    async def _fetch_models(self) -> None:
        try:
            result = await asyncio.to_thread(self.catalog.fetch)
        except Exception as e:
            logger.exception("모델 목록 받기 실패")
            result = {'status': 'error', 'models': [], 'message': str(e)}
        last = self.models.get('claude')
        if result['status'] != 'ok':
            logger.info(f"모델 목록 받기 실패: {result['status']} {result.get('message')}")
            if last and last.get('models'):
                result = {**last, 'status': result['status'], 'message': result.get('message', '')}
        self.models['claude'] = result
        await self._broadcast({'type': 'models', 'models': self.models})

    # 화면이 연 프로젝트의 소스가 바뀌면 모듈 지도를 다시 받아 알린다. 닫힌 탭의 폴더는 그만 본다
    # 책임이 바뀐 모듈은 그 폴더 탭의 세션 이력에 남긴다. spec.json 이 바뀌어도 같은 간격으로 알린다
    async def _map_loop(self) -> None:
        while True:
            await asyncio.sleep(MAP_INTERVAL)
            try:
                cwds = [tab.cwd for tab in self.tabs.tabs.values()]
                self.maps.keep_only(cwds)
                for cwd, result, before in await asyncio.to_thread(self.maps.changed):
                    await self._broadcast({'type': 'modules', 'cwd': cwd, 'modules': result})
                    tab = self.tabs.find(cwd)
                    if tab and tab.note_map(before, result):
                        await self._announce(tab)
                for cwd, spec in await asyncio.to_thread(self._spec_changes, cwds):
                    await self._broadcast({'type': 'spec', 'cwd': cwd, 'spec': spec})
            except Exception:
                logger.exception("모듈 지도 갱신 실패")

    # 스펙 패널이 받은 뒤 spec.json 이 바뀐(생기거나 지워진 것 포함) 프로젝트: [(폴더, 새 스펙)]. 열린 탭이 없는 프로젝트는 그만 본다
    def _spec_changes(self, cwds: list[str]) -> list[tuple[str, dict]]:
        keep = {ProjectKey.of(c) for c in cwds}
        for key in [k for k in self.specs if k not in keep]:
            del self.specs[key]
        out = []
        for entry in self.specs.values():
            spec = ProjectSpec(entry['cwd'])
            sig = spec.signature()
            if sig != entry['sig']:
                entry['sig'] = sig
                out.append((entry['cwd'], spec.read()))
        return out

    # 탭 상태 알림. 바뀐 턴만 싣는다(AgentTab.delta). 예전 화면은 tab-delta 를 몰라 무시하고 새로고침 때 전체를 받는다
    async def _announce(self, tab: AgentTab) -> None:
        await self._broadcast({'type': 'tab-delta', 'tab': tab.delta()})

    async def _broadcast(self, message: dict) -> None:
        data = json.dumps(message, ensure_ascii=False)
        for ws in list(self.clients):
            try:
                await ws.send_str(data)
            except ConnectionError:
                self.clients.discard(ws)

    # 주소의 탭. 없는 탭이면 404. 서버를 다시 띄운 뒤 예전 화면이 닫힌 탭에 요청할 때 생긴다
    def _tab(self, request: web.Request) -> AgentTab:
        try:
            return self.tabs.get(request.match_info['id'])
        except KeyError:
            raise web.HTTPNotFound(text=json.dumps({'error': '없는 탭이다. 화면을 새로고침한다'}, ensure_ascii=False),
                                   content_type='application/json')

    @web.middleware
    async def _no_cache(self, request: web.Request, handler):
        response = await handler(request)
        # 화면 파일을 고친 뒤 새로고침만으로 반영되게 한다
        if not isinstance(response, web.WebSocketResponse):
            response.headers['Cache-Control'] = 'no-store'
        return response

    async def _index(self, request: web.Request) -> web.FileResponse:
        return web.FileResponse(LAYOUT.web / 'index.html')

    # 한글을 \u 로 풀지 않는다. 크기가 절반 아래로 준다
    async def _list(self, request: web.Request) -> web.Response:
        return web.json_response([tab.state() for tab in self.tabs.tabs.values()], dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 훅이 권한 결정을 맡겨도 되는지 묻는다. permissions 가 없는 예전 서버면 훅은 기다리지 않는다
    async def _health(self, request: web.Request) -> web.Response:
        return web.json_response({'ok': True, 'permissions': True})

    # 화면의 권한 결정: {request_id, behavior: allow | deny | terminal, message}
    async def _permission(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        try:
            tab.decide_permission(body.get('request_id', ''), body.get('behavior', ''), body.get('message', ''))
        except ValueError as e:
            return web.json_response({'error': str(e)}, status=400)
        return web.json_response({'ok': True})

    # 보류함에서 닫기: {ids}. 보류 중인 사안을 에이전트에게 보내지 않고 끝낸다
    async def _close_held(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        closed = tab.close_held([str(i) for i in body.get('ids', [])])
        await self._announce(tab)
        return web.json_response({'closed': closed})

    # 탭 아래 사용량 막대. 처음 열 때 받고, 그 뒤 바뀐 것은 usage 알림으로 간다
    async def _usage(self, request: web.Request) -> web.Response:
        return web.json_response(self.usage, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 커맨드 패널 머리줄의 모델 교체 목록. 처음 열 때 받고, 그 뒤 바뀐 것은 models 알림으로 간다
    async def _models(self, request: web.Request) -> web.Response:
        return web.json_response(self.models, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 새 세션 창의 폴더 목록: 드라이브마다 루트 Projects 폴더 안의 프로젝트. 실행 환경 칸의 conda 단추 목록도 함께 준다
    async def _projects(self, request: web.Request) -> web.Response:
        return web.json_response({'roots': self.finder.scan(), 'default_root': str(self.finder.default_root()),
                                  'conda': CondaEnvs().list()})

    # 새 세션 창에서 고른 폴더에 저장된 실행 환경 한 줄: ?cwd=
    async def _launch(self, request: web.Request) -> web.Response:
        cwd = request.query.get('cwd', '')
        return web.json_response({'command': LaunchEnv(cwd).command() if cwd and Path(cwd).is_dir() else ''})

    # 열린 탭의 실행 환경 바꾸기: {command, restart, rows, cols}. restart 면 세션을 끝내고 이어서 다시 띄운다
    async def _set_launch(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        try:
            tab.set_launch(str(body.get('command', '')))
            if body.get('restart'):
                await asyncio.to_thread(self.tabs.restart, tab.id, body.get('rows', 40), body.get('cols', 120))
        except (ValueError, RuntimeError) as e:
            return web.json_response({'error': str(e)}, status=400)
        await self._announce(tab)
        return web.json_response(tab.state())

    # 새 탭: {cwd} 로 기존 폴더를 열거나, {create: {root, name}} 으로 Projects 안에 폴더를 만들어 연다. launch 는 실행 환경 한 줄
    async def _open(self, request: web.Request) -> web.Response:
        body = await request.json()
        try:
            cwd = body.get('cwd', '')
            if body.get('create'):
                cwd = str(self.finder.create(body['create'].get('root', ''), body['create'].get('name', '')))
            launch = body.get('launch')
            tab = self.tabs.open(cwd, body.get('rows', 40), body.get('cols', 120), bool(body.get('skip_permissions')),
                                 None if launch is None else str(launch))
        except ValueError as e:
            return web.json_response({'error': str(e)}, status=400)
        await self._announce(tab)
        self._check_models()
        return web.json_response(tab.state())

    async def _resume(self, request: web.Request) -> web.Response:
        body = await request.json() if request.can_read_body else {}
        tab = self.tabs.resume(request.match_info['id'], body.get('rows', 40), body.get('cols', 120))
        await self._announce(tab)
        return web.json_response(tab.state())

    async def _close(self, request: web.Request) -> web.Response:
        tab_id = request.match_info['id']
        self.tabs.close(tab_id)
        await self._broadcast({'type': 'closed', 'id': tab_id})
        return web.json_response({'ok': True})

    # 결정에 딸린 코멘트 {사안 ID: [{n, start, end, quote, before, after, text}]}. 화면이 쓰는 칸만 남긴다
    # n: 사안 안의 코멘트 번호, start·end: 카드 글에서 고른 자리, quote: 고른 말, before·after: 그 문단의 앞뒤 글, text: 코멘트
    @staticmethod
    def _comments(rows: list[dict]) -> dict[str, list[dict]]:
        out = {}
        for d in rows:
            kept = [{**{k: int(c.get(k) or 0) for k in ('n', 'start', 'end')},
                     **{k: str(c.get(k) or '') for k in ('quote', 'before', 'after', 'text')}}
                    for c in d.get('comments') or [] if isinstance(c, dict) and str(c.get('text') or '').strip()]
            if kept:
                out[d['id']] = kept
        return out

    # 전송: message 는 화면이 조립한 전송 시안, decisions 는 [{id, action, note, comments}]
    async def _send(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        decisions = [(d['id'], d['action'], d.get('note', '')) for d in body.get('decisions', [])]
        try:
            await tab.send(body['message'], decisions, self._comments(body.get('decisions', [])))
        except RuntimeError as e:
            return web.json_response({'error': str(e)}, status=409)
        await self._announce(tab)
        # 화면은 성공 여부만 본다. 바뀐 상태는 알림으로 간다
        return web.json_response({'ok': True})

    # 결정 저장 후 /clear. 결정은 에이전트에게 보내지 않는다. 미처리 사안은 보류로 넘긴다
    async def _clear(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        decisions = [(d['id'], d['action'], d.get('note', '')) for d in body.get('decisions', [])]
        try:
            held = await tab.clear(decisions, self._comments(body.get('decisions', [])))
        except RuntimeError as e:
            return web.json_response({'error': str(e)}, status=409)
        await self._announce(tab)
        return web.json_response({'held': held})

    # 모델 교체: {value}. CLI 가 알려 준 목록의 값만 터미널에 친다. 목록을 아직 못 받았으면 값 모양만 본다
    async def _set_model(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        value = str((await request.json()).get('value', ''))
        known = [m['value'] for m in (self.models.get('claude') or {}).get('models') or []]
        if known and value not in known:
            return web.json_response({'error': f'CLI 가 알려 준 모델 목록에 없는 값이다: {value}'}, status=400)
        try:
            await tab.set_model(value)
        except ValueError as e:
            return web.json_response({'error': str(e)}, status=400)
        except RuntimeError as e:
            return web.json_response({'error': str(e)}, status=409)
        await self._announce(tab)
        return web.json_response({'ok': True})

    # 기록 창의 폐기: {ref, reason}. 그 탭 프로젝트의 유효한 기록만. 그 기록이 적용되는 탭(하위 폴더 탭 포함)에 알린다
    async def _retire_record(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        rec = self.records.retire(tab.project, str(body.get('ref', '')), str(body.get('reason', '')))
        if not rec:
            return web.json_response({'error': '이 프로젝트의 유효한 기록이 아니다'}, status=400)
        for other in list(self.tabs.tabs.values()):
            if rec['project'] in self.records.scopes(other.project):
                await self._announce(other)
        return web.json_response(rec)

    # 모듈 패널의 지도. 처음 열 때 받고, 그 뒤 바뀐 것은 modules 알림으로 간다
    async def _modules(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        return web.json_response({'cwd': tab.cwd, 'modules': await asyncio.to_thread(self.maps.get, tab.cwd)})

    # 스펙 패널의 스펙: 탭 프로젝트 루트의 spec.json. 처음 받은 뒤로는 바뀐 것이 spec 알림으로 간다
    async def _spec(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        spec = ProjectSpec(tab.cwd)
        self.specs[ProjectKey.of(tab.cwd)] = {'cwd': tab.cwd, 'sig': spec.signature()}
        return web.json_response({'cwd': tab.cwd, 'spec': spec.read()}, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 스펙 패널에서 사용자가 고친 글(op: edit), 고른 개체 아래에 더한 자식(op: add, 실행취소로 되살릴 때는 순번 at), 지운 자식 없는 개체(op: remove),
    # 끌어서 다른 개체(to) 아래로 옮긴 개체(op: move, 실행취소로 제자리에 돌릴 때는 순번 at)
    # spec.json 에 쓰고 바뀐 스펙을 돌려준다
    # 다른 화면에는 spec 알림으로 간다. 화면이 본 뒤 파일이 바뀌었거나 스펙에 맞지 않으면 쓰지 않고 409 로 까닭을 알린다
    async def _spec_write(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        spec = ProjectSpec(tab.cwd)
        op = body.get('op')
        if op == 'edit':
            got = await asyncio.to_thread(spec.edit, body.get('changes') or [])
        elif op == 'add':
            got = await asyncio.to_thread(spec.add, body.get('path') or [], body.get('expect'), body.get('kind'), body.get('text', ''), body.get('at'))
        elif op == 'remove':
            got = await asyncio.to_thread(spec.remove, body.get('path') or [], body.get('expect'))
        elif op == 'move':
            got = await asyncio.to_thread(spec.move, body.get('path') or [], body.get('expect'), body.get('to') or [], body.get('toExpect'), body.get('at'))
        else:
            return web.json_response({'error': f'모르는 스펙 작업: {op}'}, status=400)
        if got['status'] != 'ok':
            return web.json_response({'error': got['message']}, status=409)
        logger.info(f"스펙 {op}: cwd={tab.cwd}")
        return web.json_response({'cwd': tab.cwd, 'spec': {'status': 'ok', 'spec': got['spec']}, 'path': got.get('path')},
                                 dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 목업 라벨이 가리키는 프로젝트 안 파일. 경로째 내주어 목업이 상대 경로로 읽는 css, js 도 같은 자리에서 풀린다
    async def _file(self, request: web.Request) -> web.FileResponse:
        tab = self._tab(request)
        rel = request.match_info['path']
        path = ProjectSpec(tab.cwd).mock_file(rel)
        if not path:
            raise web.HTTPNotFound(text=f'프로젝트 안에서 내줄 수 있는 파일이 아니다: {rel}\n'
                                        f'프로젝트 밖, 점으로 시작하는 폴더나 파일, 없는 파일은 열지 않는다')
        return web.FileResponse(path)

    async def _draft(self, request: web.Request) -> web.Response:
        self._tab(request).save_draft(await request.json())
        return web.json_response({'ok': True})

    async def _events(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        self.clients.add(ws)
        try:
            async for _ in ws:
                pass
        finally:
            self.clients.discard(ws)
        return ws

    # 터미널: 붙으면 남은 출력을 먼저 보내고 이어서 실시간 출력을 흘린다. 받은 글자는 그대로 PTY 에 쓴다
    async def _term(self, request: web.Request) -> web.WebSocketResponse:
        tab = self._tab(request)
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str] = asyncio.Queue()

        def listener(data: str) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, data)

        async def pump() -> None:
            while True:
                await ws.send_str(await queue.get())

        if tab.pty:
            await ws.send_str(tab.pty.history())
        tab.listeners.append(listener)
        sender = asyncio.create_task(pump())
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT or not tab.pty:
                    continue
                data = json.loads(msg.data)
                if data.get('type') == 'input':
                    tab.pty.write(data['data'])
                    # 터미널에서 응답했으면 떠 있던 확인 알림을 내린다
                    if tab.acknowledge():
                        await self._announce(tab)
                elif data.get('type') == 'resize':
                    tab.pty.resize(int(data['rows']), int(data['cols']))
        finally:
            sender.cancel()
            tab.listeners.remove(listener)
        return ws

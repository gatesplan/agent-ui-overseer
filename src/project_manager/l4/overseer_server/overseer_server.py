import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

from aiohttp import WSMsgType, web
from loguru import logger

from ...l0.conda_envs import CondaEnvs
from ...l0.director_record import DirectorRecord
from ...l0.install_layout import InstallLayout
from ...l0.launch_env import LaunchEnv
from ...l0.module_map import ModuleMap
from ...l0.nn_diagrams import NnDiagrams
from ...l0.panel_store import PanelStore
from ...l0.project_finder import ProjectFinder
from ...l0.project_key import ProjectKey
from ...l0.project_spec import ProjectSpec
from ...l0.record_store import RecordStore
from ...l0.tab_activity import TabActivity
from ...l0.work_ledger import WorkLedger
from ...l1.map_watcher import MapWatcher
from ...l1.pty_link import PtyLink
from ...l2.agent_kinds import AgentKinds
from ...l2.agent_tab import AgentTab
from ...l3.director_tab import DirectorTab
from ...l3.tab_manager import TabManager
from ...l3.work_dispatcher import WorkDispatcher

# 화면, 규약, MCP 스크립트가 있는 곳. 저장소에서 돌 때와 설치한 패키지로 돌 때가 다르다
LAYOUT = InstallLayout()
POLL_INTERVAL = 0.4
# 모듈 지도의 소스 변경을 살피는 간격
MAP_INTERVAL = 1.0
# 치프·태스크 세션을 살피고 글을 넣는 간격
WORK_INTERVAL = 1.0


# 패널 서버. 화면 파일(web/), API, 상태 알림과 터미널 WebSocket 을 한 포트에서 맡는다
class OverseerServer:
    # project_roots: 새 세션 창에 보일 프로젝트 루트들. 없으면 드라이브마다 루트의 Projects 폴더
    # director_session: 켜질 때 디렉터 세션을 띄운다. 디렉터 세션은 늘 떠 있어야 한다
    # work_root: 치프 세션을 띄울 폴더(프로젝트들이 모인 폴더). 없으면 첫 프로젝트 루트
    def __init__(self, data_dir: Path, claude_args: str = '', project_roots: list[str] | None = None,
                 director_session: bool = False, work_root: str | None = None):
        self.store = PanelStore(data_dir / 'overseer.db')
        self.records = RecordStore()
        # 에이전트 종류. 디렉터, 치프, 태스크는 기본 종류로 띄운다
        self.kinds = AgentKinds()
        main = self.kinds.get()
        # 오버시어 페이지의 디렉터 기록(목표, 기억, 경험, 설정, 치프). 디렉터 세션이 MCP 도구로 쓰면 서명이 바뀌어 화면에 알린다
        # 디렉터 세션은 이 폴더에서 돈다. 탭 줄에는 없고 오버시어 페이지에서만 다룬다
        self.director = DirectorRecord(data_dir / 'director', main.account.efforts())
        self._director_sig = self.director.signature()
        self.director_session = director_session
        # 결정 아카이브 조회 MCP 서버와 디렉터 도구 MCP 서버. 이 서버와 같은 파이썬으로 띄운다
        self.mcp = {'command': sys.executable, 'args': [str(LAYOUT.mcp_script)]}
        self.director_mcp = {'command': sys.executable, 'args': [str(LAYOUT.director_mcp_script)]}
        self.captures = data_dir / 'captures'
        # 보관 프로세스 연결. 탭의 CLI 터미널은 그 프로세스가 열어 두어 이 서버를 다시 띄워도 끊기지 않는다. 없으면 띄운다
        self.link = PtyLink(data_dir, PtyLink.host_command(LAYOUT.pty_host_script, data_dir))
        # 디렉터가 치프에게 맡긴 작업과 그 사이의 글. 디렉터·치프의 MCP 프로세스도 이 폴더를 함께 고친다
        self.work = WorkLedger(data_dir / 'work')
        # 패널 탭이 일하는 중인지. 이 서버가 탭 상태를 적고 디렉터·치프의 도구가 읽는다
        self.activity = TabActivity(data_dir / 'work', self.work.locked, self.kinds.process_names())
        self.tabs = TabManager(self.store, self.captures, claude_args, self.records, self.mcp,
                               makers={ProjectKey.of(str(self.director.folder)): self._director_tab}, link=self.link,
                               kinds=self.kinds)
        self.finder = ProjectFinder(roots=project_roots)
        # 치프와 태스크의 헤드리스 세션. 치프는 프로젝트들이 모인 폴더에서 돈다
        self.dispatcher = WorkDispatcher(
            self.work, self.director, self.link, data_dir, Path(work_root) if work_root else self.finder.default_root(),
            env=lambda: AgentTab.child_env(dict(os.environ), main.launch),
            chief_mcp={'command': sys.executable, 'args': [str(LAYOUT.chief_mcp_script)]}, overseer_mcp=self.mcp,
            chief_protocol=LAYOUT.chief_protocol, task_protocol=LAYOUT.task_protocol, records=self.records,
            options=self._launch_options, launch=main.launch, headless=main.headless)
        self._work_sig = self.work.signature()
        # 모듈 패널의 지도. 화면이 연 프로젝트만 지켜본다
        self.maps = MapWatcher(ModuleMap())
        # 스펙 패널이 한 번이라도 받은 프로젝트의 spec.json 서명: {프로젝트 키: {cwd, sig}}. 바뀌면 알린다
        self.specs: dict[str, dict] = {}
        # 신경망 패널이 한 번이라도 받은 프로젝트의 도면 서명: {프로젝트 키: {cwd, sig}}. 바뀌면 알린다
        self.nets: dict[str, dict] = {}
        # 탭 아래 사용량 막대. 계정 단위라 에이전트 종류마다 하나: {종류 이름: AccountProbe.usage 결과}
        self.usage: dict[str, dict] = {}
        self._usage_task: asyncio.Task | None = None
        # 사용량을 다시 받을 에이전트 종류. 받는 중에 생긴 것은 그 받기가 끝난 뒤 한 번 더 받는다
        self._usage_due: set[str] = set()
        # 커맨드 패널 머리줄의 모델 교체 목록. 에이전트 종류마다 하나: {종류 이름: AccountProbe.models 결과}
        # CLI 가 업데이트될 때만 바뀌므로 서버가 시작할 때와 새 탭을 띄울 때 받는다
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
            web.get('/api/director', self._director),
            web.put('/api/director/settings', self._director_settings),
            web.get('/api/work', self._work),
            web.get('/api/work/log', self._work_log),
            web.post('/api/work/hold', self._work_hold),
            web.post('/api/work/relaunch', self._work_relaunch),
            web.post('/api/tabs/{id}/close-held', self._close_held),
            web.get('/api/tabs', self._list),
            web.post('/api/tabs', self._open),
            web.post('/api/tabs/{id}/resume', self._resume),
            web.post('/api/tabs/{id}/relaunch', self._relaunch),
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
            web.get('/api/tabs/{id}/nets', self._nets),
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
        parser.add_argument('--no-director', action='store_true', help='디렉터 세션을 띄우지 않는다')
        parser.add_argument('--work-root', default=os.environ.get('OVERSEER_WORK_ROOT') or None, metavar='DIR',
                            help='치프 세션을 띄울 폴더(프로젝트들이 모인 폴더). 환경변수 OVERSEER_WORK_ROOT 로도 된다. 없으면 첫 프로젝트 루트')
        args = parser.parse_args()
        env_roots = [p for p in os.environ.get('OVERSEER_PROJECTS', '').split(os.pathsep) if p.strip()]
        roots = args.projects or env_roots or None
        logger.add(args.data / 'logs' / 'overseer.log', rotation='1 MB', encoding='utf-8')
        # 자식 CLI 의 훅이 쓸 기록 폴더. child_env 가 환경을 그대로 넘긴다
        os.environ['OVERSEER_DATA'] = str(args.data.resolve())
        server = OverseerServer(args.data, args.claude_args, roots, director_session=not args.no_director,
                                work_root=args.work_root)
        print(f'Overseer: http://{args.host}:{args.port}/', flush=True)
        web.run_app(server.app, host=args.host, port=args.port, print=None)

    async def _startup(self, app: web.Application) -> None:
        # 보관 프로세스를 띄우고 붙느라 몇 초 걸릴 수 있다
        await asyncio.to_thread(self.tabs.restore)
        if self.director_session:
            try:
                await asyncio.to_thread(self._run_director)
            except Exception:
                logger.exception("디렉터 세션을 띄우지 못했다")
        await asyncio.to_thread(self.dispatcher.restore)
        self._answers = {tab.id: tab.answers for tab in self.tabs.tabs.values()}
        app['poller'] = asyncio.create_task(self._poll_loop())
        app['mapper'] = asyncio.create_task(self._map_loop())
        app['worker'] = asyncio.create_task(self._work_loop())
        self._check_usage()
        self._check_models()

    async def _cleanup(self, app: web.Application) -> None:
        app['poller'].cancel()
        app['mapper'].cancel()
        app['worker'].cancel()
        for task in (self._usage_task, self._models_task):
            if task:
                task.cancel()
        # 세션은 끝내지 않는다. 보관 프로세스에 남아 다음 서버가 다시 붙는다
        self.link.close()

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
                self._check_usage({tab.agent})
            self._answers[tab.id] = answers

    # 사용량을 다시 받는다. agents: 받을 에이전트 종류(응답이 끝난 탭의 종류). None 이면 모든 종류
    # 받는 중이면 끝난 뒤 한 번 더 받는다. 여러 탭의 응답이 겹쳐도 종류마다 CLI 를 하나만 띄운다
    def _check_usage(self, agents: set[str] | None = None) -> None:
        self._usage_due |= agents if agents is not None else {kind.name for kind in self.kinds.all()}
        if self._usage_task and not self._usage_task.done():
            return
        self._usage_task = asyncio.create_task(self._fetch_usage())

    # 받지 못하면 지난 값을 남기고 실패만 표시한다. 막대가 사라지지 않게
    async def _fetch_usage(self) -> None:
        while self._usage_due:
            due, self._usage_due = self._usage_due, set()
            for kind in [k for k in self.kinds.all() if k.name in due]:
                try:
                    result = await asyncio.to_thread(kind.account.usage, AgentTab.child_env(dict(os.environ), kind.launch))
                except Exception as e:
                    logger.exception("사용량 받기 실패")
                    result = {'status': 'error', 'limits': [], 'message': str(e)}
                last = self.usage.get(kind.name)
                if result['status'] != 'ok':
                    logger.info(f"사용량 받기 실패: {kind.name} {result['status']} {result.get('message')}")
                    if last and last.get('limits'):
                        result = {**last, 'status': result['status'], 'message': result.get('message', '')}
                self.usage[kind.name] = result
            await self._broadcast({'type': 'usage', 'usage': self.usage})

    # 모델 목록을 다시 받는다. 받는 중이면 그대로 둔다
    def _check_models(self) -> None:
        if self._models_task and not self._models_task.done():
            return
        self._models_task = asyncio.create_task(self._fetch_models())

    # 받지 못하면 지난 목록을 남기고 실패만 표시한다
    async def _fetch_models(self) -> None:
        for kind in self.kinds.all():
            try:
                result = await asyncio.to_thread(kind.account.models, AgentTab.child_env(dict(os.environ), kind.launch))
            except Exception as e:
                logger.exception("모델 목록 받기 실패")
                result = {'status': 'error', 'models': [], 'message': str(e)}
            last = self.models.get(kind.name)
            if result['status'] != 'ok':
                logger.info(f"모델 목록 받기 실패: {kind.name} {result['status']} {result.get('message')}")
                if last and last.get('models'):
                    result = {**last, 'status': result['status'], 'message': result.get('message', '')}
            self.models[kind.name] = result
        await self._broadcast({'type': 'models', 'models': self.models})

    # 화면이 연 프로젝트의 소스가 바뀌면 모듈 지도를 다시 받아 알린다. 닫힌 탭의 폴더는 그만 본다
    # 책임이 바뀐 모듈은 그 폴더 탭의 세션 이력에 남긴다. spec.json 과 신경망 도면이 바뀌어도 같은 간격으로 알린다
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
                for cwd, nets in await asyncio.to_thread(self._net_changes, cwds):
                    await self._broadcast({'type': 'nets', 'cwd': cwd, 'nets': nets})
                if await asyncio.to_thread(self._director_changed):
                    await self._broadcast({'type': 'director'})
                await self._relaunch_stale()
                await self._rest_director()
            except Exception:
                logger.exception("모듈 지도 갱신 실패")

    # 치프·태스크 세션을 살피고(턴의 결과, 끝남, 넣을 글, 쉬는 치프), 디렉터에게 온 보고를 디렉터가 쉴 때 넣는다
    # 탭 상태를 적어 디렉터·치프가 사용자 탭이 일하는 중인지 보게 한다. 작업 기록이 바뀌면 화면에 알린다
    async def _work_loop(self) -> None:
        while True:
            await asyncio.sleep(WORK_INTERVAL)
            try:
                await asyncio.to_thread(self.activity.write, self._tab_rows())
                changed = await asyncio.to_thread(self.dispatcher.tick)
                if not self.dispatcher.hold:
                    for tab in [t for t in self.tabs.tabs.values() if isinstance(t, DirectorTab)]:
                        try:
                            if await tab.take_mail():
                                await self._announce(tab)
                        except RuntimeError as e:
                            logger.info(f"디렉터에게 보고를 넣지 못했다: tab={tab.id}, {e}")
                sig = self.work.signature()
                if changed or sig != self._work_sig:
                    self._work_sig = sig
                    await self._broadcast({'type': 'work'})
            except Exception:
                logger.exception("작업 살피기 실패")

    # 디렉터 탭은 빼고 프로젝트 탭만 적는다
    def _tab_rows(self) -> list[dict]:
        rows = []
        for tab in self.tabs.tabs.values():
            if isinstance(tab, DirectorTab):
                continue
            state = tab.state(draft=False)
            rows.append({'id': tab.id, 'project': state['project'], 'cwd': tab.cwd, 'status': state['status'],
                         'pid': getattr(tab.pty, 'pid', None) if tab.alive else None})
        return rows

    # 띄울 설정(탭에서 고른 모델, 디렉터 설정의 모델과 에포트)과 다르게 떠 있는 탭을 쉴 때 이어서 다시 띄운다
    async def _relaunch_stale(self) -> None:
        for tab in [t for t in self.tabs.tabs.values() if t.stale()]:
            logger.info(f"띄울 설정이 바뀌어 다시 띄운다: tab={tab.id}")
            # 터미널 창 크기 그대로. 기본 크기로 띄우면 화면의 터미널과 줄바꿈이 어긋난다
            size = (tab.pty.rows, tab.pty.cols) if tab.pty else (40, 120)
            await asyncio.to_thread(self.tabs.restart, tab.id, *size)
            await self._announce(tab)

    # 쉬는 시간: 디렉터 탭이 쉬는 시간을 넘기면 정리 지시를 넣거나 맥락을 비운다(DirectorTab.rest). 한 일이 있으면 알린다
    async def _rest_director(self) -> None:
        for tab in [t for t in self.tabs.tabs.values() if isinstance(t, DirectorTab)]:
            try:
                if await tab.rest():
                    await self._announce(tab)
            except RuntimeError as e:
                logger.info(f"쉬는 시간 정리를 하지 못했다: tab={tab.id}, {e}")

    # 디렉터 폴더의 탭을 만든다. 디렉터 설정으로 띄우고 디렉터 도구를 붙인다. 정리 지시는 디렉터 기록을 보고 넣는다
    def _director_tab(self, tab_id: str, args: str) -> DirectorTab:
        kind = self.kinds.get()
        return DirectorTab(tab_id, str(self.director.folder), args, self.store, self.captures, self._director_launch,
                           self.records, self.mcp, self.director_mcp, self.link, self.director, self.work,
                           agent=kind.name, launch=kind.launch, hooks=kind.hooks)

    # 디렉터 세션에 넣을 설정. 고른 모델이 받지 않는 에포트는 뺀다. 모델 목록을 아직 받지 못했으면 고른 그대로
    def _director_launch(self) -> dict:
        return self._launch_options(self.director.settings())

    # 띄울 설정 {model, effort} 에서 고른 모델이 받지 않는 에포트를 뺀다. 디렉터와 치프가 함께 쓴다
    def _launch_options(self, settings: dict) -> dict:
        listed = (self.models.get(self.kinds.get().name) or {}).get('models') or []
        entry = next((m for m in listed if m['value'] == settings['model']), None)
        levels = entry.get('efforts') if entry else None
        if isinstance(levels, list) and settings['effort'] not in levels:
            return {**settings, 'effort': ''}
        return settings

    # 디렉터 세션을 띄운다. 처음이면 디렉터 폴더에 탭을 열고, 꺼져 있으면 마지막 세션으로 이어서 띄운다
    def _run_director(self) -> DirectorTab:
        folder = self.director.folder
        folder.mkdir(parents=True, exist_ok=True)
        tab = self.tabs.find(str(folder))
        if tab is None:
            tab = self.tabs.open(str(folder))
            logger.info(f"디렉터 세션을 띄웠다: tab={tab.id}")
        elif not tab.alive:
            self.tabs.resume(tab.id)
            logger.info(f"디렉터 세션을 이어서 띄웠다: tab={tab.id}")
        return tab

    # 디렉터 기록이 지난번 본 뒤 바뀌었으면 True. 화면은 알림을 받으면 다시 받아 간다
    def _director_changed(self) -> bool:
        sig = self.director.signature()
        if sig == self._director_sig:
            return False
        self._director_sig = sig
        return True

    # 스펙 패널이 받은 뒤 spec.json 이 바뀐(생기거나 지워진 것 포함) 프로젝트: [(폴더, 새 스펙)]
    def _spec_changes(self, cwds: list[str]) -> list[tuple[str, dict]]:
        return self._file_changes(self.specs, ProjectSpec, cwds)

    # 신경망 패널이 받은 뒤 도면이 바뀐(생기거나 지워진 것 포함) 프로젝트: [(폴더, 새 도면들)]
    def _net_changes(self, cwds: list[str]) -> list[tuple[str, dict]]:
        return self._file_changes(self.nets, NnDiagrams, cwds)

    # 받아 간 때와 서명이 달라진 프로젝트를 다시 읽는다. 열린 탭이 없는 프로젝트는 그만 본다
    @staticmethod
    def _file_changes(seen: dict[str, dict], reader: type, cwds: list[str]) -> list[tuple[str, dict]]:
        keep = {ProjectKey.of(c) for c in cwds}
        for key in [k for k in seen if k not in keep]:
            del seen[key]
        out = []
        for entry in seen.values():
            source = reader(entry['cwd'])
            sig = source.signature()
            if sig != entry['sig']:
                entry['sig'] = sig
                out.append((entry['cwd'], source.read()))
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

    # 서버가 떠 있는지. host: 탭 세션을 보관 프로세스에 맡기는 서버다. 재시작 스크립트는 이것을 보고 서버만 다시 띄울지 정한다
    async def _health(self, request: web.Request) -> web.Response:
        return web.json_response({'ok': True, 'host': True, 'hostPid': self.link.pid})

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

    # 오버시어 페이지가 그릴 디렉터 기록
    async def _director(self, request: web.Request) -> web.Response:
        snap = await asyncio.to_thread(self.director.snapshot)
        return web.json_response(snap, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 디렉터 카드 머리의 모델·에포트: {model?, effort?}. 모델은 CLI 가 알려 준 목록에 있는 값, 에포트는 그 모델이 받는 단계만
    # 에포트를 고르지 않는 모델로 바꿔도 고른 에포트는 남겨 둔다. 고르는 모델로 되돌리면 다시 쓴다
    async def _director_settings(self, request: web.Request) -> web.Response:
        body = await request.json()
        if not isinstance(body, dict):
            return web.json_response({'error': '설정은 {model, effort} 꼴이다'}, status=400)
        listed = (self.models.get(self.kinds.get().name) or {}).get('models') or []
        model = str(body.get('model') or self.director.settings()['model'])
        entry = next((m for m in listed if m['value'] == model), None)
        if listed and entry is None:
            return web.json_response({'error': f'CLI 가 알려 준 모델 목록에 없는 값이다: {model}'}, status=400)
        effort = body.get('effort')
        levels = entry.get('efforts') if entry else None
        if effort and isinstance(levels, list) and effort not in levels:
            return web.json_response({'error': f'{model} 은(는) 에포트 {effort} 를 받지 않는다'}, status=400)
        try:
            settings = self.director.set_settings(**body)
        except ValueError as e:
            return web.json_response({'error': str(e)}, status=400)
        return web.json_response(settings)

    # 오버시어 페이지가 그릴 작업: 치프마다 상태와 지금 하는 작업, 작업과 태스크 목록
    async def _work(self, request: web.Request) -> web.Response:
        snap = await asyncio.to_thread(self.dispatcher.snapshot)
        return web.json_response(snap, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 치프나 태스크 세션 하나의 진행 줄. key: chief:<이름> | task:<T-n>
    async def _work_log(self, request: web.Request) -> web.Response:
        key = request.query.get('key', '')
        if not (key.startswith('chief:') or key.startswith('task:')):
            return web.json_response({'error': 'key 는 chief:<이름> 이나 task:<T-n> 이다'}, status=400)
        rows = await asyncio.to_thread(self.dispatcher.entries, key)
        return web.json_response({'key': key, 'entries': rows}, dumps=lambda o: json.dumps(o, ensure_ascii=False))

    # 전체 재시작을 기다리는 동안 새 세션과 글 넣기를 멈춘다: {hold: bool}. 재시작 스크립트는 busy 가 false 가 될 때까지 기다린다
    async def _work_hold(self, request: web.Request) -> web.Response:
        body = await request.json()
        self.dispatcher.hold = bool(body.get('hold'))
        logger.info(f"작업 멈춤: {self.dispatcher.hold}")
        await self._broadcast({'type': 'work'})
        return web.json_response({'hold': self.dispatcher.hold, 'busy': self.dispatcher.busy})

    # 패널 도구나 규약을 고쳤을 때 치프·태스크 세션을 쉴 때 이어서 다시 띄운다
    async def _work_relaunch(self, request: web.Request) -> web.Response:
        self.dispatcher.request_relaunch()
        return web.json_response({'ok': True})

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
            tab = await asyncio.to_thread(self.tabs.open, cwd, body.get('rows', 40), body.get('cols', 120),
                                          bool(body.get('skip_permissions')), None if launch is None else str(launch))
        except (ValueError, RuntimeError) as e:
            return web.json_response({'error': str(e)}, status=400)
        await self._announce(tab)
        self._check_models()
        return web.json_response(tab.state())

    async def _resume(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json() if request.can_read_body else {}
        try:
            await asyncio.to_thread(self.tabs.resume, tab.id, body.get('rows', 40), body.get('cols', 120))
        except RuntimeError as e:
            return web.json_response({'error': str(e)}, status=503)
        await self._announce(tab)
        return web.json_response(tab.state())

    # 쉴 때 이어서 다시 띄우라고 표시한다. 세션을 새로 띄워야 바뀌는 것(패널 도구, 시작 때 넣는 규약)을 고쳤을 때 재시작 스크립트가 부른다
    async def _relaunch(self, request: web.Request) -> web.Response:
        return web.json_response({'ok': self._tab(request).request_relaunch()})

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

    # 모델 교체: {value}. CLI 가 알려 준 목록의 값만 그 탭에 남긴다. 목록을 아직 못 받았으면 값 모양만 본다
    # 떠 있는 세션은 쉴 때 그 모델로 이어서 다시 띄운다(_relaunch_stale)
    async def _set_model(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        body = await request.json()
        value = str(body.get('value', ''))
        # agent: 고른 모델의 에이전트 종류. 다른 종류의 모델을 고르면 그 탭이 그 CLI 로 바뀐다
        agent = str(body.get('agent') or tab.agent)
        known = [m['value'] for m in (self.models.get(agent) or {}).get('models') or []]
        if known and value not in known:
            return web.json_response({'error': f'CLI 가 알려 준 모델 목록에 없는 값이다: {value}'}, status=400)
        try:
            self.tabs.choose_model(tab.id, agent, value)
        except KeyError:
            return web.json_response({'error': f'모르는 에이전트 종류다: {agent}'}, status=400)
        except ValueError as e:
            return web.json_response({'error': str(e)}, status=400)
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

    # 신경망 패널의 도면들: 탭 프로젝트의 nnview/. 처음 받은 뒤로는 바뀐 것이 nets 알림으로 간다
    # recorder 는 도면을 남기는 기록기 파일의 자리다. 도면이 없을 때 화면이 알려 준다
    async def _nets(self, request: web.Request) -> web.Response:
        tab = self._tab(request)
        nets = NnDiagrams(tab.cwd)
        self.nets[ProjectKey.of(tab.cwd)] = {'cwd': tab.cwd, 'sig': nets.signature()}
        return web.json_response({'cwd': tab.cwd, 'nets': await asyncio.to_thread(nets.read), 'recorder': str(LAYOUT.nn_recorder)},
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
                    # 터미널에서 치는 중이면 쉬는 것이 아니다. 쉬는 시간 정리가 친 글에 섞이지 않게 한다
                    tab.touch()
                    # 터미널에서 응답했으면 떠 있던 확인 알림을 내린다
                    if tab.acknowledge():
                        await self._announce(tab)
                elif data.get('type') == 'resize':
                    tab.pty.resize(int(data['rows']), int(data['cols']))
        finally:
            sender.cancel()
            tab.listeners.remove(listener)
        return ws

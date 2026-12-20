---
sources:
  overseer_server.py: ecea692a27ef
---
# overseer_server

패널 서버(aiohttp). 화면 파일(`web/`), API, 상태 알림과 터미널 WebSocket 을 한 포트에서 맡는다.
실행: `uv run overseer [--port 47310] [--projects DIR ...] [--claude-args "..."] [--data data/]`
--projects 가 없으면 환경변수 OVERSEER_PROJECTS(os.pathsep 구분), 그것도 없으면 드라이브마다 루트의 Projects 폴더.
탭의 claude 터미널은 보관 프로세스(`scripts/pty_host.py`, l2/pty_host)가 열어 둔다. 서버가 켜질 때 없으면 서버와 무관한 프로세스로(WMI) 띄우고,
꺼질 때는 연결만 끊는다. 그래서 서버를 다시 띄워도 탭은 하던 일을 이어 가고 새 서버가 다시 붙는다. 보관 프로세스는 기록 폴더마다 하나다(`<기록 폴더>/pty_host.json`).

## OverseerServer

### __init__
__init__(data_dir: Path, claude_args: str = '', project_roots: list[str] | None = None)
    data_dir/overseer.db, data_dir/captures/ 를 쓴다. project_roots 는 ProjectFinder 에 넘긴다.

### Methods

cli() -> None    # staticmethod. pyproject 의 overseer 명령

### HTTP
GET    /api/tabs                탭 상태 목록
GET    /api/health              {ok, permissions, host, hostPid} 훅이 권한 결정을 맡겨도 되는지 묻는다. host: 탭 세션을 보관 프로세스에 맡기는 서버(재시작 스크립트가 서버만 다시 띄울지 정한다)
POST   /api/tabs/{id}/close-held {ids} 보류함에서 닫기(에이전트에게 보내지 않음)
POST   /api/tabs/{id}/permission {request_id, behavior: allow | deny | terminal, message} 화면의 권한 결정
GET    /api/models              {claude: {status, models: [{value, resolvedModel, displayName, description}], at, message}} 모델 교체 목록(ModelCatalog). 서버 시작과 새 탭 때 받고, 바뀐 것은 models 알림으로
GET    /api/projects            {roots: [{root, dirs: [{name, path}]}], default_root} 새 세션 창 폴더 목록
POST   /api/tabs                {cwd | create: {root, name}, rows, cols, skip_permissions} 새 탭. create 면 Projects 안에 폴더를 만들어 연다
POST   /api/tabs/{id}/resume    {rows, cols} 이어서 띄우기. 보관 프로세스에 띄우지 못하면 503
POST   /api/tabs/{id}/relaunch  쉴 때 이어서 다시 띄우라고 표시한다. {ok}: 떠 있지 않으면 false. restart_server.ps1 -Tabs 가 부른다
DELETE /api/tabs/{id}           세션 끝내고 탭 닫기
POST   /api/tabs/{id}/send      {message, decisions: [{id, action, note, comments}]} 결정 저장 후 붙여넣기 전송. comments 는 카드 글의 한 부분에 단 코멘트 [{n, start, end, quote, before, after, text}]
POST   /api/tabs/{id}/clear     {decisions: [{id, action, note, comments}]} 결정을 패널에만 저장하고 /clear. 미처리 사안은 보류로. {held, tab}
POST   /api/tabs/{id}/model     {value} 그 탭에 고른 모델을 남긴다. 떠 있는 세션은 쉴 때 `--model <value>` 로 이어서 다시 띄운다(터미널에 /model 을 치면 전역 기본 모델까지 바뀐다). 받은 모델 목록에 없는 값이면 400
PUT    /api/tabs/{id}/draft     작성 중 초안 저장
POST   /api/tabs/{id}/records/retire {ref, reason} 기록 창의 폐기. 그 탭 프로젝트의 유효한 기록만, 아니면 400. 그 기록이 적용되는 탭들에 상태를 알린다
GET    /api/tabs/{id}/modules   {cwd, modules} 모듈 패널의 지도. 그 뒤 바뀐 것은 modules 알림으로
GET    /api/tabs/{id}/spec      {cwd, spec: {status: ok | none | error, spec, message}} 탭 프로젝트 루트의 spec.json(ProjectSpec). 그 뒤 바뀐 것은 spec 알림으로
POST   /api/tabs/{id}/spec      {op: edit, changes: [{path, old, new}]} | {op: add, path, expect, kind: component | do | dont, text} | {op: remove, path, expect} 스펙 패널에서 사용자가 고치거나 더하거나 지운 것을 spec.json 에 쓴다. {cwd, spec, path}. 화면이 본 뒤 바뀌었거나 스펙에 맞지 않으면 409 {error}
GET    /api/tabs/{id}/nets      {cwd, nets: {status: ok | none, diagrams: [{file, diagram | error}]}, recorder} 탭 프로젝트의 신경망 도면들(NnDiagrams)과 기록기 자리. 그 뒤 바뀐 것은 nets 알림으로
GET    /api/tabs/{id}/files/{path} 목업 라벨이 가리키는 프로젝트 안 파일. 프로젝트 밖, 점으로 시작하는 폴더나 파일, 없는 파일은 404

### WebSocket
/ws/events      서버 → 화면: {type: 'tab', tab} | {type: 'closed', id} | {type: 'modules', cwd, modules} | {type: 'spec', cwd, spec} | {type: 'nets', cwd, nets} | {type: 'usage', usage} | {type: 'models', models}
/ws/term/{id}   붙으면 남은 출력부터 보낸다. 화면 → 서버: {type: 'input', data} | {type: 'resize', rows, cols}
                입력이 들어오면 떠 있던 확인 알림을 내린다(AgentTab.acknowledge)

탭에 붙이는 MCP 서버는 이 서버와 같은 파이썬(sys.executable)으로 scripts/overseer_mcp.py 를 띄운다.
cli 는 OVERSEER_PORT, OVERSEER_DATA 를 환경에 넣는다. 자식 claude 의 훅이 이것으로 서버와 기록 폴더를 찾는다.

## 설계 이유

- 훅 기록은 파일 poll(POLL_INTERVAL)로 본다. 훅이 서버에 알리는 경로를 두지 않아 서버가 꺼져 있어도 기록은 쌓인다.
- 응답에 Cache-Control: no-store 를 붙인다. web/ 를 고치고 새로고침만 하면 반영된다.

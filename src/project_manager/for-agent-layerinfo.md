# for-agent-layerinfo.md

<!-- lnt:generated:start -->
## l0
- account_probe: CLI 계정의 사용 한도와 고를 수 있는 모델·에포트를 받아 오는 방법을 정의한 인터페이스
- agent_launch: CLI 세션을 띄울 실행 인자와 환경, 패널 장치(훅, MCP)를 붙이는 방법을 정의한 인터페이스
- agent_setup: CLI가 패널과 함께 쓸 준비가 됐는지 점검하고 갖추는 방법을 정의한 인터페이스
- capture_log: 탭의 훅 기록 파일을 받아 새로 붙은 사건을 돌려준다
- card_action: 사용자가 사안 카드에 내리는 처리의 종류를 나타내는 자료형
- conda_envs: 이 컴퓨터의 conda 환경 목록을 알려 준다
- director_record: 디렉터의 기록(목표, 기억, 경험, 설정)과 디렉터가 조직한 치프를 디렉터 폴더에 지킨다
- headless_dialect: 헤드리스 CLI에 넣을 입력 줄과 출력 줄의 뜻을 정의한 인터페이스
- headless_log: 헤드리스 CLI 의 출력 파일을 받아 새 사건과 진행 줄을 돌려준다
- hook_dialect: CLI 훅 입력과 터미널 창 제목을 패널 사건으로, 패널의 답을 훅 출력으로 바꾸는 규칙을 정의한 인터페이스
- install_layout: overseer 가 놓인 자리에서 화면, 규약, 실행 스크립트, 기록 폴더를 찾아 준다
- item: 사안 하나가 무엇인지 정한다
- launch_env: 프로젝트의 탭 실행 환경을 그 프로젝트 폴더에 지킨다
- module_map: 프로젝트의 모듈 지도를 lnt 에게서 받아 온다
- nn_diagrams: 프로젝트의 신경망 도면을 그 프로젝트 폴더에서 내준다
- panel_store: 이 컴퓨터의 패널 상태(탭과 탭에서 고른 모델, 보낸 메시지, 작성 중인 처리)를 지킨다
- pipe_process: 실행 명령을 받아 입력 통로와 출력 파일로 이어진 프로세스를 내준다
- project_finder: 새 세션을 열 수 있는 프로젝트 폴더를 찾아 준다
- project_journal: 프로젝트의 세션 이력(사안, 결정, 책임 변경)을 그 프로젝트 폴더에 지킨다
- project_key: 폴더가 어느 프로젝트인지 알아보는 이름표를 정한다
- project_spec: 프로젝트의 스펙과 목업 파일을 그 프로젝트 폴더에서 내주고, 고친 스펙을 지킨다
- pty_wire: 보관 프로세스와 패널 서버 사이에 오가는 메시지 모양과 연결 정보를 정한다
- record_store: 프로젝트의 영속 지식(결정 기록과 용어)을 지킨다
- tab_activity: 패널 탭 상태와 프로세스 목록을 받아 탭마다 일하는 중인지와 돌고 있는 셸 명령을 돌려준다
- transcript: CLI 대화 기록에서 턴의 입력, 응답, 고친 파일을 꺼내는 규칙을 정의한 인터페이스
- work_ledger: 디렉터가 치프에게 맡긴 작업, 치프가 연 태스크, 그 사이에 오갈 글을 작업 기록 폴더에 지킨다

## l1
- antigravity_cli: 패널과 CLI 사이 계약의 Antigravity CLI(agy) 구현
- archive_query: 결정 아카이브에 대한 물음을 받아 에이전트가 읽을 답 글을 돌려준다
- child_env: 서버의 환경 변수를 받아 자식 CLI 에 줄 환경을 돌려준다
- claude_code: 패널과 CLI 사이 계약의 Claude Code 구현
- item_decisions: 사용자가 사안에 내린 처리를 받아 세션 이력과 결정 아카이브에 남긴다
- item_splitter: 에이전트 응답을 사안 단위로 나눈다
- map_watcher: 화면이 연 프로젝트들의 모듈 지도를 최신으로 지킨다
- pty_link: 보관 프로세스에 붙어, 그 안의 터미널과 헤드리스 세션을 패널 서버에서 쓰게 한다
- pty_session: 공식 CLI 프로세스 하나를 터미널째로 붙잡는다
- reaction_stats: 디렉터 경험과 패널 카드 처리를 받아 사용자 반응의 수와 비율을 돌려준다
- turn_builder: 캡처 기록을 턴과 사안의 흐름으로 엮는다
- work_view: 작업 기록과 탭 상태를 받아 디렉터와 치프의 도구가 보일 글을 돌려준다

## l2
- agent_kinds: 에이전트 종류 이름을 받아 해당 CLI 공급자의 구현 묶음을 돌려준다
- agent_tab: 사용자의 처리와 CLI 의 출력을 받아 세션 탭 하나의 상태를 내준다
- capture_hook: CLI 훅으로 들어온 사건을 패널 기록으로 남긴다
- chief_mcp: 치프 세션에게 맡은 작업, 태스크 열기와 이어서 보내기, 디렉터 보고를 MCP 도구로 내준다
- director_mcp: 디렉터 세션에게 자기 기록, 치프 조직과 작업 맡기기, 사용자 반응 통계를 MCP 도구로 내준다
- headless_agent: 보관 프로세스 연결을 받아 헤드리스 CLI 세션 하나를 띄우고 글을 넣고 턴의 결과를 돌려준다
- overseer_mcp: 에이전트에게 결정 아카이브를 읽기 전용으로 내주고, 프로젝트 스펙을 읽고 고치게 한다
- pty_host: 패널 서버가 꺼져도 탭들의 CLI 터미널과 치프·태스크의 헤드리스 CLI 를 열어 둔다

## l3
- account_watcher: CLI 계정마다 사용량과 모델 목록을 최신으로 지키고, 고른 모델과 에포트를 받는지 알려 준다
- director_tab: 디렉터 설정과 기록을 받아, 설정대로 돌고 쉬는 동안 경험을 정리하며 맥락을 비워도 대화가 이어지고 치프 보고를 새 입력으로 받는 디렉터 세션 탭을 내준다
- hook_installer: 에이전트 CLI 마다 패널과 함께 쓸 준비를 갖추고 풀며 점검한다
- tab_manager: 프로젝트 폴더를 받아 그 폴더에 하나뿐인 탭을 돌려준다
- work_dispatcher: 작업 기록을 받아 치프·태스크 세션을 띄우고 내리며, 글을 받는 세션에 넣고 턴의 결과를 작업 기록에 남긴다

## l4
- overseer_server: 패널 화면과 탭들을 잇는다
<!-- lnt:generated:end -->

## Notes


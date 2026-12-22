// 오버시어 페이지가 그리는 예시. 서버에 디렉터 세션이 생기기 전까지는 라이브 화면에서도 이 예시를 보인다
// units: 맨 윗줄에 나란히 놓이는 같은 레벨의 카드(디렉터, 팩토리). 왼쪽부터 이 순서다
// 경험(experience) 하나는 작업 지시 하나의 기록이다. goal: 그 지시의 목표, chief: 담당 치프, result: 결과, reaction: 사용자 반응. 최근 것이 앞에 온다
//   reaction.kind 는 pos(긍정), neg(부정), none(뚜렷한 반응 없음. 눈에 띄는 문제나 장점 없이 잘 된 것으로 본다), late(그때는 반응 없다가 나중에 반려하거나 다시 시킴)
// 기억(memory)은 경험들에서 얻은 사용자 경향. kind 는 value(추구하는 가치), pos(긍정 반응), neg(부정 반응), late(나중에 반려)
// name 은 화면에 쓰지 않고 라벨 툴팁에만 보인다
// goals 는 그 포지션의 목표. 라벨을 누르면 뜨는 풍선에 번호를 붙여 보인다. 목표를 아직 정하지 않은 포지션은 role(맡은 일)을 대신 보인다
// 기억, 경험(experience), 치프, 스케쥴은 카드 안에 들어간다. 디렉터 세션과 주고받는 것은 카드 아래 커맨드 패널에서 한다
// 팩토리 카드 아래에는 태스크 세션(tasks)이, 그 아래에 태스크 세션 타입(types)이 온다. 없으면 비어 있다
// tasks 는 패널 서버의 작업 기록(/api/work 의 tasks)과 같은 모양이다. 서버가 있으면 그것으로 바꾼다
//   status: open(진행 중), reported(보고함), closed(닫힘). state: 세션 상태 working, waiting, idle, off
window.MOCK_OVERSEER = {
  units: [
    {
      key: 'director', label: 'DIRECTOR',
      name: '디렉터',
      goals: [
        '사용자의 여러 지시를 작업의 성격, 내용에 따라 구분하고 걸맞는 치프 세션을 생성 및 관리한다',
        '사용자 대화, 치프 세션의 보고를 종합해서 사용자에게 자연스러운 한국어로 보고한다',
      ],
      // 디렉터 세션은 늘 떠 있다. 카드 머리에서 고르는 모델(/model 값)과 에포트. 모델 목록과 단계는 CLI 가 알려 준 것(app.js 의 models)
      agent: 'claude', model: 'opus', effort: 'high',
      // 카드 안 아이콘 단추. 이 순서대로 놓인다(overseer-page.js 의 OV_TOOLS)
      // 기억과 경험: 기억(memory)과 경험(experience), 작업: 하위 치프 목록(chiefs), 스케쥴러: 반복 작업과 서버 알림(schedules)
      tools: ['memory', 'work', 'schedule'],
      // 디렉터 아래의 치프. status 는 탭 점과 같은 값(working, waiting, idle), tasks 는 그 치프가 쓰는 태스크 세션 수
      chiefs: [
        { name: 'fishmathpics 그림', project: 'fishmathpics', status: 'working', doing: '문제집 그림을 만들 때 글꼴을 한 번만 읽게 고치는 중', tasks: 2 },
        { name: 'math-engine 문제 생성', project: 'math-engine', status: 'waiting', doing: '분수 표기 규칙을 사용자에게 묻고 기다리는 중', tasks: 1 },
        { name: '오버시어 패널', project: 'project-manager', status: 'working', doing: '오버시어 페이지 레이아웃', tasks: 1 },
        { name: 'mathgate 서버', project: 'mathgate', status: 'idle', doing: '맡은 일 없음', tasks: 0 },
      ],
      // 등록된 반복 작업(repeat)과 서버 알림(alert). when: 언제, what: 무엇을
      schedules: [
        { kind: 'repeat', when: '매일 09:00', what: '밤사이 치프들이 올린 보고를 모아 디렉터 카드로 올린다' },
        { kind: 'alert', when: '주간 사용 한도 80% 넘으면', what: '디스코드로 알린다' },
        { kind: 'repeat', when: '매주 월 10:00', what: '아비터에게 지난주 경험 정리를 맡긴다' },
      ],
      memory: [
        { kind: 'value', line: '빨리 끝내는 것보다 확인된 결과를 앞세운다' },
        { kind: 'pos', line: '한 번에 다 만들기보다 단계마다 화면을 보이며 나아가는 것을 좋게 본다' },
        { kind: 'neg', line: '교과서와 다른 표기는 계산이 맞아도 되돌린다' },
        { kind: 'late', line: '테스트 없이 끝났다고 보고한 수정은 나중에 다시 하게 된다' },
      ],
      experience: [
        {
          at: '2026-12-19', goal: '문제집 하나의 그림 생성 시간을 재고 느린 단계를 찾는다', chief: 'fishmathpics 그림',
          result: '그림 48장에 6분 12초가 걸렸고, 그중 4분 40초를 글꼴을 매번 다시 읽는 데 썼다',
          reaction: { kind: 'none', text: '' },
        },
        {
          at: '2026-12-18', goal: '분수 문제의 표기를 정한다', chief: 'math-engine 문제 생성',
          result: '대분수를 가분수로 바꿔 내도록 고쳤다',
          reaction: { kind: 'neg', text: '교과서는 대분수로 쓴다며 되돌리라고 했다' },
        },
        {
          at: '2026-12-17', goal: '오버시어 페이지에 디렉터 카드를 만든다', chief: '오버시어 패널',
          result: '카드와 경험 목록을 만들고 단계마다 화면을 보였다',
          reaction: { kind: 'pos', text: '하나씩 보여 주며 진행하는 게 좋다고 했다' },
        },
        {
          at: '2026-12-15', goal: 'mathgate 로그인이 풀리는 오류를 고친다', chief: 'mathgate 서버',
          result: '세션 만료 시간을 고치고 끝났다고 보고했다',
          reaction: { kind: 'late', text: '그때는 반응이 없었다. 이틀 뒤 같은 오류가 다시 나서 다시 시켰다' },
        },
      ],
    },
    {
      key: 'factory', label: 'FACTORY',
      name: '팩토리',
      role: '치프의 작업 오케스트레이션 과정에서 필요한 태스크 세션을 공급하는 공급자 역할을 담당한다',
      tasks: [
        {
          id: 'T-7', chief: 'fishmathpics 그림', job: 'J-4', project: 'D:\\Projects\\fishmathpics', status: 'open', state: 'working',
          instruction: '문제집 그림을 만들 때 글꼴 파일을 그림마다 다시 읽는다. 한 번 읽어 두고 같이 쓰도록 고치고, 그림 48장 생성 시간을 고치기 전과 견줘 보고한다.',
          at: '2026-12-20T06:40:00+00:00', updated: '2026-12-20T06:40:00+00:00', reports: [], followups: [],
        },
        {
          id: 'T-6', chief: 'fishmathpics 그림', job: 'J-4', project: 'D:\\Projects\\math-renderer', status: 'open', state: 'waiting',
          instruction: 'fishmathpics 가 넘기는 글꼴 객체를 그대로 받을 수 있는지 렌더러 쪽 입력을 확인한다. 고칠 것이 있으면 고치기 전에 보고한다.',
          at: '2026-12-20T06:41:00+00:00', updated: '2026-12-20T06:41:00+00:00', reports: [], followups: [],
        },
        {
          id: 'T-5', chief: '오버시어 패널', job: 'J-3', project: 'C:\\Projects\\project-manager', status: 'open', state: 'working',
          instruction: '오버시어 페이지의 팩토리 카드를 작업 기록으로 그린다.',
          at: '2026-12-20T06:20:00+00:00', updated: '2026-12-20T06:35:00+00:00',
          reports: [{ at: '2026-12-20T06:31:00+00:00', text: '상태: 끝남\n한 일: 태스크 칸을 그렸다\n남은 것: 닫힌 태스크가 많을 때 줄이는 방법', error: false }],
          followups: [{ at: '2026-12-20T06:35:00+00:00', text: '닫힌 것은 최근 것만 보이게 한다.' }],
        },
        {
          id: 'T-4', chief: 'math-engine 문제 생성', job: 'J-2', project: 'D:\\Projects\\math-engine', status: 'reported', state: 'off',
          instruction: '분수 문제를 대분수로 낼지 가분수로 낼지 정하는 곳을 찾아 지금 규칙을 정리한다.',
          at: '2026-12-20T05:10:00+00:00', updated: '2026-12-20T05:22:00+00:00',
          reports: [{ at: '2026-12-20T05:22:00+00:00', text: '상태: 끝남\n한 일: 표기 규칙은 한 곳에서 정한다. 지금은 가분수로 낸다\n남은 것: 어느 쪽으로 낼지는 사용자 결정', error: false }],
          followups: [],
        },
        {
          id: 'T-2', chief: 'mathgate 서버', job: 'J-1', project: 'D:\\Projects\\mathgate', status: 'closed', state: 'off',
          instruction: '로그인 세션이 30분 만에 풀리는 원인을 찾아 고친다.',
          at: '2026-12-19T08:00:00+00:00', updated: '2026-12-19T08:30:00+00:00',
          reports: [{ at: '2026-12-19T08:28:00+00:00', text: '상태: 끝남\n한 일: 쿠키 만료를 세션 설정과 맞췄다', error: false }],
          followups: [],
        },
        {
          id: 'T-1', chief: 'mathgate 서버', job: 'J-1', project: 'D:\\Projects\\gatesplan-auth', status: 'closed', state: 'off',
          instruction: '인증 서버가 내주는 세션 만료 값을 확인한다.',
          at: '2026-12-19T07:40:00+00:00', updated: '2026-12-19T07:55:00+00:00',
          reports: [{ at: '2026-12-19T07:52:00+00:00', text: '세션이 끊겨 다시 띄웠지만 다시 끊겼다', error: true }],
          followups: [],
        },
      ],
      // 팩토리가 만들 수 있는 태스크 세션 타입. agent: 띄울 에이전트, experience: 쌓인 경험 수, running: 지금 떠 있는 세션 수
      types: [
        { key: 'layout', name: '화면 레이아웃', role: '패널 화면의 배치와 스타일을 고친다', agent: 'claude', experience: 12, running: 0 },
        { key: 'server-api', name: '서버 API', role: '패널 서버에 요청 경로를 더하고 고친다', agent: 'claude', experience: 7, running: 1 },
        { key: 'test', name: '테스트 작성', role: '고친 모듈의 테스트를 쓰고 돌린다', agent: 'claude', experience: 9, running: 0 },
        { key: 'verify', name: '결과 검수', role: '다른 세션이 끝낸 일을 테스트와 화면으로 확인한다', agent: 'claude', experience: 4, running: 0 },
        { key: 'research', name: '자료 조사', role: '논문과 문서를 찾아 근거를 정리한다', agent: 'claude', experience: 15, running: 0 },
        { key: 'docs', name: '문서 정리', role: '개발계획과 규약 문서를 지금 코드에 맞춘다', agent: 'codex', experience: 3, running: 0 },
        { key: 'release', name: '커밋·릴리스', role: '변경을 나눠 커밋하고 판을 올린다', agent: 'claude', experience: 6, running: 0 },
        { key: 'refactor', name: '리팩터링', role: '동작은 그대로 두고 모듈 경계를 정리한다', agent: 'codex', experience: 2, running: 0 },
      ],
    },
  ],
};

// 오버시어 페이지. 헤더의 OVERSEER 라벨을 누르면 탭 화면 대신 열린다
// 맨 윗줄에 같은 레벨의 카드(디렉터, 팩토리)가 나란히 놓인다
// 디렉터 카드 안의 아이콘 단추가 기억과 경험, 치프 목록, 스케쥴러를 카드 안에 펼친다
// 디렉터 카드 아래에는 디렉터 세션의 커맨드 패널이 온다. app.js 가 탭 화면의 커맨드 패널(#main)을 그 자리(#ov-cmd)로 옮겨 그린다
// 팩토리 카드 아래에는 태스크 세션 칸이 깔린다. 목업에서는 그 아래에 태스크 세션 타입 칸(예시)도 깔린다
// app.js 보다 먼저 읽힌다. app.js 의 전역(esc)은 함수 안에서만 쓴다
// 예시(mock-overseer.js)를 바탕으로 그린다. 패널 서버가 디렉터 기록을 내주면 디렉터 카드의 목표, 모델·에포트, 기억, 경험, 치프는 그것으로 바꾼다
// 치프 목록은 서버의 작업 기록(/api/work)으로 그린다: 치프마다 상태, 지금 하는 작업, 진행 중인 작업과 태스크 수
// 치프 줄을 누르면 그 아래에 맡은 일, 작업, 태스크, 세션 진행이 펼쳐진다
// 팩토리 카드와 태스크 세션 칸은 서버의 작업 기록으로 그린다. 칸 하나가 치프가 연 태스크 세션 하나다
// 스케쥴러는 아직 서버에 이어지지 않아 예시 그대로다. 태스크 세션 타입은 서버에 없어 서버의 작업 기록을 그릴 때는 빼고 그린다

const OV = {
  // 펼친 경험 줄. '카드 key:번호'
  open: new Set(),
  // 펼친 태스크 세션 타입. 한 번에 하나
  type: null,
  // 펼친 태스크 세션 칸(T-n). 한 번에 하나
  task: null,
  // 입력칸에 쓰던 글. 다시 그려도 남는다. { 칸 이름: 글 }. 스케쥴러 등록 칸은 'sched:카드 key:칸'
  draft: {},
  // 카드마다 켠 아이콘 단추. { 카드 key: Set(단추 key) }. 처음에는 모두 꺼져 있다
  tools: {},
  // 목표 풍선을 띄운 카드 key. 카드 라벨(DIRECTOR 등)을 누르면 뜨고, 다른 곳을 누르거나 Esc 로 닫는다
  role: null,
  // 카드마다 고른 모델과 에포트. { 카드 key: {model, effort} }. 처음에는 카드 데이터의 값
  pick: {},
  // 모델·에포트 고르는 창을 연 카드 key. 다른 곳을 누르거나 Esc 로 닫는다
  menu: null,
  // 서버가 내준 디렉터 기록 {goals, settings, memory, experience, chiefs}. 받지 못했으면(목업, 서버를 다시 띄우기 전) null 이고 예시를 그린다
  live: null,
  // 서버가 내준 작업 {hold, busy, chiefs, jobs, tasks}. 받지 못했으면 null 이고 치프는 디렉터 기록의 이름과 설정만 그린다
  work: null,
  // 펼친 치프 이름. 한 번에 하나
  chief: null,
  // 펼친 작업 번호들
  jobs: new Set(),
  // 진행을 보는 세션 { key: 'chief:이름' | 'task:T-n', entries }. 한 번에 하나
  log: null,
};

// 에포트 단계, 낮은 것부터. 모델 목록에 단계가 없으면(에포트 단계를 싣기 전의 서버) 이 다섯을 다 보인다
const OV_EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max'];
// 카드 안 아이콘 단추. 카드 데이터의 tools 에 적힌 순서대로 놓인다. 누를 때마다 켜고 끄고, 여럿을 함께 켤 수 있다
// 기억과 경험: 기억(사용자 경향), 그 아래 경험(작업 지시마다 하나)을 펼친다. 작업: 하위 치프 전체 목록. 스케쥴러: 반복 작업과 서버 알림 목록과 등록 칸
const OV_SVG = body => `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
const OV_TOOLS = {
  // 기억: 쌓인 층
  memory: ['기억과 경험', OV_SVG('<path d="M12 3 3 7.5 12 12l9-4.5z"/><path d="m3 12 9 4.5 9-4.5"/><path d="m3 16.5 9 4.5 9-4.5"/>')],
  // 작업: 체크한 클립보드
  work: ['작업', OV_SVG('<rect x="8" y="2.5" width="8" height="4" rx="1"/><path d="M16 4.5h2a2 2 0 0 1 2 2V19a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6.5a2 2 0 0 1 2-2h2"/><path d="m9 13.5 2 2 4-4"/>')],
  // 스케쥴러: 달력과 시계
  schedule: ['스케쥴러', OV_SVG('<path d="M20 11V6a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h6"/><path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 9.5h17"/><circle cx="17.5" cy="17.5" r="4"/><path d="M17.5 15.8v1.9l1.2.8"/>')],
};
// 경험의 사용자 반응. none 은 뚜렷한 반응이 없던 것으로, 눈에 띄는 문제나 장점 없이 잘 된 것으로 본다
const OV_REACT = { pos: '긍정 반응', neg: '부정 반응', none: '반응 없음', late: '나중에 반려' };
// 기억(사용자 경향)의 종류
const OV_MEMORY = { value: '추구하는 가치', pos: '긍정 반응', neg: '부정 반응', late: '나중에 반려' };
// 서버에 이어지지 않아 예시를 보이는 곳에 붙는 표시
const OV_SAMPLE = '<span class="ov-sample" title="아직 서버에 이어지지 않아 예시를 보인다">예시</span>';
// 태스크 세션 타입 그리드의 한 칸 높이와 칸 사이. style.css 의 .ov-types 와 같다. 하나를 고치면 다른 쪽도 고친다
const OV_ROW = 40, OV_GAP = 8;

// 디렉터 기록과 작업을 서버에서 받는다. 페이지를 열 때와 서버가 바뀌었다고 알릴 때. 서버가 이 경로를 모르면 예시를 그대로 둔다
async function ovLoad() {
  if (!LIVE) return;
  try {
    const res = await fetch('/api/director');
    OV.live = res.ok ? await res.json() : null;
  } catch {
    OV.live = null;
  }
  await ovWorkLoad();
}

// 작업만 다시 받는다. 서버가 작업이 바뀌었다고 알릴 때. 진행을 보던 세션이 있으면 그것도 다시 받는다
async function ovWorkLoad() {
  if (!LIVE) return;
  try {
    const res = await fetch('/api/work');
    OV.work = res.ok ? await res.json() : null;
  } catch {
    OV.work = null;
  }
  if (OV.log) await ovLogLoad(OV.log.key);
  if (!document.getElementById('ov-page').hidden) renderOverseer();
}

async function ovLogLoad(key) {
  try {
    const res = await fetch(`/api/work/log?key=${encodeURIComponent(key)}`);
    const data = res.ok ? await res.json() : null;
    if (OV.log && OV.log.key === key) OV.log.entries = data ? data.entries : [];
  } catch {
    if (OV.log && OV.log.key === key) OV.log.entries = [];
  }
}

// 예시 카드에 서버가 내준 디렉터 기록과 작업 기록을 덮는다. 받은 것이 없으면 예시 그대로
function ovUnits(data) {
  const d = OV.live;
  return data.units.map(u => {
    if (u.key === 'factory') return OV.work ? { ...u, live: true, tasks: OV.work.tasks, types: null } : u;
    if (u.key !== 'director' || !d) return u;
    return {
      ...u, live: true, goals: d.goals, model: d.settings.model, effort: d.settings.effort,
      memory: d.memory, experience: d.experience, chiefs: OV.work ? OV.work.chiefs : d.chiefs,
    };
  });
}

// 페이지 뼈대. 카드 줄과 디렉터 커맨드 패널 자리는 한 번만 만든다. 다시 그릴 때는 카드 쪽만 바꿔
// 그 자리로 옮겨 온 커맨드 패널과 터미널 창(app.js 의 placePanes)이 지워지지 않게 한다
function ovSkeleton() {
  const el = document.getElementById('ov-page');
  if (!el.querySelector(':scope > .ov-col')) el.insertAdjacentHTML('afterbegin', '<div class="ov-col"><div class="ov-units" id="ov-units"></div></div>');
  return document.getElementById('ov-units');
}

// 카드 하나의 자리. 디렉터 자리에는 카드 아래에 커맨드 패널 자리(#ov-cmd)가 붙는다
function ovSlot(key) {
  const box = ovSkeleton();
  let slot = box.querySelector(`:scope > [data-ov-key="${CSS.escape(key)}"]`);
  if (!slot) {
    box.insertAdjacentHTML('beforeend', `<div class="ov-unit u-${esc(key)}" data-ov-key="${esc(key)}"><div class="ov-unit-top"></div>${key === 'director' ? '<div class="ov-cmd" id="ov-cmd"></div>' : ''}</div>`);
    slot = box.lastElementChild;
  }
  return slot;
}

// 디렉터 커맨드 패널 자리. app.js 가 커맨드 패널을 옮겨 넣는다
function ovCmdHost() {
  return ovSlot('director').querySelector('#ov-cmd');
}

function renderOverseer() {
  const data = window.MOCK_OVERSEER;
  const el = document.getElementById('ov-page');
  if (!data) { ovSkeleton().innerHTML = '<div class="ov-empty">오버시어 페이지 · 아직 비어 있음</div>'; return; }
  ovUnits(data).forEach(u => { ovSlot(u.key).querySelector('.ov-unit-top').innerHTML = ovUnit(u); });
  ovFitTypes();
}

// 같은 레벨 카드 하나. 아이콘 단추와 단추가 여는 것(기억과 경험, 치프 목록, 스케쥴러)은 카드 안에 단추 순서대로 쌓인다
// 아이콘 단추가 있는 카드는 단추를 켜야 그 내용이 보인다. 단추가 없는 카드는 가진 것을 늘 보인다
// 카드 이름은 라벨(DIRECTOR 등)로 대신하고, 목표(없으면 맡은 일)는 라벨을 누르면 풍선으로 뜬다
// 태스크 세션이 있는 카드(팩토리)는 카드 안에 상태별 수를, 카드 아래에 태스크 세션 칸을 놓는다. 그 아래에 태스크 세션 타입
function ovUnit(u) {
  const types = u.types;
  const on = OV.tools[u.key] ||= new Set();
  const shows = k => u.tools ? u.tools.includes(k) && on.has(k) : true;
  const parts = {
    memory: () => u.memory || u.experience ? ovMemory(u) : '',
    work: () => u.chiefs ? ovChiefs(u) : '',
    schedule: () => u.schedules ? ovSchedules(u) : '',
  };
  const order = u.tools || Object.keys(parts);
  const shown = order.filter(k => parts[k] && shows(k)).map(k => parts[k]()).join('');
  return `
    <section class="ov-card">
      <div class="meta"><button class="kind ov-label ${OV.role === u.key ? 'on' : ''}" type="button" data-ov-role="${esc(u.key)}" aria-expanded="${OV.role === u.key}" title="${esc(u.name)} · 눌러서 ${u.goals ? '목표' : '맡은 일'} 보기">${esc(u.label)}</button>${u.agent ? ovModel(u) : ''}<span class="spacer"></span>${u.live ? '' : OV_SAMPLE}</div>
      ${OV.role === u.key ? `<div class="ov-role-tip" role="tooltip">${u.goals ? `<div class="ov-tip-head">목표</div><ol class="ov-goals">${u.goals.map(g => `<li>${esc(g)}</li>`).join('')}</ol>` : `<div class="ov-tip-head">맡은 일</div>${esc(u.role)}`}</div>` : ''}
      ${u.tools ? `<div class="ov-tools">${u.tools.filter(k => OV_TOOLS[k]).map(k => `<button class="ov-tool ${on.has(k) ? 'on' : ''}" type="button" data-ov-tool="${esc(k)}" data-ov-unit="${esc(u.key)}" aria-pressed="${on.has(k)}">${OV_TOOLS[k][1]}<span>${esc(OV_TOOLS[k][0])}</span></button>`).join('')}</div>` : ''}
      ${shown ? `<div class="ov-parts">${shown}</div>` : ''}
      ${u.tasks ? ovTaskStats(u.tasks) : ''}
    </section>
    ${u.tasks ? ovTaskCards(u.tasks) : ''}
    ${types ? `<div class="ov-sub-head">태스크 세션 타입<b>${types.length}</b></div>
    <div class="ov-types">${types.map(ovType).join('')}</div>` : ''}`;
}

// 모델·에포트: 카드 머리의 라벨 옆. 누르면 모델(왼쪽)과 그 모델이 받는 에포트(오른쪽)를 고르는 창이 열린다
// 목록은 CLI 가 알려 준 것(app.js 의 models, isAlias, modelLabel). 서버의 디렉터 기록이 있으면 고른 값을 설정에 쓰고, 없으면 화면에만 남는다
function ovModel(u) {
  const pick = u.live ? OV.live.settings : (OV.pick[u.key] ||= { model: u.model, effort: u.effort });
  const list = models[u.agent]?.models || [];
  const m = list.find(x => x.value === pick.model);
  const levels = ovLevels(m);
  const effort = ovEffort(levels, pick.effort);
  const label = `${m ? modelLabel(list, m) : pick.model}${effort ? ` · ${effort}` : ''}`;
  const open = OV.menu === u.key && list.length;
  const row = x => `<button type="button" role="menuitemradio" aria-checked="${x === m}" class="${x === m ? 'on' : ''}" data-ov-model="${esc(x.value)}" data-ov-unit="${esc(u.key)}"
      title="${esc(x.description || '')}"><span>${esc(modelLabel(list, x))}</span></button>`;
  const pinned = list.filter(x => !isAlias(x));
  const menu = open ? `<div class="ov-model-menu" role="menu">
    <div class="ov-mm-col ov-mm-models"><div class="ov-mm-head">모델</div>${list.filter(isAlias).map(row).join('')}${
      pinned.length ? `<div class="mm-group">버전 지정</div>${pinned.map(row).join('')}` : ''}</div>
    <div class="ov-mm-col"><div class="ov-mm-head">에포트</div>${levels.length ? levels.map(x => `<button type="button" role="menuitemradio" aria-checked="${x === effort}" class="${x === effort ? 'on' : ''}" data-ov-effort="${esc(x)}" data-ov-unit="${esc(u.key)}"><span>${esc(x)}</span></button>`).join('')
      : '<div class="ov-mm-none">이 모델은 에포트를 고르지 않는다</div>'}</div>
  </div>` : '';
  const why = list.length ? (u.live ? '모델과 에포트 고르기 · 디렉터 설정에 쓴다' : '모델과 에포트 고르기 · 서버에 이어지지 않아 화면에만 남는다') : `모델 목록을 아직 받지 못했다${models[u.agent]?.message ? `: ${models[u.agent].message}` : ''}`;
  return `<span class="ov-model-wrap"><button class="ov-model ${open ? 'on' : ''}" type="button" data-ov-menu="${esc(u.key)}" aria-expanded="${!!open}" ${list.length ? '' : 'disabled'}
    title="${esc(why)}">${esc(label)} ▾</button>${menu}</span>`;
}
// 모델이 받는 에포트 단계. 단계를 모르면(목록에 칸이 없으면) 다섯을 다 보인다
const ovLevels = m => !m ? [] : Array.isArray(m.efforts) ? m.efforts : OV_EFFORTS;
// 고른 에포트를 그 모델이 받지 않으면 받는 단계 중 고른 것보다 낮은 것 가운데 가장 높은 것. 고른 값은 그대로 두어 모델을 되돌리면 돌아온다
// 고른 에포트가 없으면(CLI 기본) 빈 글
function ovEffort(levels, want) {
  if (!levels.length || !want) return '';
  if (levels.includes(want)) return want;
  const rank = x => OV_EFFORTS.indexOf(x);
  return levels.filter(x => rank(x) < rank(want)).at(-1) || levels[0];
}

// 기억과 경험: 위에 기억(경험들에서 얻은 사용자 경향)이 한 줄씩, 아래에 경험(작업 지시 하나의 기록)이 한 줄씩
// 경험 줄을 누르면 담당 치프, 결과, 사용자 반응이 펼쳐진다
function ovMemory(u) {
  const mem = u.memory || [], exp = u.experience || [];
  return `<div class="ov-sub-head">기억<b>${mem.length}</b></div>
  ${mem.length ? `<ol class="ov-list">${mem.map(m => `<li class="ov-mem k-${esc(m.kind)}"><span class="ov-mem-kind">${esc(OV_MEMORY[m.kind] || m.kind)}</span><span class="ov-mem-line">${esc(m.line)}</span></li>`).join('')}</ol>`
    : '<div class="ov-none">아직 정리한 기억이 없다</div>'}
  <div class="ov-sub-head">경험<b>${exp.length}</b></div>
  ${exp.length ? `<ol class="ov-exp">${exp.map((x, i) => ovExp(u.key, x, i)).join('')}</ol>` : '<div class="ov-none">아직 남긴 경험이 없다</div>'}`;
}

// 작업: 하위 치프 전체 목록. 한 줄에 상태, 이름, 지금 하는 작업(없으면 맡은 일), 진행 중인 작업과 태스크 수
// 예시는 서버 없이 그리는 모양 그대로. 서버의 작업 기록이 없으면 이름과 설정(모델, 에포트)만 그린다
// 치프 상태: working 턴을 도는 중, waiting 맡은 일이 있지만 보고나 차례를 기다림, idle 맡은 일 없이 떠 있음, off 내려 있음
const OV_CHIEF_STATE = { working: '일하는 중', waiting: '기다리는 중', idle: '쉬는 중', off: '내려 있음' };
function ovChiefs(u) {
  const list = models[u.agent]?.models || [];
  const opt = c => { const m = list.find(x => x.value === c.model); return `${m ? modelLabel(list, m) : c.model}${c.effort ? ` · ${c.effort}` : ''}`; };
  const live = u.live && OV.work;
  const row = c => {
    if (live) {
      const open = OV.chief === c.name;
      const dot = c.status === 'off' ? 'exited' : c.status;
      return `<li class="ov-chief live ${open ? 'open' : ''}" data-ov-chief="${esc(c.name)}" role="button" tabindex="0" aria-expanded="${open}" title="${esc(OV_CHIEF_STATE[c.status] || c.status)} · ${esc(opt(c))}">
        <span class="dot ${esc(dot)}"></span><span class="ov-chief-name">${esc(c.name)}</span>
        <span class="ov-chief-doing">${c.job ? `<b class="ov-job-id">${esc(c.job)}</b> ${esc(c.doing)}` : esc(c.duty || '맡은 일이 적히지 않았다')}</span>
        <span class="ov-chief-tasks">작업 ${c.jobs} · 태스크 ${c.tasks}</span></li>${open ? ovChiefDetail(c, opt(c)) : ''}`;
    }
    return c.doing === undefined
      ? `<li class="ov-chief"><span class="ov-chief-name">${esc(c.name)}</span><span class="spacer"></span><span class="ov-chief-tasks">${esc(opt(c))}</span></li>`
      : `<li class="ov-chief" title="${esc(c.project)}"><span class="dot ${esc(c.status)}"></span><span class="ov-chief-name">${esc(c.name)}</span><span class="ov-chief-doing">${esc(c.doing)}</span><span class="ov-chief-tasks">태스크 ${c.tasks}</span></li>`;
  };
  const hold = live && OV.work.hold ? '<span class="ov-hold" title="전체 재시작을 기다리느라 새 세션과 글 넣기를 멈췄다">멈춤</span>' : '';
  const root = live && OV.work.root ? `<span class="ov-root" title="치프 세션이 뜨는 폴더">${esc(OV.work.root)}</span>` : '';
  return `<div class="ov-sub-head">치프<b>${u.chiefs.length}</b>${root}${hold}</div>
  ${u.chiefs.length ? `<ol class="ov-list">${u.chiefs.map(row).join('')}</ol>` : '<div class="ov-none">아직 조직한 치프가 없다</div>'}`;
}

// 작업 기록의 시각(UTC ISO)을 이 컴퓨터 시각으로. date 면 월-일 시:분, 아니면 시:분
function ovTime(at, date) {
  const d = new Date(at);
  if (isNaN(d)) return String(at || '');
  const p = n => String(n).padStart(2, '0');
  return `${date ? `${p(d.getMonth() + 1)}-${p(d.getDate())} ` : ''}${p(d.getHours())}:${p(d.getMinutes())}`;
}

const OV_JOB_STATE = { open: '진행 중', reported: '보고함' };
const OV_TASK_STATE = { open: '진행 중', reported: '보고함', closed: '닫힘' };
const OV_REPORT = { done: '끝남', blocked: '막힘', question: '물을 것 있음' };

// 치프 하나를 펼친 것: 맡은 일과 설정, 그 치프의 작업(최근 것부터), 세션 진행
function ovChiefDetail(c, opt) {
  const jobs = OV.work.jobs.filter(j => j.chief === c.name);
  const key = `chief:${c.name}`;
  return `<li class="ov-chief-detail">
    <dl class="ov-x-body"><dt>맡은 일</dt><dd>${esc(c.duty || '맡은 일이 적히지 않았다')}</dd><dt>설정</dt><dd>${esc(opt)}</dd><dt>상태</dt><dd>${esc(OV_CHIEF_STATE[c.status] || c.status)}</dd></dl>
    <div class="ov-sub-head">작업<b>${jobs.length}</b><button type="button" class="ov-log-btn ${OV.log?.key === key ? 'on' : ''}" data-ov-log="${esc(key)}">치프 세션 진행</button></div>
    ${OV.log?.key === key ? ovLog(OV.log) : ''}
    ${jobs.length ? `<ol class="ov-jobs">${jobs.slice(0, 30).map(ovJob).join('')}</ol>` : '<div class="ov-none">맡은 작업이 없다</div>'}
  </li>`;
}

// 작업 한 줄: 번호, 상태, 지시. 펼치면 이어서 한 지시, 보고, 태스크
function ovJob(j) {
  const open = OV.jobs.has(j.id);
  const tasks = OV.work.tasks.filter(t => t.job === j.id);
  const last = j.reports[j.reports.length - 1];
  return `<li class="ov-job s-${esc(j.status)} ${open ? 'open' : ''}">
    <button class="ov-x-line" type="button" data-ov-job="${esc(j.id)}" aria-expanded="${open}">
      <b class="ov-job-id">${esc(j.id)}</b><span class="ov-job-state">${esc(last && j.status === 'reported' ? OV_REPORT[last.status] || last.status : OV_JOB_STATE[j.status] || j.status)}</span>
      <span class="ov-x-text">${esc(j.instruction)}</span><span class="ov-x-at">${esc(ovTime(j.at, true))}</span>
    </button>
    ${open ? `<div class="ov-job-body">
      <div class="ov-msg"><div class="ov-msg-head">디렉터 지시</div><div class="ov-msg-text">${esc(j.instruction)}</div></div>
      ${ovThread(j.followups, j.reports, f => ['디렉터 이어서', ''], r => [`치프 보고 · ${OV_REPORT[r.status] || r.status}`, r.status === 'done' ? '' : 'warn'])}
      ${tasks.length ? `<ol class="ov-tasks">${tasks.map(ovTask).join('')}</ol>` : ''}
    </div>` : ''}
  </li>`;
}

// 이어서 한 지시와 보고를 시각 순으로 잇는다
function ovThread(follows, reports, followHead, reportHead) {
  const rows = [...follows.map(f => ({ ...f, head: followHead(f) })), ...reports.map(r => ({ ...r, head: reportHead(r) }))]
    .sort((a, b) => String(a.at).localeCompare(String(b.at)));
  return rows.map(r => `<div class="ov-msg ${esc(r.head[1])}"><div class="ov-msg-head">${esc(r.head[0])}<span>${esc(ovTime(r.at))}</span></div><div class="ov-msg-text">${esc(r.text)}</div></div>`).join('');
}

// 태스크 한 줄: 상태 점, 번호, 프로젝트, 상태. 진행 단추로 그 세션의 진행을 펼친다
function ovTask(t) {
  const key = `task:${t.id}`;
  const dot = { working: 'working', waiting: 'waiting', idle: 'idle', off: 'exited' }[t.state] || 'idle';
  const project = String(t.project).split(/[\\/]/).filter(Boolean).pop();
  return `<li class="ov-task s-${esc(t.status)}">
    <div class="ov-task-line"><span class="dot ${dot}"></span><b class="ov-job-id">${esc(t.id)}</b><span class="ov-task-project" title="${esc(t.project)}">${esc(project)}</span>
      <span class="ov-job-state">${esc(OV_TASK_STATE[t.status] || t.status)}</span><span class="spacer"></span>
      <button type="button" class="ov-log-btn ${OV.log?.key === key ? 'on' : ''}" data-ov-log="${esc(key)}">진행</button></div>
    <div class="ov-msg"><div class="ov-msg-head">치프 지시</div><div class="ov-msg-text">${esc(t.instruction)}</div></div>
    ${ovThread(t.followups, t.reports, f => ['치프 이어서', ''], r => [r.error ? '태스크 실패' : '태스크 보고', r.error ? 'warn' : ''])}
    ${OV.log?.key === key ? ovLog(OV.log) : ''}
  </li>`;
}

// 세션 진행: 넣은 글, 답 글, 도구 호출, 턴 끝. 받는 중이면 비어 있다
const OV_LOG_KIND = { start: '시작', input: '받은 글', text: '답', tool: '도구', tool_error: '도구 오류', result: '턴 끝' };
function ovLog(log) {
  if (!log.entries) return '<div class="ov-none">진행을 받는 중</div>';
  if (!log.entries.length) return '<div class="ov-none">아직 진행이 없다</div>';
  const line = e => {
    const extra = e.kind === 'tool' ? ` ${e.name}` : e.kind === 'start' ? ` ${e.text}` : e.kind === 'result' && e.ms ? ` · ${Math.round(e.ms / 1000)}초` : '';
    const text = e.kind === 'start' ? '' : e.text;
    return `<li class="ov-log-row k-${esc(e.kind)} ${e.error ? 'warn' : ''}"><span class="ov-log-kind">${esc(OV_LOG_KIND[e.kind] || e.kind)}${esc(extra)}</span><span class="ov-log-text">${esc(text)}</span></li>`;
  };
  return `<ol class="ov-log">${log.entries.slice(-80).map(line).join('')}</ol>`;
}

const OV_SCHED_KIND = { repeat: '반복 작업', alert: '서버 알림' };
// 스케쥴러: 등록된 반복 작업과 서버 알림, 맨 아래에 새로 등록하는 칸. 등록은 아직 서버에 이어지지 않았다
function ovSchedules(u) {
  const f = k => esc(OV.draft[`sched:${u.key}:${k}`] || '');
  const kind = OV.draft[`sched:${u.key}:kind`] || 'repeat';
  return `<div class="ov-sub-head">반복 작업 · 서버 알림<b>${u.schedules.length}</b>${u.live ? OV_SAMPLE : ''}</div>
  <ol class="ov-list">${u.schedules.map(s => `<li class="ov-sched k-${esc(s.kind)}">
    <span class="ov-sched-kind">${esc(OV_SCHED_KIND[s.kind] || s.kind)}</span><span class="ov-sched-when">${esc(s.when)}</span><span class="ov-sched-what">${esc(s.what)}</span>
  </li>`).join('')}</ol>
  <div class="ov-sched-new">
    <select data-ov-draft="sched:${esc(u.key)}:kind">${Object.entries(OV_SCHED_KIND).map(([k, v]) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${v}</option>`).join('')}</select>
    <input data-ov-draft="sched:${esc(u.key)}:when" value="${f('when')}" placeholder="언제: 매일 09:00, 한도 80% 넘으면" spellcheck="false">
    <input data-ov-draft="sched:${esc(u.key)}:what" value="${f('what')}" placeholder="무엇을" spellcheck="false">
    <button type="button" class="ov-sched-add" title="아직 서버에 이어지지 않음">등록</button>
  </div>`;
}

// 입력칸 글은 다시 그려도 남게 적어 둔다
document.addEventListener('input', e => {
  const t = e.target.closest?.('[data-ov-draft]');
  if (t) OV.draft[t.dataset.ovDraft] = t.value;
});

// 팩토리 카드 안: 태스크를 상태별로 센다. 일하는 중은 지금 턴을 도는 세션
function ovTaskStats(tasks) {
  const n = f => tasks.filter(f).length;
  const stat = (label, count, cls) => `<span class="ov-tstat ${cls}"><span>${label}</span><b>${count}</b></span>`;
  return `<div class="ov-tstats">${stat('일하는 중', n(t => t.state === 'working'), 'working')}${stat('진행 중', n(t => t.status === 'open'), '')}${
    stat('보고함', n(t => t.status === 'reported'), '')}${stat('닫힘', n(t => t.status === 'closed'), 'closed')}</div>`;
}

// 태스크 세션 칸: 진행 중, 보고함, 닫힘 순으로, 같은 상태끼리는 최근 것부터. 닫힌 것은 최근 OV_CLOSED_SHOWN 개만
const OV_CLOSED_SHOWN = 12;
const OV_TASK_RANK = { open: 0, reported: 1, closed: 2 };
function ovTaskCards(tasks) {
  const list = [...tasks].sort((a, b) => (OV_TASK_RANK[a.status] ?? 3) - (OV_TASK_RANK[b.status] ?? 3) || String(b.at).localeCompare(String(a.at)));
  const closed = list.filter(t => t.status === 'closed');
  const shown = [...list.filter(t => t.status !== 'closed'), ...closed.slice(0, OV_CLOSED_SHOWN)];
  const cut = closed.length > OV_CLOSED_SHOWN ? `<span class="ov-root">닫힌 ${closed.length}개 중 최근 ${OV_CLOSED_SHOWN}개</span>` : '';
  return `<div class="ov-sub-head">태스크 세션<b>${tasks.length}</b>${cut}</div>
  ${shown.length ? `<div class="ov-types ov-tcards">${shown.map(ovTaskCard).join('')}</div>` : '<div class="ov-none">아직 치프가 연 태스크가 없다</div>'}`;
}

// 태스크 세션 칸 하나. 평소에는 상태 점, 번호, 프로젝트. 누르면 다음 줄 전체로 커져 치프, 작업, 폴더, 지시와 보고, 세션 진행이 보인다
// 다른 칸은 순서를 지킨다: 누른 칸 앞의 칸은 그 줄에 남고, 뒤의 칸은 펼친 칸 아래로 간다
const OV_TASK_DOT = { working: 'working', waiting: 'waiting', idle: 'idle', off: 'exited' };
function ovTaskCard(t) {
  const open = OV.task === t.id;
  const key = `task:${t.id}`;
  const project = String(t.project).split(/[\\/]/).filter(Boolean).pop();
  const state = `${OV_TASK_STATE[t.status] || t.status} · ${OV_CHIEF_STATE[t.state] || t.state}`;
  const job = OV.work?.jobs.find(j => j.id === t.job);
  return `<div class="ov-t ov-tc s-${esc(t.status)} ${open ? 'open' : ''}">
    <div class="ov-t-in">
      <div class="ov-tc-line">
        <button class="ov-tc-toggle" type="button" data-ov-tcard="${esc(t.id)}" aria-expanded="${open}" title="${esc(`${t.chief} · ${t.job} · ${state}`)}">
          <span class="dot ${OV_TASK_DOT[t.state] || 'idle'}"></span><b class="ov-job-id">${esc(t.id)}</b><span class="ov-t-name">${esc(project)}</span>
        </button>
        ${open ? `<span class="ov-job-state">${esc(state)}</span><span class="spacer"></span>
        <button type="button" class="ov-log-btn ${OV.log?.key === key ? 'on' : ''}" data-ov-log="${esc(key)}">세션 진행</button>` : ''}
      </div>
      ${open ? `<dl class="ov-t-body">
        <dt>치프</dt><dd>${esc(t.chief)}</dd>
        <dt>작업</dt><dd class="ov-tc-job"><b class="ov-job-id">${esc(t.job)}</b>${job ? ` ${esc(job.instruction)}` : ''}</dd>
        <dt>폴더</dt><dd class="ov-tc-path">${esc(t.project)}</dd>
        <dt>연 때</dt><dd>${esc(ovTime(t.at, true))}${t.updated && t.updated !== t.at ? ` · 마지막 변경 ${esc(ovTime(t.updated, true))}` : ''}</dd>
      </dl>
      ${OV.log?.key === key ? ovLog(OV.log) : ''}
      <div class="ov-tc-thread">
        <div class="ov-msg"><div class="ov-msg-head">치프 지시<span>${esc(ovTime(t.at))}</span></div><div class="ov-msg-text">${esc(t.instruction)}</div></div>
        ${ovThread(t.followups || [], t.reports || [], f => ['치프 이어서', ''], r => [r.error ? '태스크 실패' : '태스크 보고', r.error ? 'warn' : ''])}
      </div>` : ''}
    </div>
  </div>`;
}

// 태스크 세션 타입 칸. 평소에는 이름만, 누르면 두 칸 폭으로 커져 세부가 보인다
function ovType(t) {
  const open = OV.type === t.key;
  return `<div class="ov-t ${open ? 'open' : ''}" data-ov-type="${esc(t.key)}" role="button" tabindex="0" aria-expanded="${open}" title="${esc(t.name)}">
    <div class="ov-t-in">
      <div class="ov-t-name">${esc(t.name)}</div>
      ${open ? `<div class="ov-t-role">${esc(t.role)}</div>
      <dl class="ov-t-body">
        <dt>에이전트</dt><dd>${esc(t.agent)}</dd>
        <dt>쌓인 경험</dt><dd>${t.experience}개</dd>
        <dt>떠 있는 세션</dt><dd>${t.running}개</dd>
      </dl>` : ''}
    </div>
  </div>`;
}

// 펼친 칸은 접혀 있던 그 줄에 그대로 두고 오른쪽 옆 칸까지 두 칸 폭을 쓴다. 맨 오른쪽 칸이면 왼쪽 옆 칸과 함께 쓴다
// 아래로는 내용 높이만큼 칸을 차지한다. 칸 높이가 정해진 그리드라 몇 칸인지 재서 정한다
// 한 번에 한 칸만 펼치므로, 펼친 칸의 줄과 열은 모두 접혀 있을 때의 자리로 셈한다. 나머지 칸은 빈자리를 채운다
// 2열(휴대폰)에서는 펼친 칸이 한 줄을 다 쓴다. 제자리에 두면 같은 줄의 왼쪽 칸이 밀려 내려가니 다음 빈 줄로 보낸다
// 태스크 세션 칸은 줄 높이가 내용을 따르는 그리드라 여기서 재지 않는다(style.css 의 .ov-tcards)
function ovFitTypes() {
  document.querySelectorAll('#ov-page .ov-t.open:not(.ov-tc)').forEach(card => {
    const grid = card.parentElement;
    const cols = getComputedStyle(grid).gridTemplateColumns.split(' ').length;
    const i = [...grid.children].indexOf(card);
    const h = card.querySelector('.ov-t-in').offsetHeight + 2;
    const rows = Math.max(1, Math.ceil((h + OV_GAP) / (OV_ROW + OV_GAP)));
    if (cols <= 2) {
      card.style.gridColumn = '1 / -1';
      card.style.gridRow = `span ${rows}`;
      return;
    }
    const start = Math.min(i % cols, cols - 2);
    card.style.gridColumn = `${start + 1} / span 2`;
    card.style.gridRow = `${Math.floor(i / cols) + 1} / span ${rows}`;
  });
}
// 폭이 바뀌면 글이 다시 줄바꿈되어 높이가 달라진다
addEventListener('resize', () => { if (!document.getElementById('ov-page').hidden) ovFitTypes(); });

// 경험 한 줄: 반응 표시, 지시의 목표, 날짜. 펼치면 담당 치프, 결과, 사용자 반응
function ovExp(key, x, i) {
  const id = `${key}:${x.id || i}`;
  const open = OV.open.has(id);
  const r = x.reaction || { kind: 'none', text: '' };
  const react = r.kind === 'none' && !r.text ? '눈에 띄는 문제나 장점 없이 잘 된 것으로 본다' : r.text;
  return `<li class="ov-x r-${esc(r.kind)} ${open ? 'open' : ''}">
    <button class="ov-x-line" type="button" data-ov-exp="${esc(id)}" aria-expanded="${open}">
      <span class="ov-x-mark" title="${esc(OV_REACT[r.kind] || r.kind)}"></span><span class="ov-x-text">${esc(x.goal)}</span><span class="ov-x-at">${esc(String(x.at).slice(0, 10))}</span>
    </button>
    ${open ? `<dl class="ov-x-body">
      <dt>담당 치프</dt><dd>${esc(x.chief)}</dd>
      <dt>결과</dt><dd>${esc(x.result)}</dd>
      <dt>사용자 반응</dt><dd><b class="ov-x-react">${esc(OV_REACT[r.kind] || r.kind)}</b>${react ? ` ${esc(react)}` : ''}</dd>
    </dl>` : ''}
  </li>`;
}

document.addEventListener('click', e => {
  if (document.getElementById('ov-page').hidden) return;
  // 떠 있는 것(목표 풍선, 모델 고르는 창)은 그 밖을 누르면 닫는다
  let dirty = false;
  if (OV.role && !e.target.closest('.ov-role-tip, [data-ov-role]')) { OV.role = null; dirty = true; }
  if (OV.menu && !e.target.closest('.ov-model-wrap')) { OV.menu = null; dirty = true; }
  if (!ovClick(e) && !dirty) return;
  renderOverseer();
});

// 누른 것에 따라 상태를 바꾼다. 다시 그릴 일이 있으면 true
function ovClick(e) {
  // 목표 풍선: 라벨을 누르면 열고 닫는다
  const r = e.target.closest('[data-ov-role]');
  if (r) { OV.role = OV.role === r.dataset.ovRole ? null : r.dataset.ovRole; return true; }
  // 모델·에포트: 단추로 창을 열고 닫는다. 모델과 에포트를 골라도 창은 열어 둔다
  const mb = e.target.closest('[data-ov-menu]');
  if (mb) { OV.menu = OV.menu === mb.dataset.ovMenu ? null : mb.dataset.ovMenu; if (OV.menu) refreshModels(); return true; }
  const mm = e.target.closest('[data-ov-model]');
  if (mm) { ovPick(mm.dataset.ovUnit, { model: mm.dataset.ovModel }); return true; }
  const me = e.target.closest('[data-ov-effort]');
  if (me) { ovPick(me.dataset.ovUnit, { effort: me.dataset.ovEffort }); return true; }
  const x = e.target.closest('[data-ov-exp]');
  if (x) {
    const id = x.dataset.ovExp;
    OV.open.has(id) ? OV.open.delete(id) : OV.open.add(id);
    return true;
  }
  const lg = e.target.closest('[data-ov-log]');
  if (lg) {
    const key = lg.dataset.ovLog;
    if (OV.log?.key === key) { OV.log = null; return true; }
    OV.log = { key, entries: null };
    ovLogLoad(key).then(() => renderOverseer());
    return true;
  }
  const jb = e.target.closest('[data-ov-job]');
  if (jb) {
    const id = jb.dataset.ovJob;
    OV.jobs.has(id) ? OV.jobs.delete(id) : OV.jobs.add(id);
    return true;
  }
  // 펼친 치프 안을 누른 것은 치프를 접지 않는다
  if (e.target.closest('.ov-chief-detail')) return false;
  const ch = e.target.closest('[data-ov-chief]');
  if (ch) { OV.chief = OV.chief === ch.dataset.ovChief ? null : ch.dataset.ovChief; return true; }
  const tc = e.target.closest('[data-ov-tcard]');
  if (tc) { OV.task = OV.task === tc.dataset.ovTcard ? null : tc.dataset.ovTcard; return true; }
  const t = e.target.closest('[data-ov-type]');
  if (t) { OV.type = OV.type === t.dataset.ovType ? null : t.dataset.ovType; return true; }
  const b = e.target.closest('[data-ov-tool]');
  if (b) {
    const on = OV.tools[b.dataset.ovUnit] ||= new Set();
    const k = b.dataset.ovTool;
    on.has(k) ? on.delete(k) : on.add(k);
    return true;
  }
  return false;
}

// 모델·에포트를 고른다. 서버의 디렉터 기록을 그리는 중이면 화면을 먼저 바꾸고 설정에 쓴다. 서버가 받지 않으면 알리고 다시 받는다
async function ovPick(key, change) {
  if (!(key === 'director' && OV.live)) { Object.assign(OV.pick[key], change); return; }
  Object.assign(OV.live.settings, change);
  try {
    const res = await fetch('/api/director/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(change) });
    if (res.ok) return;
    alert((await res.json().catch(() => null))?.error || `설정을 쓰지 못했다: ${res.status}`);
  } catch (err) {
    alert(`서버에 닿지 않는다: ${err.message}`);
  }
  ovLoad();
}

// Esc: 모델 고르는 창, 그다음 목표 풍선을 닫는다. 닫았으면 커맨드 패널(app.js)의 Esc(선택 해제 등)까지 가지 않는다
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape' || document.getElementById('ov-page').hidden) return;
  if (OV.menu) OV.menu = null;
  else if (OV.role) OV.role = null;
  else return;
  e.stopImmediatePropagation();
  renderOverseer();
});

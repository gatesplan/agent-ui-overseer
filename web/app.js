// Overseer 화면. 왼쪽은 모듈 패널(module-panel.js), 오른쪽은 커맨드 패널이다
// 커맨드 패널은 현재 턴의 사안 카드와 보내기 버튼. 보류한 사안은 막을 씌워 맨 아래에 둔다
// 지난 턴은 접힌 띠로 두고, 펼치면 모듈 패널 위에 턴 기둥으로 보인다. 카드를 누르면 파생·언급으로 이어진 카드만 밝힌다
'use strict';

// close: 보류함에서 닫음. 에이전트에게 보내지 않는 패널 처리
// comment: 처리를 고르지 않고 카드 글에 코멘트만 달아 보낸 것
// explain: 예전 기록의 '설명 더 자세히'. 지금은 카드 글 코멘트가 대신한다. 지난 기록을 읽을 때만 쓴다
const LABEL = { answer: '답변', approve: '승인', revise: '수정', hold: '보류', reject: '기각', confirm: '확인', close: '닫음', comment: '코멘트', explain: '설명 더 자세히' };
// 사안 종류별 처리 버튼. 두 번째 값은 의견 필수 여부(칩을 고르거나 선택지 행을 고르면 의견 없이도 된다)
// 보류는 단추가 아니라 칩이다. 제안은 수정 밑, 질문은 기각 밑에 있다
const ACTIONS = {
  질문: [['answer', true], ['reject', false]],
  // 수정: 아직 만족스럽지 않으니 더 생각해서 다시 올리라는 뜻. 기각(이 방향은 아님)과 기록을 나눈다
  제안: [['approve', false], ['revise', true], ['reject', false]],
  // 보고는 확인만. 덧붙일 말은 확인의 의견칸에 쓴다
  보고: [['confirm', false]],
  // 답변: 카드 글에 단 코멘트 하나에 대한 답. 확인만 한다. 더 물을 것은 답 글에 다시 코멘트를 단다
  답변: [['confirm', false]],
};
// 처리를 고르면 그 밑에 뜨는 칩. 자주 쓰던 말이라 칩만 골라도 보낸다. '보류' 칩은 처리를 보류로 바꾼다
const HOLD_CHIP = '보류';
const CHIPS = {
  질문: { reject: ['필요 없음', '이미 했음', HOLD_CHIP] },
  제안: { revise: ['위 의견대로', HOLD_CHIP], reject: ['필요 없음', '이미 했음'] },
};
const PLACEHOLDER = {
  answer: '답변 (필수)', approve: '조건이나 고칠 점 (선택). 반영해서 바로 진행한다', hold: '보류 메모 (선택, 전송 안 함)',
  revise: '더 생각해 볼 점. 칩만 골라도 된다',
  reject: '덧붙일 말 (선택)', confirm: '덧붙일 말 (선택)', choice: '덧붙일 말 (선택)',
};
// 본문의 선택지 줄 `C1. 내용`. 카드 안에서 누를 수 있는 행으로 그리고, 본문에서는 뺀다
const CHOICE_LINE = /^\s*C(\d+)\.\s+(.+?)\s*$/;
// 보존 표시. 사안 종류 라벨 뒤에 붙는다. 승인하거나 답하면 영속 지식에 들어간다
const TAGS = { W: '용어', D: '결정 기록' };
// 정리 요청: 다음 세션에도 유효한 용어와 결정을 보존 사안으로 올리게 한다
// 걸러내는 기준은 규약(docs/item-protocol.md 보존 사안)에 두고, 문구는 짧게 둔다
const WRAPUP = '정리: 이 세션에서 내가 결정한 것 중 기록이 없으면 다음 세션이 다르게 판단할 것만 [D], [W] 사안으로 올려 줘. 근거 사안 ID를 붙여서.';
// 정리 턴 표시. 문구가 바뀌어도 예전 정리 턴을 알아보도록 줄 머리로 찾는다
const WRAPUP_LINE = /^정리: /m;
// 서버가 디렉터에게 넣은 치프 보고와 서버 알림의 글머리. 그 턴은 사용자가 보낸 것이 아니라 표시를 붙인다
const WORK_LINE = /^\[(치프 보고|서버 알림)[:\]\s]/;
// 턴 안 정렬: 답변, 보고, 질문, 제안. 규약 밖 종류는 맨 뒤
const KIND_ORDER = { 답변: 0, 보고: 1, 질문: 2, 제안: 3 };
const FONT_KEYS = { cur: '커맨드 카드', prev: '지난 턴 카드', head: '턴 머리', map: '모듈 카드' };
const FONT_DEFAULT = { cur: 16, prev: 14, head: 14, map: 12 };

const blank = { decisions: {}, sent: {}, log: [], extra: '', wrapup: false, running: null, turns: [], summary: {}, summarySent: {}, alive: true, map: null, specq: [], modules: null };
// 실제 모드: 패널 서버(scripts 의 overseer)가 있으면 그 탭을 쓴다. 없으면(serve_mock) 목업 데이터를 쓴다
let LIVE = false;
let sessions = [];
// 헤더 아래 사용량 막대. 계정 단위라 에이전트 종류마다 하나: { claude: {status, limits, at, message} }. 막대는 지금 탭 에이전트의 것
// limits 는 /usage 의 막대와 같은 행 [{kind, label, percent, resets_at, severity}]. 서버가 응답이 끝날 때마다 다시 받아 알린다
let usage = {};
// 모델 교체 목록. 에이전트 종류마다 CLI 가 알려 준 목록: { claude: {status, models: [{value, resolvedModel, displayName, description, efforts}], at, message} }
// 서버가 시작할 때와 새 탭을 띄울 때 받아 알린다
let models = {};

// 목업의 사용량. 주간 전체와 모델별 주간 두 행. codex 탭으로 가면 받은 것이 없어 막대가 사라진다
function mockUsage() {
  const reset = new Date(Date.now() + 14 * 3600e3).toISOString();
  return { claude: { status: 'ok', at: new Date().toISOString(), message: '', limits: [
    { kind: 'weekly_all', label: '주간 전체', percent: 76, resets_at: reset, severity: 'warning' },
    { kind: 'weekly_scoped', label: '주간 Fable', percent: 100, resets_at: reset, severity: 'critical' },
  ] } };
}

// 목업의 모델 목록. CLI 의 SDK 제어 요청 initialize 가 돌려준 models 를 옮겨 둔 것(Claude Code, 2026-11-18. 에포트 단계는 2026-12-20)
function mockModels() {
  const all = ['low', 'medium', 'high', 'xhigh', 'max'];
  const m = (value, resolvedModel, displayName, description, efforts = all) => ({ value, resolvedModel, displayName, description, efforts });
  return { claude: { status: 'ok', at: new Date().toISOString(), message: '', models: [
    m('default', 'claude-opus-5-5', 'Default (recommended)', 'Opus 5.5 · Best for everyday, complex tasks'),
    m('opus', 'claude-opus-5-5', 'Opus 5.5', 'For complex work and everyday tasks'),
    m('fable', 'claude-fable-5-2', 'Fable 5.2', 'For your toughest challenges'),
    m('sonnet', 'claude-sonnet-5-5', 'Sonnet 5.5', 'Most efficient for simpler tasks'),
    m('haiku', 'claude-haiku-5-5', 'Haiku 5.5', 'Fastest for quick answers'),
    m('claude-fable-5-1', 'claude-fable-5-1', 'Fable 5.1', 'Most capable for your hardest and longest-running tasks'),
    m('claude-haiku-4-5-20251001', 'claude-haiku-4-5-20251001', 'Haiku 4.5', 'Fastest for quick answers', []),
    m('claude-sonnet-5', 'claude-sonnet-5', 'Sonnet 5', 'Efficient for routine tasks'),
    m('claude-opus-5', 'claude-opus-5', 'Opus 5', 'Best for everyday, complex tasks'),
    m('claude-fable-5', 'claude-fable-5', 'Fable 5', 'Most capable for your hardest and longest-running tasks'),
    m('claude-opus-4-8', 'claude-opus-4-8', 'Opus 4.8', 'Best for everyday, complex tasks'),
    m('claude-opus-4-7', 'claude-opus-4-7', 'Opus 4.7', 'Best for everyday, complex tasks'),
    m('claude-opus-4-6', 'claude-opus-4-6', 'Opus 4.6', 'Best for everyday, complex tasks', ['low', 'medium', 'high', 'max']),
    m('claude-sonnet-4-6', 'claude-sonnet-4-6', 'Sonnet 4.6', 'Efficient for routine tasks'),
  ] } };
}

// 목업 데이터는 예전 ID(`턴-순번`)로 적혀 있다. 한 세션으로 보고 `1S-턴-순번` 으로 바꾼다
function mockSessions() {
  const id = k => /^\d+-\d+$/.test(k) ? `1S-${k}` : k;
  const text = t => t.replace(/#(\d+-\d+)\b/g, '#1S-$1');
  const list = window.MOCK.sessions.map(s => ({
    ...blank, ...s,
    // 모델 교체 단추. 실제 탭은 서버가 마지막 응답의 모델을 싣는다
    model: s.agent === 'claude' ? 'claude-opus-5-5' : null,
    session: 1,
    turns: s.turns.map(t => ({
      ...t, id: `1S-${t.turn}`, session: 1, prompt: text(t.prompt),
      items: t.items.map(i => ({ ...i, id: id(i.id), parent: i.parent && id(i.parent), title: text(i.title), body: text(i.body) })),
    })),
    decisions: Object.fromEntries(Object.entries(s.decisions).map(([k, [a, n]]) => [id(k), { action: a, note: n }])),
    sent: Object.fromEntries((s.sent || []).map(k => [id(k), { action: s.decisions[k][0], note: s.decisions[k][1] }])),
    log: [],
  }));
  list.push({ ...blank, id: 'fmp', project: 'fishmathpics', agent: 'codex', status: 'idle', log: [] });
  return list;
}

// 서버에 남겨 둔 작성 중인 처리. 없어진 처리 '설명 더 자세히'를 골라 둔 것은 고르지 않은 것으로 되돌린다
function draftDecisions(saved) {
  const out = saved || {};
  Object.values(out).forEach(d => { if (d && d.action === 'explain') d.action = ''; });
  return out;
}

// 서버 탭 상태를 화면 세션으로. 작성 중인 처리, 의견, 추가 지시는 화면이 주인이라 처음 한 번만 서버 초안에서 읽는다
// turns: mergeTurns 로 이어 붙인 턴
function fromServer(t, prev, turns) {
  const d = t.draft || {};
  return {
    ...blank, ...t,
    turns,
    decisions: prev ? prev.decisions : draftDecisions(d.decisions),
    summary: prev ? prev.summary : (d.summary || {}),
    extra: prev ? prev.extra : (d.extra || ''),
    wrapup: prev ? prev.wrapup : !!d.wrapup,
    // 모듈 패널에서 한 일(보낼 것)과 받아 둔 지도는 탭 알림이 와도 이어 간다
    map: prev ? prev.map : (d.map || null),
    // 스펙 패널에서 고치거나 더한 것(에이전트에게 알릴 줄)도 이어 간다
    specq: prev ? prev.specq : (d.specq || []),
    modules: prev ? prev.modules : null,
    _mpIndex: prev ? prev._mpIndex : null,
    _mpGood: prev ? prev._mpGood : null,
    _mpItems: prev ? prev._mpItems : null,
    _mpLoading: prev ? prev._mpLoading : false,
    // 스펙 패널이 받아 둔 스펙도 이어 간다. 놓치면 탭 알림마다 다시 받는다
    spec: prev ? prev.spec : null,
    _spIx: prev ? prev._spIx : null,
    _spLoading: prev ? prev._spLoading : false,
    // 신경망 패널이 받아 둔 도면과 기록기 자리
    nets: prev ? prev.nets : null,
    nnRecorder: prev ? prev.nnRecorder : '',
    _nnLoading: prev ? prev._nnLoading : false,
    log: [],
  };
}

// 탭 알림은 바뀐 턴부터만 싣는다(turnsFrom 번째부터). 그 앞 턴은 가진 것을 그대로 쓴다
// 놓친 알림이 있어 이어 붙일 자리가 맞지 않으면 null. 그때는 전체를 다시 받는다
function mergeTurns(prev, t) {
  const mark = x => ({ ...x, wrapup: WRAPUP_LINE.test(x.prompt), work: (WORK_LINE.exec(x.prompt || '') || [])[1] || null });
  const k = t.turnsFrom || 0;
  if (!k) return t.turns.map(mark);
  if (!prev || prev.turns.length < k || prev.turns[k - 1].id !== t.turnsBefore) return null;
  return [...prev.turns.slice(0, k), ...t.turns.map(mark)];
}

function pref(key, fallback) { try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; } }
function savePref(key, value) { try { localStorage.setItem(key, value); } catch { /* 저장 못 해도 동작엔 지장 없음 */ } }

const ui = {
  cur: null, active: null, term: false, open: new Set(), promptOpen: new Set(), drawer: null,
  // 탭 화면 대신 연 페이지. 'overseer' 면 헤더의 OVERSEER 라벨로 연 오버시어 페이지, null 이면 탭 화면
  page: null,
  // /clear 앞 턴까지 펼쳐 보는 탭
  showOld: new Set(),
  theme: pref('overseer.theme', 'future-industry'),
  refs: pref('overseer.refs', '1') === '1',
  // 지난 턴 펼침, 보류 막을 걷은 사안, 추가 지시 칸
  past: false, unveil: new Set(), extraOpen: false,
  // 보내기 요청이 오가는 중인 탭, 모델 목록을 연 탭
  sending: null, modelMenu: null,
  // 쓰고 있는 카드 글 코멘트 { tab, id, n, start, end, quote, before, after, text }. n 이 0 이면 새 코멘트
  cmt: null,
  // 띄우면서 터미널 창을 연 탭. 시작 훅이 오면 접고, 사용자가 직접 여닫으면 그대로 둔다
  autoTerm: null,
  // 모듈 패널: 고정한 모듈, 탭별 펼친 중첩 모듈, 책임 카드 창
  mpPin: null, mpOpen: {}, mpThrow: false,
  // 좌측 패널(모듈, 스펙, 신경망)을 접어 띠만 남긴다. 탭과 상관없이 화면 하나에 하나
  leftFold: pref('overseer.leftfold', '0') === '1',
  peekDelay: Number(pref('overseer.peek', '0.5')),
  vocabFaint: pref('overseer.vocab', '1') === '1',
  showBlast: pref('overseer.blast', '1') === '1',
  rememberOpen: pref('overseer.mpremember', '1') === '1',
  fs: Object.fromEntries(Object.keys(FONT_KEYS).map(k => [k, Number(pref(`overseer.fs.${k}`, FONT_DEFAULT[k]))])),
};
const $ = sel => document.querySelector(sel);
// 모바일 화면: 커맨드 패널만 보인다. 조건은 style.css 의 모바일 화면과 같다. 하나를 고치면 다른 쪽도 고친다
const MOBILE = matchMedia('(max-width: 767px), (pointer: coarse) and (max-height: 500px)');
// 디렉터 세션은 탭 줄에 두지 않고 오버시어 페이지에서만 다룬다. 오버시어 페이지에서는 커맨드 패널이 디렉터 세션을 그린다
const director = () => sessions.find(s => s.director);
const tabSessions = () => sessions.filter(s => !s.director);
const cur = () => (ui.page === 'overseer' ? director() : sessions.find(s => s.id === ui.cur && !s.director));
const sorted = items => [...items].sort((a, b) => (KIND_ORDER[a.kind] ?? 9) - (KIND_ORDER[b.kind] ?? 9));
// 턴에서 나오는 값은 세션 객체에 한 번만 만들어 둔다. 탭 알림이 오면 fromServer 가 새 객체를 만들어 저절로 새로 만든다
function derived(s) {
  if (s._d) return s._d;
  const items = s.turns.flatMap(t => sorted(t.items));
  return s._d = { items, byId: new Map(items.map(i => [i.id, i])), links: null, related: new Map() };
}
const allItems = s => derived(s).items;
const findItem = (s, id) => derived(s).byId.get(id);
// 카드 요소. 커맨드 패널(c-)이 먼저, 없으면 지난 턴(p-)
const cardEl = id => id && (document.getElementById(`c-${id}`) || document.getElementById(`p-${id}`));
// 선택지 행이 있는 제안은 행을 고르는 것이 승인이라 승인 단추를 뺀다
const actionsFor = item => {
  const acts = ACTIONS[item.kind] || ACTIONS['질문'];
  return item.kind === '제안' && choicesOf(item).length ? acts.filter(([a]) => a !== 'approve') : acts;
};
// 처리 단추 a 밑에 뜨는 칩. 보류를 고른 동안은 보류 칩이 있는 단추의 칩을 보인다
const chipsFor = (item, a) => CHIPS[item.kind]?.[a] || [];
const holdParent = item => Object.keys(CHIPS[item.kind] || {}).find(a => chipsFor(item, a).includes(HOLD_CHIP));
const chipGroup = (item, d) => (d.action === 'hold' ? holdParent(item) : d.action);
// 본문에서 선택지 줄을 떼어 낸다. 코드 블록 안의 줄은 건드리지 않는다. 본문은 바뀌지 않으니 결과를 기억한다
const choiceCache = new Map();
function splitChoices(body) {
  if (choiceCache.has(body)) return choiceCache.get(body);
  const rest = [];
  const choices = [];
  let fence = false;
  for (const line of body.split('\n')) {
    if (/^\s*(```|~~~)/.test(line)) fence = !fence;
    const m = !fence && line.match(CHOICE_LINE);
    if (m) choices.push({ n: Number(m[1]), text: m[2] });
    else rest.push(line);
  }
  const out = { body: rest.join('\n').replace(/\s+$/, ''), choices };
  choiceCache.set(body, out);
  return out;
}
const choicesOf = item => splitChoices(item.body || '').choices;
const choiceOf = (item, n) => choicesOf(item).find(c => c.n === n);
const pad = n => String(n).padStart(2, '0');
// 사안 ID `2S-3-1` 의 턴 ID `2S-3`, 화면의 턴 이름 `2S-03`
const turnOf = id => id.replace(/-\d+$/, '');
const turnLabel = t => `${t.session}S-${pad(t.turn)}`;
const lastTurnId = s => s.turns.length ? s.turns[s.turns.length - 1].id : '';
// 다음 턴 이름. /clear 뒤면 새 세션의 1턴
function nextTurnLabel(s) {
  const t = s.turns[s.turns.length - 1];
  return t && t.session === s.session ? turnLabel({ session: s.session, turn: t.turn + 1 }) : turnLabel({ session: s.session || 1, turn: 1 });
}
const ITEM_REF = /#(\d+S-\d+-\d+)/g;
const label = item => `[${item.kind}]${item.tag ? `[${item.tag}]` : ''}`;
// 보존 사안의 근거 줄: `근거: #1S-1-2, #1S-1-4`
const BASIS = /^근거:(.*)$/m;
// 보존 사안의 대체 대상 줄: `대체: D-3`
const REPLACES = /^대체:\s*([DW]-\d+).*$/m;
const basisOf = item => item.tag ? [...((item.body.match(BASIS) || [])[1] || '').matchAll(ITEM_REF)].map(m => m[1]) : [];

function esc(s) {
  return String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
// 본문의 링크: http(s) 주소와 scheme 없이 쓴 로컬 주소(localhost:8000, 127.0.0.1:47310/x)
// 주소 글자는 ASCII 만 받아 바로 붙은 한글 조사는 빠지고, 끝의 문장부호와 짝 없는 닫는 괄호는 뗀다
const LINK = /\bhttps?:\/\/[\w\-.~:/?#[\]@!$&'()*+,;=%]+|\b(?:localhost|127\.0\.0\.1|0\.0\.0\.0):\d+(?:\/[\w\-.~:/?#[\]@!$&'()*+,;=%]*)?/g;
const LINK_ICON = `<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M9 3h4v4M13 3 7.5 8.5M11 9.5V13H3V5h3.5"/></svg>`;
function trimLink(u) {
  for (;;) {
    if (/[.,;:!?'*]$/.test(u)) u = u.slice(0, -1);
    else if (u.endsWith(')') && (u.match(/\(/g) || []).length < (u.match(/\)/g) || []).length) u = u.slice(0, -1);
    else return u;
  }
}
function linkHTML(u) {
  const href = /^https?:/.test(u) ? u : `http://${u}`;
  return `<a class="link" href="${esc(href)}" target="_blank" rel="noopener noreferrer" title="${esc(u)}" aria-label="${esc(u)}">${LINK_ICON}</a>`;
}
// 링크는 먼저 자리표(\0번호\0)로 빼 두고 이스케이프와 서식을 거친 뒤 아이콘으로 바꾼다. 주소 속 `*` 나 `&` 가 서식에 걸리지 않게
// 백틱 안이 주소 하나뿐이면 코드 칸째로 아이콘이 된다
function inline(s) {
  const links = [];
  const held = String(s).replace(LINK, m => {
    const u = trimLink(m);
    links.push(u);
    return `\0${links.length - 1}\0${m.slice(u.length)}`;
  });
  return esc(held).replace(/`([^`]+)`/g, (_, c) => /^\0\d+\0$/.test(c) ? c : `<code>${c}</code>`)
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/\0(\d+)\0/g, (_, k) => linkHTML(links[k]));
}
// 사안 본문은 바뀌지 않으니 변환한 글을 본문째로 기억한다. 너무 쌓이면 비운다
const mdCache = new Map();
function md(text) {
  let html = mdCache.get(text);
  if (html === undefined) {
    if (mdCache.size > 5000) mdCache.clear();
    mdCache.set(text, html = mdHTML(text));
  }
  return html;
}
// 카드 글: 문단, 글머리표(들여쓴 만큼 안쪽 단계), 표, 코드 블록(글 상자)
function mdHTML(text) {
  const out = [];
  let list = null;
  let rows = null;
  let code = null;
  const flush = () => {
    if (list) { out.push(listHTML(listTree(list))); list = null; }
    if (rows) { out.push(table(rows)); rows = null; }
  };
  for (const line of text.split(/\r?\n/)) {
    if (/^\s*(```|~~~)/.test(line)) {
      if (code) { out.push(`<pre>${esc(code.join('\n'))}</pre>`); code = null; }
      else { flush(); code = []; }
      continue;
    }
    if (code) { code.push(line); continue; }
    if (/^\s*\|/.test(line)) {
      if (list) flush();
      (rows ||= []).push(line);
      continue;
    }
    if (rows) flush();
    const m = line.match(/^(\s*)[-*]\s+(.*)$/);
    if (m) { (list ||= []).push({ indent: m[1].replace(/\t/g, '    ').length, text: m[2] }); continue; }
    flush();
    if (line.trim()) out.push(`<p>${inline(line)}</p>`);
  }
  // 닫지 않은 코드 블록은 끝까지 글 상자로 둔다
  if (code) out.push(`<pre>${esc(code.join('\n'))}</pre>`);
  flush();
  return out.join('');
}
// 글머리표 줄을 들여쓰기로 묶는다. 앞 줄보다 더 들여 쓴 줄은 그 줄의 하위 항목이다. 들여쓰기 칸 수는 따지지 않는다
function listTree(lines) {
  const root = { indent: -1, kids: [] };
  const stack = [root];
  for (const { indent, text } of lines) {
    while (stack.length > 1 && stack[stack.length - 1].indent >= indent) stack.pop();
    const node = { indent, text, kids: [] };
    stack[stack.length - 1].kids.push(node);
    stack.push(node);
  }
  return root.kids;
}
function listHTML(nodes) {
  return `<ul>${nodes.map(n => `<li>${inline(n.text)}${n.kids.length ? listHTML(n.kids) : ''}</li>`).join('')}</ul>`;
}

// 마크다운 표. 둘째 줄이 구분 줄(|---|:--:|)이면 첫 줄이 머리, 구분 줄의 콜론으로 정렬한다
// 카드 폭이 좁아 넘치면 표만 가로로 스크롤한다
function cells(line) {
  const s = line.trim().replace(/^\|/, '').replace(/(^|[^\\])\|$/, '$1');
  return s.split(/(?<!\\)\|/).map(c => c.trim().replace(/\\\|/g, '|'));
}
function table(lines) {
  const rows = lines.map(cells);
  const sep = rows.length > 1 && rows[1].every(c => /^:?-+:?$/.test(c));
  const align = sep ? rows[1].map(c => c.endsWith(':') ? (c.startsWith(':') ? 'center' : 'right') : '') : [];
  const td = (tag, row) => row.map((c, k) => `<${tag}${align[k] ? ` style="text-align:${align[k]}"` : ''}>${inline(c)}</${tag}>`).join('');
  const head = sep ? `<thead><tr>${td('th', rows[0])}</tr></thead>` : '';
  const body = (sep ? rows.slice(2) : rows).map(r => `<tr>${td('td', r)}</tr>`).join('');
  return `<div class="md-table"><table>${head}<tbody>${body}</tbody></table></div>`;
}

// 사안 상태
function needsNote(item, action) {
  const a = actionsFor(item).find(([k]) => k === action);
  return a ? a[1] : false;
}
// 카드 글의 한 부분에 단 코멘트 [{ n, start, end, quote, before, after, text }]
// n: 사안 안의 번호(c1), start·end: 카드 글에서 고른 자리, quote: 고른 말, before·after: 그 문단의 앞뒤 글
const commentsOf = d => (d && d.comments) || [];
// 보낼 처리. 처리를 고르지 않고 코멘트만 달았으면 comment
const actOf = d => (d && (d.action || (commentsOf(d).length ? 'comment' : ''))) || '';
const oneLine = t => String(t).replace(/\s+/g, ' ').trim();
const clip = (t, n) => (t.length > n ? `${t.slice(0, n)}…` : t);
// 의견이 꼭 필요한 처리도 칩이나 선택지 행을 골랐거나 코멘트를 달았으면 의견 없이 보낸다
const filled = (item, d) => !!(d.note.trim() || d.chip || (d.choice && choiceOf(item, d.choice)) || commentsOf(d).length);
// 처리를 고르지 않아도 코멘트를 달았으면 보낼 수 있다
function isValid(item, d) { return !!d && (d.action ? !needsNote(item, d.action) || filled(item, d) : commentsOf(d).length > 0); }
function isHeld(s, id) { return s.sent[id]?.action === 'hold'; }
// 전송 대기: 안 보낸 것 중 처리 완료, 또는 보류했던 것을 다른 처리로 바꾼 것
function isReady(s, item) {
  const d = s.decisions[item.id];
  if (!isValid(item, d)) return false;
  if (!s.sent[item.id]) return true;
  return isHeld(s, item.id) && d.action !== 'hold';
}
// 앞 세션(/clear 앞)의 턴은 처리가 끝났으니 접는다. 보류에서 꺼내 다시 처리 중인 사안이 있는 턴은 보인다
function visibleTurns(s) {
  if (ui.showOld.has(s.id)) return s.turns;
  return s.turns.filter(t => t.session >= s.session || t.items.some(i => ['todo', 'ready'].includes(statusOf(s, i))));
}
// 접힌 턴의 사안으로 가야 하면 앞 턴을 펼친다
function reveal(s, id) {
  if (s && !visibleTurns(s).some(t => t.id === turnOf(id))) ui.showOld.add(s.id);
}
function editable(s, id) { return !s.sent[id] || isHeld(s, id); }
function statusOf(s, item) {
  if (isReady(s, item)) return 'ready';
  if (isHeld(s, item.id)) return 'held';
  return s.sent[item.id] ? 'done' : 'todo';
}
// 이번에 처리할 사안: 아직 안 보낸 것 + 보류에서 바꾼 것
function roundItems(s) { return allItems(s).filter(i => ['todo', 'ready'].includes(statusOf(s, i))); }
function heldItems(s) { return allItems(s).filter(i => statusOf(s, i) === 'held'); }
function progress(s) {
  const round = roundItems(s);
  return { done: round.filter(i => statusOf(s, i) === 'ready').length, total: round.length };
}
// 전부 처리했고 보낼 내용이 있어야 승인 가능
function canSend(s) {
  const { done, total } = progress(s);
  return s.alive && !s.starting && !s.running && ui.sending !== s.id && done === total && !!compose(s);
}

// 관계: 출처(parent), 보존 사안의 근거(basis), 본문에서 앞 턴 사안을 #ID 로 언급한 것(ref)
function edgesOf(s) {
  const ids = new Set(allItems(s).map(i => i.id));
  const order = new Map(s.turns.map((t, n) => [t.id, n]));
  const edges = [];
  for (const i of allItems(s)) {
    if (i.parent && ids.has(i.parent)) edges.push({ from: i.parent, to: i.id, type: 'parent' });
    const basis = basisOf(i).filter(r => ids.has(r));
    basis.forEach(r => edges.push({ from: r, to: i.id, type: 'basis' }));
    const refs = new Set([...i.body.matchAll(ITEM_REF)].map(m => m[1]));
    for (const r of refs) {
      if (r !== i.parent && !basis.includes(r) && ids.has(r) && order.get(turnOf(r)) < order.get(turnOf(i.id))) edges.push({ from: r, to: i.id, type: 'ref' });
    }
  }
  return edges;
}

// 선택한 사안과 이어진 사안: 출처 쪽으로 거슬러 오른 것 전부와 파생 쪽으로 내려간 것 전부
// 간선은 사안마다 위(출처 쪽), 아래(파생 쪽) 이웃 목록으로 한 번만 만들고, 결과는 (언급 포함 여부, 사안) 마다 기억한다
function relatedOf(s, id) {
  const d = derived(s);
  const key = `${ui.refs ? 1 : 0}|${id}`;
  if (d.related.has(key)) return d.related.get(key);
  if (!d.links) {
    d.links = { up: new Map(), down: new Map() };
    for (const e of edgesOf(s)) {
      const add = (m, k, v) => { let a = m.get(k); if (!a) m.set(k, a = []); a.push([v, e.type]); };
      add(d.links.up, e.to, e.from);
      add(d.links.down, e.from, e.to);
    }
  }
  const walk = adj => {
    const seen = new Set();
    const stack = [id];
    while (stack.length) {
      for (const [n, type] of adj.get(stack.pop()) || []) {
        if ((ui.refs || type !== 'ref') && !seen.has(n)) { seen.add(n); stack.push(n); }
      }
    }
    return seen;
  };
  const out = new Set([id, ...walk(d.links.up), ...walk(d.links.down)]);
  d.related.set(key, out);
  return out;
}

// 전송 메시지
function summaryNote(s) { return s.running ? '' : (s.summary[lastTurnId(s)] || '').trim(); }

// 덧붙인 말 없이 확인만 한 사안. 한 줄 `확인: #a, #b` 로 묶어 보낸다. 에이전트가 하나씩 답하며 늘어지지 않게
function bareConfirm(s, i) {
  const d = s.decisions[i.id];
  return isReady(s, i) && d.action === 'confirm' && !d.note.trim() && !commentsOf(d).length;
}

// 처리 한 줄의 화살표 뒤: `승인`, `기각(필요 없음): 덧붙인 말`, `승인 C2 커밋하고 푸시한다`, `보류`. 보류 메모는 보내지 않는다
// 처리 없이 코멘트만 단 사안은 `코멘트`
function decisionTail(item, d) {
  if (d.action === 'hold') return '보류';
  if (!d.action) return LABEL.comment;
  const c = d.choice && choiceOf(item, d.choice);
  const head = `${LABEL[d.action]}${d.chip ? `(${d.chip})` : ''}${c ? ` C${c.n} ${c.text}` : ''}`;
  return d.note.trim() ? `${head}: ${d.note.trim()}` : head;
}
// 세션 기록에 남길 의견. 칩과 고른 행을 앞에 붙인다: `(필요 없음) 덧붙인 말`, `(C2 커밋하고 푸시한다)`
function decisionNote(item, d) {
  const c = d.action !== 'hold' && d.choice && choiceOf(item, d.choice);
  const tag = d.action === 'hold' ? '' : d.chip || (c ? `C${c.n} ${c.text}` : '');
  return [tag && `(${tag})`, d.note.trim()].filter(Boolean).join(' ');
}
// 코멘트 줄: `  c1 "고른 말" → 코멘트`. 사안 줄 바로 아래에 붙는다. 고른 말은 60자까지. 보류한 사안의 코멘트는 보내지 않는다
const sentComments = d => (d.action === 'hold' ? [] : commentsOf(d));
const commentLines = d => sentComments(d).map(c => `  c${c.n} "${clip(oneLine(c.quote), 60)}" → ${oneLine(c.text)}`);
// 서버에 남길 결정. 코멘트는 결정과 함께 남아 답변 카드가 그 문단과 코멘트를 다시 보여 준다
const decisionRows = (s, ready) => ready.map(i => {
  const d = s.decisions[i.id];
  return { id: i.id, action: actOf(d), note: decisionNote(i, d), comments: sentComments(d) };
});

function compose(s) {
  const lines = [];
  if (summaryNote(s)) lines.push(`종합 의견에 대해: ${summaryNote(s)}`);
  const confirmed = allItems(s).filter(i => bareConfirm(s, i)).map(i => `#${i.id}`);
  for (const i of allItems(s).filter(i => isReady(s, i) && !bareConfirm(s, i))) {
    const d = s.decisions[i.id];
    const head = `${isHeld(s, i.id) ? '보류 해제: ' : ''}#${i.id} ${label(i)} ${i.title}`;
    lines.push(`${head} → ${decisionTail(i, d)}`, ...commentLines(d));
  }
  if (confirmed.length) lines.push(`확인: ${confirmed.join(', ')} 사안 종료됨.`);
  lines.push(...mapLines(s));
  lines.push(...specLines(s));
  if (s.wrapup) lines.push(WRAPUP);
  if (s.extra.trim()) lines.push(s.extra.trim());
  return lines.join('\n');
}

// 렌더 조각
function renderTabs() {
  // 사용자를 기다리는 탭이 있으면 브라우저 탭 제목에도 표시한다. 다른 창을 보고 있어도 알 수 있게
  const waiting = sessions.filter(s => s.status === 'attention').length;
  document.title = waiting ? `(${waiting}) 확인 필요 · Overseer` : 'Overseer';
  $('#tabs').innerHTML = tabSessions().map(s => {
    const n = allItems(s).filter(i => statusOf(s, i) === 'todo').length;
    const used = usageLines(s);
    return `<button class="tab ${!ui.page && s.id === ui.cur ? 'on' : ''}" data-tab="${s.id}" title="${esc(s.cwd || s.project)}${s.args ? `\n${esc(s.agent)} ${esc(s.args)}` : ''}${used ? `\n\n사용량\n${esc(used)}` : ''}">
      <span class="dot ${s.status}"></span>${esc(s.project)} <span class="agent">${s.agent}</span>
      ${n ? `<span class="badge">${n}</span>` : ''}${LIVE ? `<span class="tab-x" data-close="${s.id}" title="탭 닫기 (세션 종료)">×</span>` : ''}</button>`;
  }).join('') + `<button class="tab add" data-newtab title="${LIVE ? '새 세션' : '새 세션 (목업)'}">+</button>`;
  renderUsage();
}

// 에이전트의 사용 한도 행. 초기화 시각이 지난 창은 비운 것으로 본다. 새 값은 다음 응답 뒤에 온다
function usageRows(s) {
  return (usage[s?.agent]?.limits || []).map(r => {
    const reset = r.resets_at ? Date.parse(r.resets_at) : NaN;
    const passed = reset <= Date.now();
    return { ...r, reset, passed, percent: passed ? 0 : r.percent, severity: passed ? 'normal' : r.severity };
  });
}

const monthTime = ms => { const d = new Date(ms); return `${d.getMonth() + 1}/${d.getDate()} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };
const USAGE_STATE = { warning: '주의', critical: '위험' };
// 한도 행의 색. 순서가 아니라 행 종류를 따른다(5시간 행이 끼어도 주간 전체는 늘 파랑). [CSS 클래스, 툴팁 색 이름]
const USAGE_COLOR = {
  weekly_all: ['all', '파랑'], weekly_scoped: ['model', '빨강'], weekly_opus: ['model', '빨강'], weekly_sonnet: ['model', '빨강'],
  session: ['session', '초록'],
};
const usageColor = r => USAGE_COLOR[r.kind] || ['other', '회색'];

// 사용량 글. 막대는 색만 보이니 행 이름, 비율, 초기화 시각은 툴팁 글로 읽는다
function usageLines(s) {
  const rows = usageRows(s);
  if (!rows.length) return '';
  const u = usage[s.agent];
  const lines = rows.map(r => {
    const state = r.percent >= 100 ? '한도 도달' : USAGE_STATE[r.severity];
    const reset = r.passed ? '초기화됨' : Number.isNaN(r.reset) ? '' : `${monthTime(r.reset)} 초기화`;
    return `${usageColor(r)[1]} ${r.label} ${Math.round(r.percent)}%${state ? ` (${state})` : ''}${reset ? ` · ${reset}` : ''}`;
  });
  lines.push(`${monthTime(Date.parse(u.at))} 기준${u.status === 'ok' ? '' : ` · 갱신 실패: ${u.message}`}`);
  return lines.join('\n');
}

// 헤더 맨 아래 화면 너비 전체의 사용량 막대. 지금 탭 에이전트의 한도 행을 한 줄에 반투명하게 겹친다
function renderUsage() {
  const s = cur();
  const rows = usageRows(s);
  const el = $('#usage');
  el.hidden = !rows.length;
  if (!rows.length) return;
  el.classList.toggle('stale', usage[s.agent].status !== 'ok');
  el.title = `${s.agent} 사용량\n${usageLines(s)}`;
  // 긴 막대부터 그려 짧은 막대가 위에 온다. 겹친 구간은 짧은 쪽 색이 앞서고, 넘친 구간은 긴 쪽 색만 남아 두 끝이 다 보인다
  el.innerHTML = [...rows].sort((a, b) => b.percent - a.percent)
    .map(r => `<b class="u-${usageColor(r)[0]}" style="width:${r.percent}%"></b>`).join('');
}

function stateChip(s, item) {
  const st = statusOf(s, item);
  const d = st === 'done' || st === 'held' ? s.sent[item.id] : s.decisions[item.id];
  const a = actOf(d);
  if (!a) return '';
  return `<span class="state s-${a} ${st === 'done' || st === 'held' ? 'sent' : ''}">${LABEL[a]}</span>`;
}

// 보존 사안을 승인하거나 답해서 보냈으면 영속 지식에 들어간 것으로 본다
// 실제 모드에서는 아카이브의 기록 번호를 보인다. 뒤에 대체된 기록이면 대체됨
function keptBadge(s, item) {
  // 사안 ID 는 프로젝트 안에서 겹치지 않는다. 상위 폴더 기록은 다른 프로젝트의 사안이라 뺀다
  const rec = (s.records || []).find(r => !r.inherited && r.item_id === item.id);
  if (rec) {
    return rec.status === 'active' ? `<span class="kept" title="${esc(rec.text)}">보존 ${rec.ref}</span>`
      : `<span class="kept old" title="뒤의 기록으로 대체됨">대체됨 ${rec.ref}</span>`;
  }
  const d = s.sent[item.id];
  return item.tag && d && ['approve', 'answer'].includes(d.action) ? '<span class="kept">보존됨</span>' : '';
}

// 보존 사안의 형식 경고. [D] 는 한 줄 60자, [W] 는 `용어: 뜻` 에 뜻 20자 안팎(30자 넘으면 경고)
function keepWarnings(item) {
  const warn = [];
  if (item.tag === 'D' && item.title.length > 60) warn.push(`결정이 60자를 넘는다 (${item.title.length}자)`);
  if (item.tag === 'W') {
    const i = item.title.indexOf(':');
    if (i < 0) warn.push('`용어: 뜻` 형식이 아니다');
    else if (item.title.slice(i + 1).trim().length > 30) warn.push(`뜻이 길다 (${item.title.slice(i + 1).trim().length}자, 20자 안팎)`);
  }
  return warn.map(w => `<div class="bs warn">${esc(w)}</div>`).join('');
}

// 대체 대상: `대체: D-3` 이 가리키는 기록을 옆에 보여 준다. 없거나 이미 대체된 기록이면 경고
function replaceBlock(s, item) {
  const ref = (item.body.match(REPLACES) || [])[1];
  if (!ref || !LIVE) return '';
  const own = (s.records || []).find(r => !r.inherited && r.item_id === item.id);
  const target = (s.records || []).find(r => r.ref === ref);
  let row;
  if (!target) row = `<div class="bs warn">${ref} 없는 기록</div>`;
  else if (target.status === 'retired') row = `<div class="bs warn">${ref} 폐기된 기록: ${esc(target.text)}</div>`;
  else if (target.status !== 'active' && !(own && target.replaced_by === own.ref)) row = `<div class="bs warn">${ref} 이미 대체된 기록: ${esc(target.text)}</div>`;
  else row = `<div class="bs"><span class="iid">${ref}</span> ${esc(target.text)}${target.note ? `<span class="bd">메모: ${esc(target.note)}</span>` : ''}</div>`;
  return `<div class="basis"><div class="basis-label">대체 대상</div>${row}</div>`;
}

// 보존 사안의 근거: 인용한 사안에 사용자가 실제로 보낸 결정을 옆에 보여 준다
// 근거가 없거나 사용자 결정이 없는 사안을 인용했으면 경고한다. 에이전트가 가정으로 올린 기록을 걸러 내려는 것
function basisBlock(s, item) {
  if (!item.tag) return '';
  const ids = basisOf(item);
  const rows = ids.map(id => {
    const src = findItem(s, id);
    if (!src) return `<div class="bs warn">#${id} 찾을 수 없는 사안</div>`;
    const d = s.sent[id];
    if (!d) return `<div class="bs warn"><span class="iid">#${id}</span> ${esc(src.title)}<span class="bd">사용자 결정 없음</span></div>`;
    return `<div class="bs"><span class="iid">#${id}</span> ${esc(src.title)}<span class="bd a-${d.action}">${LABEL[d.action]}${d.note ? `: ${esc(d.note)}` : ''}</span></div>`;
  });
  if (!ids.length) rows.push('<div class="bs warn">근거 사안 없음. 사용자 결정 없이 올린 기록일 수 있다</div>');
  return `<div class="basis"><div class="basis-label">근거 결정</div>${rows.join('')}${keepWarnings(item)}</div>${replaceBlock(s, item)}`;
}

// 의견이 꼭 필요한데 비어 있을 때의 안내. 칩이 있는 처리는 칩으로도 채울 수 있다
function noteHint(item, d) {
  if (!d.action || !needsNote(item, d.action) || filled(item, d)) return '';
  return chipsFor(item, d.action).length ? '칩을 고르거나 내용을 적어야 전송된다' : '내용을 적어야 전송된다';
}

function decideBlock(s, item) {
  if (!editable(s, item.id)) {
    const sd = s.sent[item.id];
    // 이번에 보낸 것은 칩과 고른 행을 따로 들고 있다. 다시 켠 뒤에는 기록의 의견에 이미 붙어 있다
    const note = sd.chip || sd.choice ? decisionNote(item, sd) : sd.note;
    return `<div class="sent-note"><b>${LABEL[sd.action]}</b>${note ? ` · ${esc(note)}` : ''}</div>`;
  }
  const d = s.decisions[item.id] || { action: '', note: '' };
  const group = chipGroup(item, d);
  const chips = group && !d.choice ? chipsFor(item, group) : [];
  const required = d.action && needsNote(item, d.action) && !d.chip && !d.choice;
  // 선택지 행이 있으면 숫자키는 행부터 센다. Enter 로 첫 처리를 고르지 않는다
  const k = choicesOf(item).length;
  const on = a => !d.choice && (d.action === a || (d.action === 'hold' && group === a));
  return `<div class="decide">
    <div class="seg">${actionsFor(item).map(([a], n) =>
      `<button class="a-${a} ${on(a) ? 'on' : ''}" data-act="${a}" data-id="${item.id}">${LABEL[a]}<kbd>${k + n + 1}</kbd>${n || k ? '' : '<span class="kbd-or">|</span><kbd>Enter</kbd>'}</button>`).join('')}</div>
    ${chips.length ? `<div class="chips">${chips.map(c =>
      `<button class="chip a-${group} ${(c === HOLD_CHIP ? d.action === 'hold' : d.chip === c) ? 'on' : ''}" data-chip="${esc(c)}" data-id="${item.id}">${esc(c)}</button>`).join('')}</div>` : ''}
    ${d.action ? `<textarea class="note ${required ? 'required' : ''}" data-note="${item.id}" placeholder="${esc(PLACEHOLDER[d.choice ? 'choice' : d.action])}">${esc(d.note)}</textarea>
    <div class="hint" data-hint="${item.id}">${noteHint(item, d)}</div>` : ''}
  </div>`;
}

// 본문의 선택지 줄을 카드 안의 행으로. 행을 누르면 제안은 그 안대로 승인, 질문은 그 안으로 답변이다
function choiceRows(s, item) {
  const cs = choicesOf(item);
  if (!cs.length) return '';
  const live = editable(s, item.id);
  const d = (live ? s.decisions[item.id] : s.sent[item.id]) || {};
  return `<div class="choices">${cs.map((c, n) => {
    const inner = `<span class="cn">C${c.n}</span><span class="ct">${inline(c.text)}</span>${live ? `<kbd>${n + 1}</kbd>` : ''}`;
    const on = d.choice === c.n ? 'on' : '';
    return live ? `<button class="choice ${on}" data-choice="${c.n}" data-id="${item.id}">${inner}</button>` : `<div class="choice ${on}">${inner}</div>`;
  }).join('')}</div>`;
}

// 답변 사안이 가리키는 코멘트. 제목은 코멘트 번호(`c1`), 출처는 코멘트를 단 사안이다. 찾지 못하면 null 이고 보통 카드로 그린다
function answered(s, item) {
  if (item.kind !== '답변' || !item.parent) return null;
  const m = item.title.match(/^c\s*(\d+)/i);
  return (m && commentsOf(s.sent[item.parent]).find(c => c.n === Number(m[1]))) || null;
}
// 답변 카드 윗부분: 코멘트를 단 문단(고른 말은 칠한다)과 그 밑의 코멘트 메모지. 에이전트는 답만 쓰고 이 부분은 패널이 남겨 둔 것으로 그린다
function answerHead(c) {
  return `<div class="cmt-ctx">${esc(c.before)}<mark>${esc(c.quote)}</mark>${esc(c.after)}</div><div class="cmt-note under">${esc(c.text)}</div>`;
}

// 선택된 카드 머리 오른쪽 끝에만 보이는 선택 해제 버튼
const UNPICK = `<button class="unpick" data-unpick title="선택 해제 (Esc)" aria-label="선택 해제"><svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="8" cy="8" r="6"/><path d="M3.8 12.2 12.2 3.8"/></svg></button>`;

// 현재 턴 카드는 늘 펼쳐 두고 접지 않는다. 이전 턴 카드만 머리를 눌러 접고 편다. 접힌 카드는 본문을 그리지 않는다
// veil: 커맨드 패널 맨 아래의 보류 카드. 카드 모양 그대로 흐린 막을 씌운다
function card(s, item, isCur, prefix = 'c', veil = false) {
  const open = isCur || ui.open.has(item.id);
  const mods = itemModules(s, item);
  const asked = answered(s, item);
  const body = splitChoices(item.body).body;
  const held = veil ? `<div class="veil"><div class="veil-title"><span>TURN ${turnOf(item.id)}</span> - ${esc(item.title)}</div>
      <div class="veil-why ${s.sent[item.id]?.note ? '' : 'none'}">${esc(s.sent[item.id]?.note || '보류 이유 없음')}</div>
      <div class="veil-btns"><button data-unhold="${item.id}" title="막을 걷고 다시 처리를 고른다">꺼내기</button><button data-closeheld="${item.id}" title="에이전트에게 보내지 않고 끝낸다">닫기</button></div></div>` : '';
  return `<article class="card k-${esc(item.kind)} st-${statusOf(s, item)} ${open ? 'open' : ''} ${isCur ? 'fixed' : ''} ${veil ? 'held-card' : ''}" id="${prefix}-${item.id}" data-id="${item.id}">
    <div class="card-head" ${isCur ? '' : `data-toggle="${item.id}"`}>
      <div class="meta">
        <span class="kind k-${esc(item.kind)}">${esc(item.kind)}</span>${item.tag ? `<kbd class="tag" title="${TAGS[item.tag] || ''}">${esc(item.tag)}</kbd>` : ''}
        <span class="iid">#${item.id}</span>
        ${item.parent ? `<button class="parent" data-jump="${item.parent}" title="출처 사안">← #${item.parent}</button>` : ''}
        <span class="spacer"></span>${keptBadge(s, item)}${stateChip(s, item)}${isCur ? '' : '<span class="chev">›</span>'}${UNPICK}
      </div>
      ${asked ? `<div class="title cmt-title">${esc(clip(oneLine(asked.text), 80))}</div>` : `<div class="title">${esc(item.title)}</div>`}
      ${mods.length ? `<div class="mods">${mods.map(m => `<button data-mod="${esc(m)}" title="모듈 패널에서 보기">${(([p, n]) => `${mpPkgHead(s, p, 'mod-pkg')}${esc(n)}`)(mpSplit(s, m))}</button>`).join('')}</div>` : ''}
    </div>
    ${open ? `<div class="card-body">${asked ? answerHead(asked) : ''}<div class="md">${md(item.tag ? body.replace(BASIS, '').replace(REPLACES, '') : body)}</div>${choiceRows(s, item)}${basisBlock(s, item)}${veil ? '' : decideBlock(s, item)}</div>` : ''}${held}
  </article>`;
}

// 턴 머리의 입력문은 두 줄까지만. ⋮ 를 누르면 펼친다
// 짧아서 ⋮ 가 없어도 그 자리를 비워 둔다. 기둥마다 머리 높이가 같아야 카드 줄이 맞는다
// 접힌 머리에는 앞 세 줄만 넣는다. 보이는 것은 두 줄뿐인데 전문을 넣으면 브라우저가 자르기 전에 전체 줄바꿈을 계산한다
// 입력문은 보낸 메시지 전체라 길다(처리 줄, 붙여 넣은 글)
function promptBlock(turn, text) {
  const open = ui.promptOpen.has(turn);
  const lines = text.split('\n');
  const long = lines.length > 2 || text.length > 70;
  const shown = open ? text : lines.slice(0, 3).map(l => l.slice(0, 300)).join('\n');
  return `<div class="col-prompt ${open ? 'open' : ''}">${esc(shown)}</div>
    ${long ? `<button class="more ${open ? 'open' : ''}" data-prompt="${turn}" title="${open ? '접기' : '펼치기'}">⋮</button>` : '<span class="more none">⋮</span>'}`;
}

// 종합 의견 카드: 응답에서 첫 사안 앞에 쓴 글. 피드백은 선택이고 승인 조건에 들지 않는다
// 사안 카드처럼 선택할 수 있다. 선택 id 는 sum-<턴 ID>. 이어진 사안은 없다
function summaryCard(s, t, isCur, prefix = 'c') {
  if (!t.preamble) return '';
  const sent = s.summarySent[t.id];
  const input = isCur && !s.running
    ? `<textarea class="note" data-summary="${t.id}" placeholder="종합 의견에 대한 피드백 (선택)">${esc(s.summary[t.id] || '')}</textarea>`
    : sent ? `<div class="sent-note"><b>피드백</b> · ${esc(sent)}</div>` : '';
  return `<article class="card summary" id="${prefix}-sum-${t.id}" data-id="sum-${t.id}">
    <div class="card-head"><div class="meta"><span class="kind k-종합">종합 의견</span><span class="spacer"></span>
      ${isCur ? '<kbd class="hk" title="Home 키로 이동">Home</kbd>' : ''}
      ${sent ? '<span class="state s-confirm sent">피드백</span>' : ''}${UNPICK}</div></div>
    <div class="card-body"><div class="md">${md(t.preamble)}</div>${input}</div>
  </article>`;
}

function column(s, t, isCur, prefix = 'c') {
  const todo = t.items.filter(i => statusOf(s, i) === 'todo').length;
  return `<section class="col ${isCur ? 'col-cur' : 'col-prev'}" data-col="${t.id}">
    <header class="col-head">
      <div class="col-title"><b>TURN ${turnLabel(t)}${t.wrapup ? '<i class="wrap-tag">정리</i>' : ''}${t.work ? `<i class="wrap-tag work" title="사용자가 아니라 서버가 넣은 글로 시작한 턴">${esc(t.work)}</i>` : ''}${t.after ? `<i class="wrap-tag" title="이 턴 앞에서 에이전트 맥락이 바뀌었다">${esc(t.after)}</i>` : ''}${t.parts > 1 ? `<i class="wrap-tag" title="작업 중에 넣은 입력까지 이어서 처리해 응답이 ${t.parts}번 나온 턴">응답 ${t.parts}</i>` : ''}</b><span>사안 ${t.items.length}${todo ? ` · 미처리 ${todo}` : ''}</span></div>
      ${promptBlock(t.id, t.prompt)}
    </header>
    <div class="col-items">${summaryCard(s, t, isCur, prefix)}${sorted(t.items).map(i => card(s, i, isCur, prefix)).join('')}</div>
  </section>`;
}

// 커맨드 패널의 카드 열. 현재 턴 사안, 다른 턴에서 아직 처리할 사안(보류에서 꺼낸 것 포함), 맨 아래에 보류한 사안
// last: 지금 맥락의 마지막 턴. 맥락을 지운 뒤 아직 응답이 없으면 null 이고 앞 맥락에서 남은 사안만 보인다
// 턴 머리의 맥락 바뀜 표시. 디렉터 화면에는 클리어한 자리를 표시하지 않는다
const shownAfter = t => t.after && !(ui.page === 'overseer' && t.after === 'clear');
function commandColumn(s, last) {
  const here = new Set(last ? last.items.map(i => i.id) : []);
  const veiled = i => statusOf(s, i) === 'held' && !ui.unveil.has(i.id);
  const others = allItems(s).filter(i => !here.has(i.id) && !veiled(i)
    && (['todo', 'ready'].includes(statusOf(s, i)) || ui.unveil.has(i.id)));
  // 보류함에서 닫은 사안은 에이전트에게 보내지 않고 끝낸 것이라 보이지 않는다
  const closed = i => s.sent[i.id]?.action === 'close';
  const live = [...(last ? sorted(last.items) : []).filter(i => !veiled(i) && !closed(i)), ...others];
  const held = allItems(s).filter(veiled);
  const todo = live.filter(i => statusOf(s, i) === 'todo').length;
  const head = last
    ? `<div class="col-title"><b>TURN ${turnLabel(last)}${last.wrapup ? '<i class="wrap-tag">정리</i>' : ''}${last.work ? `<i class="wrap-tag work" title="사용자가 아니라 서버가 넣은 글로 시작한 턴">${esc(last.work)}</i>` : ''}${shownAfter(last) ? `<i class="wrap-tag" title="이 턴 앞에서 에이전트 맥락이 바뀌었다">${esc(last.after)}</i>` : ''}${last.parts > 1 ? `<i class="wrap-tag" title="작업 중에 넣은 입력까지 이어서 처리해 응답이 ${last.parts}번 나온 턴">응답 ${last.parts}</i>` : ''}</b><span>사안 ${last.items.length}${todo ? ` · 미처리 ${todo}` : ''}</span></div>
      ${promptBlock(last.id, last.prompt)}`
    : `<div class="col-title"><b>TURN ${nextTurnLabel(s)}</b><span>${todo ? `앞 맥락 미처리 ${todo}` : ''}</span></div>`;
  const empty = !last && !live.length
    ? `<div class="empty">${s.running ? '에이전트 작업 중. 턴이 끝나면 사안 카드가 생긴다' : s.turns.length ? '맥락을 지웠다' : '아직 사안 없음'}<br>
      <small>${s.running ? '' : s.turns.length ? '아래 지시 칸이나 터미널 창에서 입력한다'
        : '아래 지시 칸이나 터미널 창에서 첫 입력을 한다. 시작 확인 창은 터미널에서 처리한다'}</small></div>` : '';
  return `<section class="col col-cur" data-col="cmd">
    <header class="col-head">${head}</header>
    <div class="col-items">${last ? summaryCard(s, last, true) : ''}${empty}${live.map(i => card(s, i, true)).join('')}${held.length
      ? `<div class="held-sep">보류 ${held.length}</div>${held.map(i => card(s, i, true, 'c', true)).join('')}` : ''}</div>
  </section>`;
}

async function closeHeld(id) {
  const s = cur();
  if (LIVE) { await api(`/api/tabs/${s.id}/close-held`, 'POST', { ids: [id] }); return; }
  s.sent[id] = { action: 'close', note: '' };
  render();
}

// 꺼내기: 막을 걷고 처리할 카드 쪽으로 올린다. 처리를 고르면 다음 메시지에 '보류 해제:' 로 실린다
function unhold(id) {
  ui.unveil.add(id);
  ui.active = id;
  render();
  raise(id);
  flash(cardEl(id));
}

// 모델 교체: 커맨드 패널 머리줄 톱니 옆. 고른 모델은 그 탭에 남고, 쉴 때 그 모델로 다시 띄운다
// 목록은 에이전트 종류마다 CLI 가 알려 준 그대로다(models). 이 탭의 종류를 먼저, 다른 종류는 이름 줄 아래에 둔다
// 다른 종류의 모델을 고르면 그 탭이 그 CLI 로 바뀌어 새 대화로 뜬다
// Claude Code 의 별칭(opus 등)은 지금 가리키는 버전을 함께 보이고, 버전을 못 박은 값은 아래 묶음에 둔다
// 서버가 탭 상태에 마지막 응답의 모델 ID(s.model)와 패널에서 고른 값(s.modelPick)을 싣는다
const AGENT_NAMES = { claude: 'Claude Code', agy: 'Antigravity (agy)' };
const isAlias = m => !m.value.startsWith('claude-');
const modelList = s => models[s.agent]?.models || [];
// 메뉴에 놓을 종류 순서: 이 탭의 종류, 그 밖의 종류. 목록이 빈 종류는 뺀다
const modelAgents = s => [s.agent, ...Object.keys(models).filter(a => a !== s.agent)].filter(a => models[a]?.models?.length);
// 모델 ID(claude-opus-5-5)의 화면 이름. 별칭 쪽 이름(버전 포함)을 먼저 쓴다
function modelName(list, id) {
  const hit = list.find(m => m.resolvedModel === id && m.value !== 'default') || list.find(m => m.resolvedModel === id);
  return hit ? hit.displayName : id;
}
// 목록 한 줄의 이름. 기본은 지금 가리키는 모델을 붙인다
const modelLabel = (list, m) => m.value === 'default' ? `기본 · ${modelName(list, m.resolvedModel)}` : m.displayName;
// 지금 고른 항목. 패널에서 고른 값이 있으면 그것, 없으면 지금 모델을 가리키는 항목(Claude Code 는 별칭)
const modelCurrent = (list, s) => list.find(m => m.value === s.modelPick)
  || list.find(m => (s.agent !== 'claude' || isAlias(m)) && m.value !== 'default' && m.resolvedModel === s.model);
function modelButton(s) {
  const list = modelList(s), agents = modelAgents(s);
  if (!agents.length || !s.alive) return '';
  const open = ui.modelMenu === s.id, now = modelCurrent(list, s);
  // 고른 모델은 그 탭에 남고, 쉴 때 그 모델로 이어서 다시 띄운다. 작업 중에 골라도 작업이 끝난 뒤에 바뀐다
  const row = (agent, items) => m => {
    const on = agent === s.agent && m === now;
    const tip = agent === s.agent ? m.description || '' : `고르면 이 탭이 ${AGENT_NAMES[agent] || agent} 로 바뀌어 새 대화로 뜬다`;
    return `<button type="button" role="menuitemradio" aria-checked="${on}" class="${on ? 'on' : ''}" data-model-pick="${esc(m.value)}" data-model-agent="${esc(agent)}"
      title="${esc(tip)}"><span>${esc(modelLabel(items, m))}</span>${m.value === 'default' ? '' : `<code>--model ${esc(m.value)}</code>`}</button>`;
  };
  // 종류가 둘 이상이면 종류마다 이름 줄을 단다. Claude Code 는 별칭 다음에 버전을 못 박은 값을 묶는다
  const group = agent => {
    const items = models[agent].models, head = agents.length > 1 ? `<div class="mm-group">${esc(AGENT_NAMES[agent] || agent)}</div>` : '';
    if (agent !== 'claude') return head + items.map(row(agent, items)).join('');
    const pinned = items.filter(m => !isAlias(m));
    return head + items.filter(isAlias).map(row(agent, items)).join('')
      + (pinned.length ? `<div class="mm-group">버전 지정</div>${pinned.map(row(agent, items)).join('')}` : '');
  };
  const menu = open ? `<div class="model-menu" role="menu">${agents.map(group).join('')}</div>` : '';
  // 첫 응답 전에는 어느 모델인지 모른다
  const label = s.modelPick && now ? modelLabel(list, now) : s.model ? modelName(list, s.model) : '모델';
  const own = models[s.agent];
  const stale = own && own.status !== 'ok' ? `\n목록을 새로 받지 못했다: ${own.message || own.status}` : '';
  return `<span class="model-wrap"><button class="model-btn ${open ? 'on' : ''}" data-model-menu
    title="모델 교체. 고르면 이 탭에만 적용되고, 쉴 때 그 모델로 이어서 다시 띄운다${esc(stale)}">${esc(label)} ▾</button>${menu}</span>`;
}
// 모델 메뉴를 열 때마다 서버가 CLI 에 목록을 다시 묻게 한다. 지난 목록을 먼저 보이고, 바뀐 것이 있으면 models 알림으로 다시 그린다
function refreshModels() {
  if (LIVE) fetch('/api/models/refresh', { method: 'POST' }).catch(() => {});
}
function closeModelMenu() {
  ui.modelMenu = null;
  $('.model-menu')?.remove();
  $('.model-btn.on')?.classList.remove('on');
}
async function pickModel(s, value, agent = s.agent) {
  closeModelMenu();
  if (!(models[agent]?.models || []).some(m => m.value === value)) return;
  // 고른 모델은 그 탭에 남고, 서버가 쉴 때 그 모델로 이어서 다시 띄운다. 바뀐 상태(modelPick, agent)는 탭 알림으로 온다. 목업은 화면만 바꾼다
  if (LIVE) { await api(`/api/tabs/${s.id}/model`, 'POST', { value, agent }); return; }
  s.modelPick = value;
  s.agent = agent;
  render();
}

// 보내기 줄: 정리 요청, 추가 지시, /clear, 보내기. 작업 중이면 보낸 메시지를 접어 보인다
function sendLabel(s) {
  const { done, total } = progress(s);
  const maps = mapCount(s), specs = specCount(s);
  if (s.starting) return '시작 대기';
  if (ui.sending === s.id) return '보내는 중';
  return `보내기<span class="send-n">${total ? `${done}/${total}` : ''}${maps ? ` · 지도 ${maps}` : ''}${specs ? ` · 스펙 ${specs}` : ''}</span>`;
}

// fresh: 처리할 카드가 없는 새 맥락(첫 실행, /clear 뒤). 지시 칸을 늘 열어 두고 거기서 첫 입력을 한다
function sendBar(s, fresh = false) {
  if (!s.alive) {
    return `<div class="send-bar"><div class="run-line">세션 꺼짐. 작성 중인 처리는 그대로 남는다${s.launch ? `<span class="env-line">환경: ${esc(s.launch)}</span>` : ''}</div>
      <button class="primary send" data-resume="${s.id}">이어서 띄우기</button></div>`;
  }
  const run = s.running ? `<details class="run-line"><summary><span class="dot working"></span>TURN ${nextTurnLabel(s)} 에이전트 작업 중</summary>
    <div class="run-msg">${esc(s.running)}</div></details>` : '';
  // 보내는 동안은 지시 칸을 잠근다. 보낸 뒤 비운다
  const lock = ui.sending === s.id ? 'readonly' : '';
  const extra = fresh
    ? `<textarea class="note" data-extra ${lock} placeholder="에이전트에게 보낼 지시. 보내기로 터미널에 입력된다">${esc(s.extra)}</textarea>`
    : ui.extraOpen || s.extra.trim()
    ? `<textarea class="note" data-extra ${lock} placeholder="추가 지시 (선택). 카드와 상관없는 지시. 보낼 메시지 끝에 붙는다">${esc(s.extra)}</textarea>` : '';
  return `<div class="send-bar">${run}${extra}
    <div class="send-row">
      <button class="wrapup ${s.wrapup ? 'on' : ''}" id="btn-wrapup" title="다음 세션에도 유효한 용어와 결정을 보존 사안으로 올리게 한다">정리 요청 ${s.wrapup ? '켬' : '끔'}</button>
      ${fresh ? '' : `<button class="bar-btn ${ui.extraOpen ? 'on' : ''}" data-extra-toggle title="카드와 상관없는 지시를 덧붙인다">+ 지시</button>`}
      <button class="clear-ctx" id="btn-clear" title="고른 처리를 패널에만 저장하고 에이전트 맥락을 지운다. 에이전트에게는 보내지 않는다">/clear</button>
      <button class="primary send" id="btn-send" ${canSend(s) ? '' : 'disabled'}>${sendLabel(s)}</button>
    </div></div>`;
}

// 에이전트가 사용자를 기다리느라 멈췄을 때 흐름 위에 띄우는 띠
// 권한 확인을 포함한 모든 확인은 터미널에서 답한다. 띠는 알리고 터미널을 열어 준다
function attentionBar(s) {
  if (!LIVE || !s) return '';
  // 띄운 뒤 시작 훅이 아직 오지 않았다. 폴더 신뢰 같은 시작 확인 창이 터미널에 떠 있을 수 있다
  if (s.starting) {
    return `<div class="attn"><div class="attn-head"><span class="attn-tag">시작 중</span><span>시작 확인 창이 떠 있으면 터미널에서 처리한다. 그때까지 패널에서 보낼 수 없다</span>
      <button data-open-term>터미널 열기</button></div></div>`;
  }
  if (s.attention) {
    return `<div class="attn"><div class="attn-head"><span class="attn-tag">터미널 확인 필요</span><span>${esc(s.attention.message || '')}</span>
      <button data-open-term>터미널 열기</button></div></div>`;
  }
  return '';
}

// 기록 창의 폐기. 지우지 않고 세션 목록에서만 뺀다. 사유는 이력에 남고, 열린 세션에는 다음 입력 때 알린다
async function retireRecord(ref) {
  const s = cur();
  const rec = (s.records || []).find(r => r.ref === ref);
  if (!rec) return;
  const reason = prompt(`${ref} ${rec.text}\n\n폐기하면 다음 세션부터 목록에서 빠진다. 기록과 이력은 남는다.\n사유(비워도 된다)`, '');
  if (reason === null) return;
  await api(`/api/tabs/${s.id}/records/retire`, 'POST', { ref, reason });
}

// 화면 본문. html 은 지난 턴 띠와 커맨드 패널, cols 는 지난 턴 기둥들 [{ id, html }] (접혀 있으면 null)
// 오버시어 페이지에서는 디렉터 세션을 그린다. 지난 턴 흐름과 머리줄의 기록, 모델, 설정 단추는 없다
// 모델은 디렉터 카드에서 고르고, 기록과 설정 단추가 여는 창은 탭 화면에 있다
function renderMain(s) {
  const ov = ui.page === 'overseer';
  if (!s && ov) return { html: `<div class="empty">디렉터 세션 없음<br><small>${LIVE ? '패널 서버가 켜질 때 디렉터 세션을 띄운다' : 'MOCK / 연결된 세션 아님'}</small></div>`, cols: null };
  if (!s) return { html: `<div class="empty">열린 세션 없음<br><small>위의 + 로 작업 폴더를 골라 claude 를 띄운다</small></div>`, cols: null };
  const bar = extra => `<header class="pane-bar"><span class="pane-name">커맨드 패널</span><span class="pane-info">턴 ${s.turns.length} · 사안 ${allItems(s).length}</span>
      ${extra}
      ${ov ? '' : `${LIVE ? `<button class="pane-rec ${ui.drawer === 'records' ? 'on' : ''}" data-drawer="records" title="이 프로젝트의 결정 기록과 용어">기록 ${(s.records || []).filter(r => r.status === 'active').length}</button>` : ''}
      ${modelButton(s)}
      <button class="pane-gear ${ui.drawer === 'flow' ? 'on' : ''}" data-drawer="flow" title="커맨드 패널 설정">${GEAR}</button>`}</header>`;
  if (!s.turns.length && !(LIVE && s.alive)) {
    const msg = !s.alive ? '세션 꺼짐' : '아직 사안 없음';
    const sub = !LIVE ? 'MOCK / 연결된 세션 아님' : `${s.launch ? `환경: ${esc(s.launch)}<br>` : ''}<button class="primary" data-resume="${s.id}">이어서 띄우기</button>`;
    return { html: `<section class="cmd-pane">${bar('')}${attentionBar(s)}<div class="empty">${msg}<br><small>${sub}</small></div></section>`, cols: null };
  }
  // 지금 맥락의 턴. /clear 뒤 아직 응답이 없으면 앞 맥락의 마지막 턴은 가운데 칸에 두지 않는다
  // 디렉터는 클리어로 에이전트 맥락만 비운다. 화면의 대화는 끊지 않고 이어서 보이고, 앞 맥락을 접는 단추도 두지 않는다
  const tail = s.turns[s.turns.length - 1];
  const last = tail && (tail.session >= s.session || ov || ui.showOld.has(s.id)) ? tail : null;
  const fresh = !last && !roundItems(s).length;
  const shown = visibleTurns(s);
  const past = shown.filter(t => t !== last);
  const folded = s.turns.length - shown.length;
  const old = !ov && s.turns.some(t => t.session < s.session) && (folded || ui.showOld.has(s.id))
    ? `<button class="pane-rec pane-old ${ui.showOld.has(s.id) ? 'on' : ''}" data-oldturns title="마지막 /clear 앞의 턴">${folded ? `이전 맥락 ${folded}턴 보기` : '이전 맥락 접기'}</button>` : '';
  const strip = ov ? '' : `<button class="past-strip ${ui.past ? 'on' : ''}" data-past title="${ui.past ? '지난 턴 접기' : '지난 턴 펼치기'}" ${past.length ? '' : 'disabled'}><span>지난 턴 · ${past.length}</span></button>`;
  const html = `${strip}
    <section class="cmd-pane">
      ${bar(old)}
      ${attentionBar(s)}
      ${commandColumn(s, last)}
      ${sendBar(s, fresh)}
    </section>`;
  return { html, cols: !ov && ui.past && past.length ? past.map(t => ({ id: t.id, html: column(s, t, false, 'p') })) : null };
}

// 본문을 바꿔 끼운다. 지난 턴 흐름은 같은 탭이면 그대로 두고 글이 바뀐 기둥만 바꾼다
// 바뀌지 않은 기둥은 요소째 남아 브라우저가 다시 배치하지 않고, 기둥마다 세로 스크롤도 그대로다
function patchMain(view, tabId) {
  const main = $('#main');
  let flow = main.querySelector(':scope > .past-flow');
  // 어느 탭의 흐름인지는 요소 속성이 아니라 값으로 둔다. data-tab 은 탭 단추 선택자에 걸린다
  if (flow && (!view.cols || flow._tab !== tabId)) flow = null;
  [...main.childNodes].forEach(n => { if (n !== flow) n.remove(); });
  main.insertAdjacentHTML('afterbegin', view.html);
  if (!view.cols) return;
  if (!flow) {
    main.insertAdjacentHTML('beforeend', '<div class="past-flow"><div class="flow" id="flow"><div class="flow-inner" id="flow-inner"></div></div></div>');
    flow = main.lastElementChild;
    flow._tab = tabId;
  }
  const inner = flow.querySelector('#flow-inner');
  const old = new Map([...inner.children].map(el => [el.dataset.col, el]));
  let prev = null;
  for (const { id, html } of view.cols) {
    let el = old.get(id);
    old.delete(id);
    if (!el || el._html !== html) {
      const tpl = document.createElement('template');
      tpl.innerHTML = html;
      const fresh = tpl.content.firstElementChild;
      fresh._html = html;
      if (el) el.replaceWith(fresh);
      el = fresh;
    }
    const at = prev ? prev.nextElementSibling : inner.firstElementChild;
    if (at !== el) inner.insertBefore(el, at);
    prev = el;
  }
  old.forEach(el => el.remove());
}

const GEAR = `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>`;

// 아카이브 보기: 이 프로젝트의 결정 기록과 용어. 유효한 것 먼저, 대체된 것은 흐리게 뒤에
// 출처 사안이 이 탭에 있으면 눌러서 그 카드로 간다
function recordsHTML(s) {
  const records = (s && s.records) || [];
  // 대체 관계는 그 기록이 있는 폴더 안의 ID(D-3)다. 상위 폴더 기록이면 폴더 이름을 붙여 보인다
  const refOf = (r, ref) => (r.inherited ? `${r.scope}/${ref}` : ref);
  const row = r => {
    const status = r.status === 'active' ? (r.replaces ? `${refOf(r, r.replaces)} 대체` : '')
      : r.status === 'retired' ? `폐기됨 ${(r.retired_at || '').slice(0, 10)}` : `대체됨 → ${refOf(r, r.replaced_by)}`;
    const source = r.tab_id === s.id ? `<button class="parent" data-jump="${esc(r.item_id)}" title="출처 사안으로">#${esc(r.item_id)}</button>`
      : `<span title="다른 탭에서 승인">${r.inherited ? `${esc(r.scope)}/` : ''}#${esc(r.item_id || '')}</span>`;
    // 폐기는 이 프로젝트의 유효한 기록만. 상위 폴더 기록은 그 폴더에서 연 탭에서 폐기한다
    const retire = r.status === 'active' && !r.inherited
      ? `<button class="rec-retire" data-retire="${r.ref}" title="세션 목록에서 뺀다. 기록과 이력은 남는다">폐기</button>` : '';
    return `<div class="rec ${r.status}">
      <div class="rec-head"><span class="rec-ref">${r.ref}</span><span class="rec-text">${esc(r.text)}</span>${retire}</div>
      ${r.note ? `<div class="rec-note">메모: ${esc(r.note)}</div>` : ''}
      ${r.retired_reason ? `<div class="rec-note">폐기 사유: ${esc(r.retired_reason)}</div>` : ''}
      <div class="rec-meta">${[status, source, (r.created_at || '').slice(0, 10)].filter(Boolean).join(' · ')}</div>
    </div>`;
  };
  const order = (a, b) => (a.status !== 'active') - (b.status !== 'active') || a.kind.localeCompare(b.kind) || a.num - b.num;
  const section = (title, list, empty = true) => {
    if (!list.length && !empty) return '';
    return `<div class="rec-sec">${title} <small>${list.filter(r => r.status === 'active').length}</small></div>${list.sort(order).map(row).join('') || '<div class="rec-empty">없음</div>'}`;
  };
  const own = records.filter(r => !r.inherited);
  return `<div class="ps-title">결정 기록과 용어<button class="x" data-drawer="records" title="닫기">×</button></div>
    <div class="rec-intro">${esc(s?.project || '')} 에서 승인한 보존 사안. 유효한 것은 세션 시작 때 에이전트에게 들어간다</div>
    ${section('결정 기록', own.filter(r => r.kind === 'D'))}${section('용어', own.filter(r => r.kind === 'W'))}
    ${section('상위 폴더 기록 <small>이 프로젝트에도 적용</small>', records.filter(r => r.inherited), false)}`;
}

// 오른쪽에서 밀려 나오는 설정창. flow: 커맨드 패널 설정, map: 모듈 패널 설정, global: 전역 설정, records: 아카이브 보기
function drawerHTML() {
  if (ui.drawer === 'records') return recordsHTML(cur());
  if (ui.drawer === 'global') {
    return `<div class="ps-title">전역 설정<button class="x" data-drawer="global" title="닫기">×</button></div>
      <label class="ps-row"><span>테마</span><select id="theme-select">
        <option value="future-industry" ${ui.theme === 'future-industry' ? 'selected' : ''}>FutureIndustry</option>
        <option value="base" ${ui.theme === 'base' ? 'selected' : ''}>Base</option></select></label>
      <div class="ps-row muted"><span>사안 규약</span><code>docs/item-protocol.md</code></div>
      <div class="ps-row muted"><span>캡처 저장</span><code>data/captures/</code></div>`;
  }
  const font = k => `<div class="ps-row"><span>${FONT_KEYS[k]} 글자${k === 'map' ? ' <small>카드 너비도 함께 바뀐다</small>' : ''}</span>
    <span class="stepper"><button data-fs="${k}" data-delta="-1">−</button><b>${ui.fs[k]}</b><button data-fs="${k}" data-delta="1">+</button></span></div>`;
  const check = (key, on, label, sub) => `<label class="ps-row"><span>${label} <small>${sub}</small></span><input type="checkbox" data-pref="${key}" ${on ? 'checked' : ''}></label>`;
  if (ui.drawer === 'map') {
    return `<div class="ps-title">모듈 패널 설정<button class="x" data-drawer="map" title="닫기">×</button></div>${font('map')}
      <div class="ps-row"><span>미리보기 지연 <small>마우스를 올려 두고 임시 강조까지</small></span>
        <span class="stepper"><button data-peek="-0.1">−</button><b>${ui.peekDelay.toFixed(1)}초</b><button data-peek="0.1">+</button></span></div>
      ${check('vocab', ui.vocabFaint, 'l0 공용 모듈로 가는 선 옅게', '선택했을 때만 진하게 보인다')}
      ${check('blast', ui.showBlast, '이번 턴 영향 범위 표시', '이번 턴이 고친 모듈에 기대는 모듈을 옅게 칠한다')}
      ${check('remember', ui.rememberOpen, '펼친 중첩 모듈 기억', '다시 열어도 펼친 상태를 유지한다')}
      <div class="ps-row muted"><span>지도 출처</span><code>lnt map --json</code></div>`;
  }
  return `<div class="ps-title">커맨드 패널 설정<button class="x" data-drawer="flow" title="닫기">×</button></div>${font('cur')}${font('prev')}${font('head')}
    ${check('refs', ui.refs, '언급도 관련으로 보기', '본문에서 #ID 로 언급한 사안도 함께 밝힌다')}`;
}

function renderDrawer() {
  const d = $('#drawer');
  if (ui.drawer) d.innerHTML = drawerHTML();
  d.classList.toggle('open', !!ui.drawer);
  d.classList.toggle('wide', ui.drawer === 'records');
  document.querySelectorAll('[data-drawer]').forEach(b => b.classList.toggle('on', b.dataset.drawer === ui.drawer));
}

function renderTerm(s) {
  envBadge(s);
  if (LIVE) { showTerm(s); return; }
  $('#term-title').textContent = `${s.project} · ${s.agent}`;
  const parts = s.turns.flatMap(t => [`<span class="prompt">&gt; ${esc(t.prompt)}</span>`, esc(t.text)]);
  s.log.forEach(m => parts.push(`<span class="prompt">&gt; ${esc(m)}</span>`));
  $('#term-body').innerHTML = parts.join('\n\n') || '<span class="prompt">&gt; </span>';
}

// 기둥마다 따로 세로 스크롤한다. 다시 그릴 때 기둥별 위치와 정렬용 여백을 되살린다
function colScrolls() {
  return Object.fromEntries([...document.querySelectorAll('.col[data-col]')].map(c => {
    const box = c.querySelector('.col-items, .col-body');
    return [c.dataset.col, { top: box.scrollTop, padTop: box.style.paddingTop, padBottom: box.style.paddingBottom }];
  }));
}

// 다시 그린 횟수. 클릭 처리가 그 사이에 다시 그렸는지 알아본다
let renders = 0;
function render({ keepScroll = true } = {}) {
  renders++;
  const s = cur();
  const prev = $('#flow');
  const scroll = keepScroll && prev ? prev.scrollLeft : null;
  const cols = keepScroll ? colScrolls() : {};
  document.documentElement.dataset.theme = ui.theme;
  if (ui.cur) savePref('overseer.tab', ui.cur);
  renderTabs();
  placePanes();
  patchMain(renderMain(s), s?.id);
  fitNotes();
  $('#term').hidden = !ui.term || !s;
  $('#toggle-term').classList.toggle('on', ui.term);
  // 오버시어 페이지는 탭 화면 자리를 통째로 쓴다. 터미널 단추는 디렉터 세션의 터미널을 연다
  $('#layout').hidden = !!ui.page;
  $('#ov-page').hidden = ui.page !== 'overseer';
  $('#brand').classList.toggle('on', ui.page === 'overseer');
  $('#toggle-term').hidden = !!ui.page && !s;
  if (ui.page === 'overseer') renderOverseer();
  if (s || LIVE) renderTerm(s);
  renderDrawer();

  const flow = $('#flow');
  // 지난 턴 흐름은 오른쪽이 기준점이라 scrollLeft 0 이 오른쪽 끝(최근)이다
  if (flow) flow.scrollLeft = scroll ?? 0;
  if (MP.tab !== ui.cur || MP.stale) renderModules();
  document.querySelectorAll('.col[data-col]').forEach(c => {
    const saved = cols[c.dataset.col];
    if (!saved) return;
    const box = c.querySelector('.col-items, .col-body');
    box.style.paddingTop = saved.padTop;
    box.style.paddingBottom = saved.padBottom;
    box.scrollTop = saved.top;
  });
  showFocus();
  paintComments();
}

// 오버시어 페이지에서는 커맨드 패널(#main)을 디렉터 카드 아래로, 터미널 창을 페이지 오른쪽으로 옮긴다
// 요소째 옮겨 커맨드 패널과 터미널을 그리는 코드를 그대로 쓴다. 탭 화면으로 돌아가면 제자리로
function placePanes() {
  const ov = ui.page === 'overseer';
  const main = $('#main'), term = $('#term');
  const home = ov ? ovCmdHost() : $('#layout');
  if (main.parentElement !== home) { if (ov) home.append(main); else $('#modhost').after(main); }
  const termHome = ov ? $('#ov-page') : $('#layout');
  if (term.parentElement !== termHome) termHome.append(term);
}

// 선택 표시. 화면은 스크롤하지 않고, 이어진 카드만 밝히고 나머지는 흐린다
function showFocus() {
  // 카드를 고르면 스펙 패널의 개체 선택을 푼다. 방향키와 Enter 를 어느 패널이 받을지가 선택으로 갈린다(spec-panel.js)
  if (ui.active && SP.sel) spSelect(null);
  light(ui.active);
  align(ui.active);
}

function light(id) {
  const main = $('#main');
  main.querySelectorAll('.lit, .active').forEach(el => el.classList.remove('lit', 'active'));
  main.classList.toggle('dim', !!id);
  mpRepaint();
  if (!id) return;
  const related = relatedOf(cur(), id);
  main.querySelectorAll('.card[data-id]').forEach(el => { if (related.has(el.dataset.id)) el.classList.add('lit'); });
  main.querySelectorAll(`.card[data-id="${CSS.escape(id)}"]`).forEach(el => el.classList.add('active'));
}

// 다른 턴 기둥에서 이어진 카드를 순서대로 한데 모으고, 그 첫 카드를 선택한 카드 높이에 맞춘다
// 선택한 카드의 기둥과 가로 위치는 건드리지 않는다
function align(id) {
  const boxes = [...document.querySelectorAll('#flow .col-items')];
  const active = cardEl(id);
  const home = active?.closest('.col-items');
  // 선택한 카드의 기둥은 여백도 두어야 카드가 제자리에 있다
  boxes.forEach(box => {
    [...box.children].forEach(c => { c.style.order = ''; });
    if (box !== home) box.style.paddingTop = box.style.paddingBottom = '';
  });
  if (!active) return;
  const related = relatedOf(cur(), id);
  // 순서를 먼저 다 바꾸고, 위치를 한꺼번에 잰 뒤, 여백과 스크롤을 한꺼번에 쓴다
  // 기둥마다 재고 쓰기를 번갈아 하면 기둥 수만큼 배치를 다시 한다
  const moves = [];
  for (const box of boxes) {
    if (box === home) continue;
    const cards = [...box.children];
    const rel = cards.filter(c => related.has(c.dataset.id));
    if (!rel.length) continue;
    // 첫 관련 카드 자리에 관련 카드를 모은다. 그 앞뒤의 다른 카드 순서는 그대로
    const first = cards.indexOf(rel[0]);
    const rest = cards.filter(c => !rel.includes(c));
    [...rest.slice(0, first), ...rel, ...rest.slice(first)].forEach((c, i) => { c.style.order = i; });
    moves.push({ box, rel, cards });
  }
  const top = active.getBoundingClientRect().top;
  const plans = moves.map(({ box, rel, cards }) => {
    const view = box.getBoundingClientRect();
    const y = Math.max(top, view.top) - view.top;
    return {
      box, want: rel[0].getBoundingClientRect().top - view.top + box.scrollTop - y,
      end: cardsEnd(box, cards, view), height: box.clientHeight, pad: parseFloat(getComputedStyle(box).paddingBottom),
    };
  });
  for (const { box, want, end, height, pad } of plans) {
    // 위로 모자라면 위 여백을, 아래로 모자라면 아래 여백을 늘려 맞춘다. 위 여백만큼 카드 끝도 내려간다
    const lift = want < 0 ? -want : 0;
    if (lift) box.style.paddingTop = `${lift}px`;
    const need = want + lift + height - (end + lift);
    if (need > pad) box.style.paddingBottom = `${need}px`;
    box.scrollTop = want + lift;
  }
}

// 기둥 안 카드 끝의 높이. 기둥 스크롤 맨 위 기준
function cardsEnd(box, cards, view = box.getBoundingClientRect()) {
  return Math.max(...cards.map(c => c.getBoundingClientRect().bottom)) - view.top + box.scrollTop;
}

// 기둥을 want 까지 스크롤할 수 있게 아래 여백을 늘린다
// 카드가 적어 기둥이 넘치지 않을 때도 맞도록 여백을 카드 끝에서부터 잰다
function padFor(box, want) {
  const need = want + box.clientHeight - cardsEnd(box, [...box.children]);
  if (need > parseFloat(getComputedStyle(box).paddingBottom)) box.style.paddingBottom = `${need}px`;
}

function flash(el) {
  if (!el) return;
  el.classList.remove('flash');
  void el.offsetWidth;
  el.classList.add('flash');
}

async function send() {
  let s = cur();
  if (!s || !canSend(s)) return;
  const msg = compose(s);
  const ready = allItems(s).filter(i => isReady(s, i));
  if (LIVE) {
    const decisions = decisionRows(s, ready);
    if (summaryNote(s)) decisions.push({ id: `sum-${lastTurnId(s)}`, action: 'feedback', note: summaryNote(s) });
    ui.sending = s.id;
    renderKeepFocus();
    const res = await api(`/api/tabs/${s.id}/send`, 'POST', { message: msg, decisions });
    ui.sending = null;
    // 기다리는 동안 탭 알림이 세션을 새 객체로 바꿨을 수 있다. 옛 객체를 비우면 화면의 지시 칸이 그대로 남는다
    s = sessions.find(x => x.id === s.id);
    if (!res || !s) { render(); return; }
  }
  ready.forEach(i => { s.sent[i.id] = { ...s.decisions[i.id], action: actOf(s.decisions[i.id]) }; ui.open.delete(i.id); });
  if (summaryNote(s)) { s.summarySent[lastTurnId(s)] = summaryNote(s); s.summary[lastTurnId(s)] = ''; }
  s.log.push(msg);
  s.running = msg;
  s.extra = '';
  s.wrapup = false;
  s.status = 'working';
  ui.extraOpen = false;
  ui.unveil.clear();
  mapClear(s);
  specClear(s);
  saveDraft(s);
  render();
  renderModules();
}

// 결정 저장 후 /clear: 고른 처리는 패널에만 남기고 에이전트에게 보내지 않는다. 곧 지울 맥락이라 보낼 이유가 없다
// 미처리 사안은 보류로 넘긴다. 추가 지시와 모듈 패널에서 한 일은 지우지 않고 남겨 새 세션에 보낼 수 있게 한다
async function clearContext() {
  let s = cur();
  if (!s || !s.alive || s.starting || s.running) return;
  const ready = allItems(s).filter(i => isReady(s, i));
  const todo = roundItems(s).filter(i => !isReady(s, i));
  const keep = todo.filter(i => i.tag).length;
  const msg = ['에이전트 맥락을 지운다(/clear). 처리한 결정은 패널에만 저장하고 에이전트에게 보내지 않는다.'];
  if (todo.length) msg.push(`미처리 ${todo.length}건${keep ? `(보존 사안 ${keep}건)` : ''}은 보류로 넘긴다.`);
  if (!confirm(msg.join('\n'))) return;
  if (LIVE) {
    const decisions = decisionRows(s, ready);
    if (summaryNote(s)) decisions.push({ id: `sum-${lastTurnId(s)}`, action: 'feedback', note: summaryNote(s) });
    const res = await api(`/api/tabs/${s.id}/clear`, 'POST', { decisions });
    s = sessions.find(x => x.id === s.id);
    if (!res || !s) return;
  }
  ready.forEach(i => { s.sent[i.id] = { ...s.decisions[i.id], action: actOf(s.decisions[i.id]) }; ui.open.delete(i.id); });
  todo.forEach(i => { s.sent[i.id] = { action: 'hold', note: '' }; ui.open.delete(i.id); });
  ui.unveil.clear();
  if (summaryNote(s)) { s.summarySent[lastTurnId(s)] = summaryNote(s); s.summary[lastTurnId(s)] = ''; }
  s.wrapup = false;
  saveDraft(s);
  render();
}

// 새로 선택한 카드를 그 기둥 머리의 가로선 바로 아래로 옮긴다. 그 기둥만 스크롤한다
// 끝 쪽 카드라 더 내려갈 데가 없으면 아래 여백을 늘린다. 다른 기둥은 스크롤 이벤트로 따라온다
function raise(id) {
  const card = cardEl(id);
  if (!card) return;
  const box = card.closest('.col-items');
  const over = card.getBoundingClientRect().top - box.getBoundingClientRect().top;
  if (!over) return;
  padFor(box, box.scrollTop + over);
  box.scrollBy({ top: over, behavior: 'smooth' });
}

// 출처 버튼: 화면은 움직이지 않는다. 출처 카드를 펼쳐 깜빡인다. 선택 정렬로 출처가 같은 높이에 온다
function jumpTo(id) {
  reveal(cur(), id);
  ui.open.add(id);
  // 커맨드 패널에 없는 사안이면 지난 턴을 펼친다. 모바일은 지난 턴을 보이지 않는다
  if (!document.getElementById(`c-${id}`) && !MOBILE.matches) ui.past = true;
  render();
  flash(cardEl(id));
}

// 입력 중에는 전체를 다시 그리지 않고 바뀐 부분만 고친다
function refreshLive(s, id) {
  if (id) {
    const item = findItem(s, id);
    document.querySelectorAll(`#main .card[data-id="${CSS.escape(id)}"]`).forEach(el => {
      el.className = el.className.replace(/st-\w+/, `st-${statusOf(s, item)}`);
      const hint = el.querySelector('[data-hint]');
      if (hint) hint.textContent = noteHint(item, s.decisions[id]);
    });
  }
  if ($('#btn-send')) {
    $('#btn-send').disabled = !canSend(s);
    $('#btn-send').innerHTML = sendLabel(s);
  }
  renderTabs();
}

function applyFonts() {
  for (const [k, v] of Object.entries(ui.fs)) document.documentElement.style.setProperty(`--fs-${k}`, `${v}px`);
  fitNotes();
  requestAnimationFrame(() => { showFocus(); mpRepaint(); paintComments(); });
}

// 입력 칸 높이는 CSS field-sizing 이 내용에 맞춘다. 지원하지 않는 브라우저에서만 여기서 잰다
const AUTO_FIELD = CSS.supports('field-sizing', 'content');
function fitNote(el) {
  if (AUTO_FIELD || !el.offsetParent) return;
  el.style.height = 'auto';
  el.style.height = `${el.scrollHeight + el.offsetHeight - el.clientHeight}px`;
}
function fitNotes() {
  if (!AUTO_FIELD) document.querySelectorAll('#main textarea.note').forEach(fitNote);
}

document.addEventListener('click', e => {
  if (ui.drawer && !e.target.closest('#drawer, [data-drawer]')) { ui.drawer = null; renderDrawer(); }
  if (ui.modelMenu && !e.target.closest('.model-wrap')) closeModelMenu();
  if (e.target.closest('[data-unpick]')) { unpick(); return; }
  // 본문 링크는 새 창으로 열기만 한다. 카드를 고르면 맨 위로 올라가 누른 자리가 달아난다
  if (e.target.closest('.md a.link')) return;
  // 카드를 누르면 선택, 흐름의 빈 곳을 누르면 해제
  // 보류 막 위의 꺼내기·닫기는 카드를 고르지 않는다. 고르면 그 카드를 맨 위로 올리느라 남은 보류 카드가 밀려난다
  const picked = !e.target.closest('.veil') && e.target.closest('.card[data-id]');
  // 이미 선택된 카드 안을 누를 때는 옮기지 않는다. 누른 자리가 손 밑에서 달아나지 않게
  const fresh = picked && picked.dataset.id !== ui.active;
  let focus = false;
  if (picked) { ui.active = picked.dataset.id; focus = true; }
  else if (e.target.closest('#flow, .cmd-pane .col-items') && !e.target.closest('.card')) { ui.active = null; focus = true; }
  // 버튼 처리가 다시 그렸으면 그 안에서 선택 표시도 했다. 두 번 하지 않는다
  const before = renders;
  act(e);
  if (focus && renders === before) showFocus();
  // 버튼 처리로 다시 그려진 뒤에 옮긴다. 먼저 하면 다시 그리면서 스크롤이 끊긴다
  // 모바일은 높이를 맞출 지난 턴 기둥이 없다. 옮기면 누른 카드가 손 밑에서 달아나기만 한다
  if (fresh && !MOBILE.matches) raise(ui.active);
});

function unpick() {
  ui.active = null;
  showFocus();
}

// 키보드
// Tab / Shift+Tab: 세션 탭 이동, Ctrl+Shift+Enter: 승인 및 작업 (입력 중에도 동작)
// 위아래 방향키: 같은 기둥 안 카드 이동, Home: 현재 턴 종합 의견, 숫자키: 선택한 카드의 처리 버튼
// 그 밖의 글자 키: 선택한 카드의 입력창에 바로 입력 시작
// Enter: 선택한 카드의 첫 번째 처리를 고르고 다음 카드로 (의견이 필요한 처리면 입력칸으로)
// Ctrl+Enter: 카드 입력칸에서 입력을 마치고 다음 카드로
// Esc: 입력창에서 벗어나기, 그다음 선택 해제 (스펙 패널의 개체 선택 포함)
// Ctrl+Z, Ctrl+Shift+Z: 스펙 패널에서 한 고치기, 더하기, 삭제를 되돌리고 다시 하기 (spec-panel.js 가 듣는다)
// 스펙 패널에 고른 개체가 있으면 방향키와 Enter 는 spec-panel.js 가 먼저 받아 여기까지 오지 않는다
document.addEventListener('keydown', e => {
  // 터미널 창 안의 키는 전부 claude 로 간다. Tab, Esc 도 거기서 쓰인다
  if (e.target.closest?.('#term, dialog')) return;
  // 오버시어 페이지에서는 디렉터 세션의 카드가 단축키를 받는다. 디렉터 세션이 없으면 Esc(설정창 닫기)만 쓴다
  if (ui.page && !cur() && e.key !== 'Escape') return;
  // 코멘트 입력칸: Ctrl+Enter 로 마치고 Esc 로 그만둔다. Enter 는 줄바꿈이고, 그 밖의 키는 입력칸이 그대로 받는다
  if (e.target === cmtInput) {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !e.shiftKey) { e.preventDefault(); cmtCommit(); }
    else if (e.key === 'Escape') { e.preventDefault(); cmtClose(); }
    return;
  }
  const typing = e.target.closest?.('textarea, input, select');
  // 코멘트 입력칸이 떠 있으면 글자 키는 그 칸으로 간다. 누른 글자는 그대로 들어간다
  // 뜨자마자 초점을 옮기지 않는 것은 고른 글을 그대로 복사(Ctrl+C)할 수 있게 하려는 것이다
  if (ui.cmt && !typing && !e.ctrlKey && !e.altKey && !e.metaKey) {
    if (e.key === 'Escape') { e.preventDefault(); cmtClose(); return; }
    if (e.key.length === 1 || e.key === 'Process' || e.key === 'Enter') {
      if (e.key === 'Enter') e.preventDefault();
      cmtInput.focus({ preventScroll: true });
      return;
    }
  }
  // 오버시어 페이지에는 넘길 탭이 없다
  if (e.key === 'Tab' && !e.ctrlKey && !e.altKey && !ui.page) {
    e.preventDefault();
    switchTab(e.shiftKey ? -1 : 1);
    return;
  }
  if (e.key === 'Enter' && e.ctrlKey && e.shiftKey) {
    e.preventDefault();
    send();
    return;
  }
  // 카드 입력칸에서 Ctrl+Enter: 입력을 마치고 같은 기둥의 다음 카드로
  if (e.key === 'Enter' && e.ctrlKey && !e.shiftKey && !e.altKey && typing?.closest('.card')) {
    e.preventDefault();
    typing.blur();
    step(1);
    return;
  }
  if (e.key === 'Escape') {
    if (typing) { e.target.blur(); return; }
    if (ui.drawer) { ui.drawer = null; renderDrawer(); return; }
    if (ui.modelMenu) { closeModelMenu(); return; }
    if (mpEsc()) return;
    if (spEsc()) return;
    if (ui.past) { ui.past = false; render(); return; }
    if (ui.active) unpick();
    return;
  }
  if (typing || e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
    e.preventDefault();
    step(e.key === 'ArrowDown' ? 1 : -1);
  } else if (e.key === 'Home') {
    e.preventDefault();
    // 현재 턴의 맨 앞 카드로. 종합 의견이 있으면 그것, 없으면 첫 사안
    ui.active = null;
    step(1);
  } else if (e.key === 'Enter' && ui.active) {
    // 첫 번째 처리(보고 확인, 제안 승인)를 고르고 다음 카드로. 의견이 필요한 처리(질문 답변)면 입력칸으로
    // 선택지 행이 있는 카드는 어느 행을 고를지 정할 수 없으니 고르지 않고 넘어간다
    e.preventDefault();
    const s = cur();
    const item = findItem(s, ui.active);
    if (item && editable(s, item.id) && !choicesOf(item).length) {
      const [action, needNote] = actionsFor(item)[0];
      const d = s.decisions[item.id] ||= { action: '', note: '' };
      d.action = action;
      saveDraft(s);
      render();
      if (needNote && !d.note.trim()) {
        document.querySelector(`[data-note="${item.id}"]`)?.focus();
        return;
      }
    }
    step(1);
  } else if (/^[1-9]$/.test(e.key) && ui.active) {
    // 기본 동작을 막지 않으면 새로 열려 포커스를 받은 입력창에 숫자가 찍힌다
    e.preventDefault();
    // 선택지 행이 있으면 행이 먼저 번호를 받고, 처리 단추가 그 뒤를 잇는다
    cardEl(ui.active)?.querySelectorAll('.choices button, .seg button')[Number(e.key) - 1]?.click();
    // 입력창에 붙잡지 않는다. 방향키로 바로 다음 카드로 갈 수 있고, 글자를 치면 그때 입력이 시작된다
    if (document.activeElement?.dataset?.note) document.activeElement.blur();
  } else if ((e.key.length === 1 || e.key === 'Process') && ui.active) {
    // 그 밖의 글자 키는 선택한 카드의 입력창으로 보낸다. 기본 동작을 막지 않아 누른 글자가 그대로 들어간다
    const note = cardEl(ui.active)?.querySelector('textarea');
    if (!note) return;
    note.focus();
    note.setSelectionRange(note.value.length, note.value.length);
  }
});

function switchTab(dir) {
  const list = tabSessions();
  if (!list.length) return;
  const i = list.findIndex(s => s.id === ui.cur);
  ui.cur = list[(i + dir + list.length) % list.length].id;
  ui.active = null;
  render({ keepScroll: false });
}

// 선택한 카드에서 위아래로 한 칸. 선택이 없으면 현재 턴의 첫 카드부터
function step(dir) {
  const active = cardEl(ui.active);
  const box = active ? active.closest('.col-items') : document.querySelector('.col-cur .col-items');
  if (!box) return;
  // 보류 막이 씌워진 카드는 건너뛴다
  const cards = [...box.querySelectorAll(':scope > .card[data-id]:not(.held-card)')];
  const next = active ? cards[cards.indexOf(active) + dir] : cards[0];
  if (!next) return;
  ui.active = next.dataset.id;
  showFocus();
  raise(ui.active);
}

function act(e) {
  const t = e.target.closest('[data-unhold],[data-closeheld],[data-retire],[data-open-term],[data-close],[data-newtab],[data-resume],[data-tab],[data-jump],[data-act],[data-choice],[data-chip],[data-toggle],[data-prompt],[data-drawer],[data-fs],[data-peek],[data-oldturns],[data-past],[data-extra-toggle],[data-model-menu],[data-model-pick],#brand,#toggle-term,#btn-send,#btn-wrapup,#btn-clear');
  if (!t) return;
  const s = cur();
  if (t.dataset.unhold) { unhold(t.dataset.unhold); }
  else if (t.dataset.closeheld) { closeHeld(t.dataset.closeheld); }
  else if (t.dataset.retire) { retireRecord(t.dataset.retire); }
  else if ('openTerm' in t.dataset) { ui.term = true; ui.autoTerm = null; render(); }
  else if (t.dataset.close) { closeTab(t.dataset.close); }
  else if ('newtab' in t.dataset) { if (LIVE) openTab(); }
  else if (t.dataset.resume) { resumeTab(t.dataset.resume); }
  else if (t.dataset.drawer) {
    ui.drawer = ui.drawer === t.dataset.drawer ? null : t.dataset.drawer;
    renderDrawer();
  }
  else if (t.dataset.fs) {
    const k = t.dataset.fs;
    ui.fs[k] = Math.min(22, Math.max(10, ui.fs[k] + Number(t.dataset.delta)));
    savePref(`overseer.fs.${k}`, String(ui.fs[k]));
    applyFonts();
    t.parentElement.querySelector('b').textContent = ui.fs[k];
  }
  else if (t.dataset.peek) {
    ui.peekDelay = Math.round(Math.min(2, Math.max(0.1, ui.peekDelay + Number(t.dataset.peek))) * 10) / 10;
    savePref('overseer.peek', String(ui.peekDelay));
    t.parentElement.querySelector('b').textContent = `${ui.peekDelay.toFixed(1)}초`;
  }
  else if ('past' in t.dataset) { ui.past = !ui.past; render(); }
  else if ('extraToggle' in t.dataset) {
    ui.extraOpen = !ui.extraOpen;
    render();
    if (ui.extraOpen) document.querySelector('[data-extra]')?.focus();
  }
  else if ('modelMenu' in t.dataset) { ui.modelMenu = ui.modelMenu === s.id ? null : s.id; if (ui.modelMenu) refreshModels(); render(); }
  else if (t.dataset.modelPick) { pickModel(s, t.dataset.modelPick, t.dataset.modelAgent); }
  else if (t.id === 'brand') { ui.page = 'overseer'; ui.active = null; render({ keepScroll: false }); ovLoad(); }
  else if (t.dataset.tab) { ui.page = null; ui.cur = t.dataset.tab; ui.active = null; ui.mpPin = null; ui.past = false; ui.unveil.clear(); render({ keepScroll: false }); }
  else if (t.dataset.jump) { e.stopPropagation(); jumpTo(t.dataset.jump); }
  else if ('oldturns' in t.dataset) { ui.showOld.has(s.id) ? ui.showOld.delete(s.id) : ui.showOld.add(s.id); render(); }
  else if (t.dataset.prompt) {
    const n = t.dataset.prompt;
    ui.promptOpen.has(n) ? ui.promptOpen.delete(n) : ui.promptOpen.add(n);
    render();
  }
  else if (t.dataset.act) {
    const item = findItem(s, t.dataset.id);
    const d = s.decisions[t.dataset.id] ||= { action: '', note: '' };
    // 켜진 단추(보류 칩을 고른 동안의 수정 포함)를 다시 누르면 끈다. 처리를 바꾸면 칩과 고른 행은 비운다
    const was = !d.choice && chipGroup(item, d) === t.dataset.act;
    Object.assign(d, { action: was ? '' : t.dataset.act, chip: '', choice: 0 });
    saveDraft(s);
    render();
    // 모바일은 입력칸에 초점이 가면 화면 키보드가 올라온다. 내용이 꼭 필요한 처리일 때만 옮긴다
    if (!MOBILE.matches || (d.action && needsNote(findItem(s, t.dataset.id), d.action))) {
      document.querySelector(`[data-note="${t.dataset.id}"]`)?.focus();
    }
  }
  else if (t.dataset.choice) {
    // 선택지 행: 제안은 승인, 질문은 답변으로 고른다. 같은 행을 다시 누르면 푼다
    const item = findItem(s, t.dataset.id);
    const d = s.decisions[t.dataset.id] ||= { action: '', note: '' };
    const n = Number(t.dataset.choice);
    if (d.choice === n) Object.assign(d, { action: '', choice: 0 });
    else Object.assign(d, { action: item.kind === '질문' ? 'answer' : 'approve', choice: n, chip: '' });
    saveDraft(s);
    render();
  }
  else if (t.dataset.chip) {
    // 칩: 같은 칩을 다시 누르면 푼다. 보류 칩은 처리를 보류로 바꾸고, 다시 누르면 그 칩이 있던 처리로 돌아간다
    const item = findItem(s, t.dataset.id);
    const d = s.decisions[t.dataset.id];
    const c = t.dataset.chip;
    const group = chipGroup(item, d);
    if (c === HOLD_CHIP) Object.assign(d, { action: d.action === 'hold' ? group : 'hold', chip: '' });
    else Object.assign(d, { action: group, chip: d.chip === c ? '' : c });
    saveDraft(s);
    render();
  }
  else if (t.dataset.toggle) {
    const id = t.dataset.toggle;
    ui.open.has(id) ? ui.open.delete(id) : ui.open.add(id);
    // 접힌 카드는 본문이 없어 다시 그린다. 바뀐 기둥 하나만 바뀐다
    render();
  }
  else if (t.id === 'toggle-term') { ui.term = !ui.term; ui.autoTerm = null; render(); }
  else if (t.id === 'btn-send') { send(); }
  else if (t.id === 'btn-wrapup') { s.wrapup = !s.wrapup; saveDraft(s); render(); }
  else if (t.id === 'btn-clear') { clearContext(); }
}

document.addEventListener('input', e => {
  const s = cur();
  if (e.target.matches('textarea.note')) fitNote(e.target);
  if (e.target.dataset.note) {
    s.decisions[e.target.dataset.note].note = e.target.value;
    refreshLive(s, e.target.dataset.note);
  } else if (e.target.dataset.summary) {
    s.summary[e.target.dataset.summary] = e.target.value;
    refreshLive(s, null);
  } else if ('extra' in e.target.dataset) {
    s.extra = e.target.value;
    refreshLive(s, null);
  } else {
    return;
  }
  saveDraft(s);
});

// 카드 글 코멘트 ------------------------------------------------------------
// 카드 글을 끌어서 고르면 그 위에 말풍선 입력칸이 뜬다. Ctrl+Enter 로 마치면 고른 글을 칠하고 그 위에 노란 메모지를 붙인다
// 커맨드 패널의 아직 보내지 않은 사안 카드에서만 단다. 보낸 카드의 메모지는 보기만 한다
// 입력칸은 다시 그려도 쓰던 글과 커서가 남게 문서 바로 아래에 하나만 두고 고른 글을 따라다닌다. 메모지는 카드 안에 둔다

// 고른 글이 든 문단이나 항목. 답변 카드가 이 단위로 글을 다시 보여 준다
const CMT_BLOCK = 'p, li, td, th, pre';
// 문단이 길면 고른 말 앞뒤로 이만큼만 남긴다
const CMT_CTX = 400;
// 터치 화면: 고른 글 위에는 브라우저의 복사 메뉴가 뜨니 입력칸을 아래에 둔다
const COARSE = matchMedia('(pointer: coarse)');
const cmtForm = document.createElement('div');
cmtForm.className = 'cmt-form';
cmtForm.hidden = true;
cmtForm.innerHTML = `<div class="cmt-quote"></div>
  <textarea data-cmt-input rows="3" placeholder="이 부분에 대한 코멘트" aria-label="고른 글에 대한 코멘트"></textarea>
  <div class="cmt-foot"><span>Ctrl+Enter 완료 · Esc 취소</span><button type="button" data-cmt-done>완료</button></div>`;
document.body.appendChild(cmtForm);
const cmtInput = cmtForm.querySelector('textarea');
const cmtTyped = () => !!(ui.cmt && cmtInput.value.trim());
// 띄어쓰기와 줄바꿈을 빼고 견준다. 문단 사이 줄바꿈은 카드 글에는 없고 고른 말에만 있다
const cmtBare = t => t.replace(/\s+/g, '');

// 카드 글(.md)의 글자 자리 start~end 를 Range 로. 글이 달라져 자리가 없으면 null
function cmtRange(mdEl, start, end) {
  const walker = document.createTreeWalker(mdEl, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  let pos = 0;
  let began = false;
  let node;
  while ((node = walker.nextNode())) {
    const len = node.data.length;
    if (!began && start < pos + len) { range.setStart(node, start - pos); began = true; }
    if (began && end <= pos + len) { range.setEnd(node, end - pos); return range; }
    pos += len;
  }
  return null;
}

// 고른 자리가 걸친 문단(항목)의 글을 고른 말과 그 앞뒤로 나눈다. 문단을 여럿 걸치면 문단 사이에 줄을 바꾼다
// 하위 항목이 있는 항목은 그 항목의 글만 본다. 하위 항목까지 고르면 거기까지 넣는다
function cmtContext(mdEl, start, end) {
  const walker = document.createTreeWalker(mdEl, NodeFilter.SHOW_TEXT);
  const parts = [];
  let pos = 0;
  let node;
  while ((node = walker.nextNode())) {
    parts.push({ block: node.parentElement.closest(CMT_BLOCK) || mdEl, text: node.data, from: pos });
    pos += node.data.length;
  }
  const hit = parts.filter(p => p.from < end && p.from + p.text.length > start);
  if (!hit.length) return null;
  const first = parts.findIndex(p => p.block === hit[0].block);
  const last = parts.findLastIndex(p => p.block === hit[hit.length - 1].block);
  let before = '';
  let quote = '';
  let after = '';
  let prev = null;
  for (const p of parts.slice(first, last + 1)) {
    const br = prev && p.block !== prev ? '\n' : '';
    prev = p.block;
    const a = Math.max(0, Math.min(p.text.length, start - p.from));
    const b = Math.max(0, Math.min(p.text.length, end - p.from));
    if (p.from >= end) after += br;
    else if (p.from > start) quote += br;
    else before += br;
    before += p.text.slice(0, a);
    quote += p.text.slice(a, b);
    after += p.text.slice(b);
  }
  if (before.length > CMT_CTX) before = `…${before.slice(-CMT_CTX)}`;
  if (after.length > CMT_CTX) after = `${after.slice(0, CMT_CTX)}…`;
  return { quote, before, after };
}

// 지금 고른 글로 새 코멘트를 시작한다. 코멘트를 달 수 없는 곳이면 아무 일도 하지 않는다
// 입력칸만 띄우고 초점은 옮기지 않는다. 초점을 옮기면 고른 글이 풀려 복사하거나 범위를 다듬을 수 없다. 글자를 치거나 칸을 누르면 옮겨 간다
function cmtPick() {
  const s = cur();
  const sel = getSelection();
  if (!s || !sel || sel.isCollapsed || !sel.rangeCount) return;
  const r = sel.getRangeAt(0);
  const el = r.startContainer.nodeType === 1 ? r.startContainer : r.startContainer.parentElement;
  const mdEl = el?.closest('.col-cur .card[data-id]:not(.held-card) .card-body > .md');
  if (!mdEl || !mdEl.contains(r.endContainer)) return;
  const id = mdEl.closest('.card').dataset.id;
  if (!findItem(s, id) || !editable(s, id)) return;
  const raw = r.toString();
  if (!raw.trim()) return;
  const lead = document.createRange();
  lead.selectNodeContents(mdEl);
  lead.setEnd(r.startContainer, r.startOffset);
  const start = lead.toString().length + raw.length - raw.trimStart().length;
  const end = start + raw.trim().length;
  const now = ui.cmt;
  if (now && now.id === id && now.start === start && now.end === end) return;
  const ctx = cmtContext(mdEl, start, end);
  if (!ctx) return;
  ui.cmt = { tab: s.id, id, n: 0, start, end, ...ctx, text: '' };
  cmtOpen(false);
}

function cmtOpen(focus) {
  const c = ui.cmt;
  cmtForm.querySelector('.cmt-quote').textContent = `"${clip(oneLine(c.quote), 60)}"`;
  cmtInput.value = c.text;
  cmtForm.hidden = false;
  paintComments();
  if (focus && ui.cmt) {
    cmtInput.focus({ preventScroll: true });
    cmtInput.setSelectionRange(cmtInput.value.length, cmtInput.value.length);
  }
}

function cmtClose(repaint = true) {
  ui.cmt = null;
  cmtForm.hidden = true;
  cmtInput.value = '';
  if (document.activeElement === cmtInput) cmtInput.blur();
  if (repaint) paintComments();
}

// 입력을 마친다. 글이 비었으면 새 코멘트는 그만두고, 고치던 코멘트는 지운다
function cmtCommit() {
  const s = cur();
  const c = ui.cmt;
  if (!s || !c) return;
  const text = cmtInput.value.trim();
  const d = s.decisions[c.id] ||= { action: '', note: '' };
  const rest = commentsOf(d).filter(x => x.n !== c.n);
  if (text) {
    const n = c.n || Math.max(0, ...commentsOf(d).map(x => x.n)) + 1;
    rest.push({ n, start: c.start, end: c.end, quote: c.quote, before: c.before, after: c.after, text });
  }
  d.comments = rest.sort((a, b) => a.n - b.n);
  cmtClose(false);
  saveDraft(s);
  render();
}

// 메모지를 눌러 다시 고친다. 쓰던 코멘트가 있으면 먼저 마친다
function cmtEdit(id, n) {
  if (cmtTyped()) cmtCommit();
  const s = cur();
  const c = commentsOf(s?.decisions[id]).find(x => x.n === n);
  if (!c || !editable(s, id)) return;
  ui.cmt = { tab: s.id, id, ...c };
  cmtOpen(true);
}

function cmtRemove(id, n) {
  const s = cur();
  const d = s?.decisions[id];
  if (!d) return;
  if (ui.cmt && ui.cmt.id === id && ui.cmt.n === n) cmtClose(false);
  d.comments = commentsOf(d).filter(x => x.n !== n);
  saveDraft(s);
  render();
}

// 입력칸을 고른 글 위에 둔다. 위에 자리가 없거나 터치 화면이면 아래에 둔다. 꼬리는 고른 글의 첫머리를 가리킨다
function cmtPlace() {
  const c = ui.cmt;
  if (!c) return;
  const mdEl = document.getElementById(`c-${c.id}`)?.querySelector('.card-body > .md');
  const rects = mdEl ? cmtRange(mdEl, c.start, c.end)?.getClientRects() : null;
  if (!rects || !rects.length) { cmtClose(false); return; }
  const first = rects[0];
  const last = rects[rects.length - 1];
  const w = cmtForm.offsetWidth;
  const h = cmtForm.offsetHeight;
  const below = COARSE.matches || first.top - h - 10 < 8;
  const anchor = below ? last.left : first.left;
  const left = Math.max(8, Math.min(anchor, innerWidth - w - 8));
  const top = below ? Math.min(last.bottom + 10, innerHeight - h - 8) : first.top - h - 10;
  cmtForm.classList.toggle('below', below);
  cmtForm.style.left = `${left}px`;
  cmtForm.style.top = `${Math.max(8, top)}px`;
  cmtForm.style.setProperty('--tail', `${Math.max(10, Math.min(anchor - left + 10, w - 22))}px`);
}

// 코멘트를 단 글을 칠하고 그 위에 메모지를 붙인다. 카드를 다시 그릴 때마다, 글 배치가 바뀔 때마다 부른다
// 칠은 카드 글을 고치지 않는 CSS 강조(::highlight)로 한다. 지원하지 않는 브라우저에서는 메모지만 보인다
function paintComments() {
  const s = cur();
  const main = $('#main');
  main.querySelectorAll('.cmt-note.over').forEach(el => el.remove());
  const c = ui.cmt;
  // 탭을 옮겼거나 그 사안을 보냈으면 쓰던 코멘트를 닫는다
  if (c && (!s || s.id !== c.tab || !findItem(s, c.id) || !editable(s, c.id))) cmtClose(false);
  const marks = [];
  const drafts = [];
  if (s) main.querySelectorAll('.card[data-id]:not(.held-card):not(.summary)').forEach(card => {
    const id = card.dataset.id;
    const live = editable(s, id);
    const list = commentsOf(live ? s.decisions[id] : s.sent[id]);
    const drafting = ui.cmt && ui.cmt.id === id && card.id === `c-${id}`;
    if (!list.length && !drafting) return;
    const mdEl = card.querySelector('.card-body > .md');
    if (!mdEl) return;
    const body = mdEl.parentElement;
    if (drafting) {
      const r = cmtRange(mdEl, ui.cmt.start, ui.cmt.end);
      if (r) drafts.push(r);
    }
    for (const x of list) {
      // 입력칸에서 고치고 있는 코멘트는 메모지를 잠깐 뗀다
      if (drafting && ui.cmt.n === x.n) continue;
      const r = cmtRange(mdEl, x.start, x.end);
      // 카드 글 그리는 법이 바뀌어 자리가 어긋났으면 엉뚱한 글을 칠하지 않는다
      if (!r || cmtBare(r.toString()) !== cmtBare(x.quote)) continue;
      marks.push(r);
      const rect = r.getClientRects()[0];
      if (!rect) continue;
      const note = document.createElement('div');
      note.className = `cmt-note over ${live ? 'cmt-live' : ''}`;
      note.dataset.cmt = `${id}:${x.n}`;
      note.innerHTML = live
        ? `<button type="button" class="cmt-text" title="눌러서 고친다">${esc(x.text)}</button><button type="button" class="cmt-x" data-cmt-del title="코멘트 지우기" aria-label="코멘트 지우기">×</button>`
        : `<span class="cmt-text">${esc(x.text)}</span>`;
      body.appendChild(note);
      const box = body.getBoundingClientRect();
      const left = Math.max(0, Math.min(rect.left - box.left, body.clientWidth - note.offsetWidth));
      note.style.left = `${left}px`;
      note.style.top = `${rect.top - box.top - 7}px`;
      note.style.setProperty('--tail', `${Math.max(8, Math.min(rect.left - box.left - left + 8, note.offsetWidth - 18))}px`);
    }
  });
  if (window.Highlight && CSS.highlights) {
    CSS.highlights.set('cmt', new Highlight(...marks));
    CSS.highlights.set('cmt-draft', new Highlight(...drafts));
  }
  cmtPlace();
}

// 글 고르기가 끝난 때를 잡는다. 마우스는 단추를 뗄 때, 키보드와 터치는 고른 범위가 잠시 멈췄을 때
// 쓰던 코멘트가 있으면 새로 고른 글로 바꾸지 않는다. 비어 있으면 새로 고른 글로 옮겨 간다
let cmtDown = false;
let cmtTimer = 0;
function cmtQueue(ms) {
  clearTimeout(cmtTimer);
  cmtTimer = setTimeout(() => { if (!cmtDown && !cmtTyped()) cmtPick(); }, ms);
}
document.addEventListener('pointerdown', e => {
  if (e.target.closest?.('.cmt-form')) return;
  cmtDown = true;
  // 빈 입력칸은 다른 곳을 누르면 닫는다
  if (ui.cmt && !cmtTyped()) cmtClose();
}, true);
document.addEventListener('pointerup', e => {
  cmtDown = false;
  if (!e.target.closest?.('.cmt-form')) cmtQueue(0);
}, true);
document.addEventListener('pointercancel', () => { cmtDown = false; }, true);
document.addEventListener('selectionchange', () => { if (!cmtDown && document.activeElement !== cmtInput) cmtQueue(400); });
cmtInput.addEventListener('input', () => { if (ui.cmt) ui.cmt.text = cmtInput.value; cmtPlace(); });
// 기둥을 스크롤하면 입력칸이 고른 글을 따라간다. scroll 은 버블링이 없어 캡처로 받는다
let cmtFrame = 0;
document.addEventListener('scroll', () => {
  if (!ui.cmt || cmtFrame) return;
  cmtFrame = requestAnimationFrame(() => { cmtFrame = 0; cmtPlace(); });
}, true);
document.addEventListener('click', e => {
  if (e.target.closest('[data-cmt-done]')) { cmtCommit(); return; }
  const note = e.target.closest('.cmt-note.cmt-live');
  if (!note) return;
  const at = note.dataset.cmt.lastIndexOf(':');
  const id = note.dataset.cmt.slice(0, at);
  const n = Number(note.dataset.cmt.slice(at + 1));
  if (e.target.closest('[data-cmt-del]')) cmtRemove(id, n); else cmtEdit(id, n);
});

document.addEventListener('change', e => {
  const map = { vocab: ['vocabFaint', 'overseer.vocab'], blast: ['showBlast', 'overseer.blast'], remember: ['rememberOpen', 'overseer.mpremember'] }[e.target.dataset.pref];
  if (map) {
    ui[map[0]] = e.target.checked;
    savePref(map[1], e.target.checked ? '1' : '0');
    mpRepaint();
  } else if (e.target.dataset.pref === 'refs') {
    ui.refs = e.target.checked;
    savePref('overseer.refs', ui.refs ? '1' : '0');
    showFocus();
  } else if (e.target.id === 'theme-select') {
    ui.theme = e.target.value;
    savePref('overseer.theme', ui.theme);
    document.documentElement.dataset.theme = ui.theme;
    requestAnimationFrame(showFocus);
  }
});

// 선택한 카드의 기둥을 스크롤하면 다른 기둥의 관련 카드도 높이를 따라온다. 커맨드 패널 카드와 지난 턴 카드 모두
// scroll 은 버블링이 없어 캡처로 받는다
let alignFrame = 0;
document.addEventListener('scroll', e => {
  const active = cardEl(ui.active);
  if (!active || e.target !== active.closest('.col-items') || alignFrame) return;
  alignFrame = requestAnimationFrame(() => { alignFrame = 0; align(ui.active); });
}, true);

// URL 해시로 초기 화면 지정: #term, #drawer
if (location.hash.includes('term')) ui.term = true;
if (location.hash.includes('drawer')) ui.drawer = 'flow';

// 실제 모드 ---------------------------------------------------------------

// https 로 열면(원격 접속) WebSocket 도 암호화한다
const WS = location.protocol === 'https:' ? 'wss:' : 'ws:';

async function api(path, method = 'GET', body) {
  try {
    const res = await fetch(path, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
    // 서버가 모르는 경로면 aiohttp 가 `405: Method Not Allowed` 같은 글로 답한다. 서버를 다시 띄우지 않았을 때 생긴다
    const text = await res.text();
    let data = null;
    try { data = JSON.parse(text); } catch { /* 아래에서 글 그대로 알린다 */ }
    if (!res.ok || !data) {
      alert(data?.error || `요청 실패: ${text.trim() || res.status}${res.status === 404 || res.status === 405 ? '\n서버가 이 기능을 모른다. 서버를 다시 띄웠는지 확인' : ''}`);
      return null;
    }
    return data;
  } catch (err) {
    alert(`서버에 닿지 않는다: ${err.message}`);
    return null;
  }
}

// 작성 중인 처리는 잠시 모았다가 서버에 남긴다. 패널을 다시 켜도 이어서 쓴다
const draftTimers = {};
function saveDraft(s) {
  if (!LIVE || !s) return;
  clearTimeout(draftTimers[s.id]);
  draftTimers[s.id] = setTimeout(() => {
    fetch(`/api/tabs/${s.id}/draft`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decisions: s.decisions, summary: s.summary, extra: s.extra, wrapup: s.wrapup, map: s.map, specq: s.specq }),
    }).catch(() => {});
  }, 400);
}

// 처음 보는 사안 중 미처리인 것만 펼친다. 사용자가 접은 카드는 다시 펴지 않는다
const seen = new Set();
function openNew(s) {
  allItems(s).forEach(i => {
    const key = `${s.id}/${i.id}`;
    if (seen.has(key)) return;
    seen.add(key);
    if (statusOf(s, i) === 'todo') ui.open.add(i.id);
  });
}

function termSize() {
  const s = cur();
  const t = s && terms[s.id];
  return t ? { rows: t.term.rows, cols: t.term.cols } : { rows: 40, cols: 120 };
}

// 새 탭 설정 창. 드라이브마다 루트 Projects 폴더 안의 프로젝트를 보여 준다
// 입력은 검색어. 목록에 없는 이름이면 새 폴더 만들기, 드라이브 문자로 시작하면 그 경로를 바로 연다
// 권한 확인 생략은 열 때마다 켠 상태로 시작한다
const picker = { roots: [], defaultRoot: '', options: [], sel: 0, createRoot: '' };
const isPath = q => /^[a-zA-Z]:[\\/]/.test(q) || q.startsWith('\\\\');

function pickerOptions(q) {
  const key = q.trim().toLowerCase();
  if (isPath(q.trim())) return [{ type: 'path', cwd: q.trim() }];
  const opened = new Set(sessions.map(s => (s.cwd || '').toLowerCase()));
  const dirs = picker.roots.flatMap(r => r.dirs.map(d => ({ type: 'dir', cwd: d.path, name: d.name, group: d.group, root: r.root, opened: opened.has(d.path.toLowerCase()) })));
  // 묶음 폴더 안의 프로젝트는 묶음 이름으로도 찾는다
  const hits = key ? dirs.filter(d => `${d.group || ''}/${d.name}`.toLowerCase().includes(key)) : dirs;
  // 정확히 같은 이름이 만들 위치에 이미 있으면 새로 만들기는 보이지 않는다
  const exists = dirs.some(d => !d.group && d.root === picker.createRoot && d.name.toLowerCase() === key);
  return key && !exists ? [...hits, { type: 'create', name: q.trim() }] : hits;
}

function renderPicker() {
  const q = $('#newtab [name=q]').value;
  picker.options = pickerOptions(q);
  picker.sel = Math.min(picker.sel, Math.max(0, picker.options.length - 1));
  let lastRoot = null;
  const rows = picker.options.map((o, i) => {
    const on = i === picker.sel ? 'on' : '';
    if (o.type === 'path') return `<div class="nt-opt ${on}" data-opt="${i}">경로로 열기 <code>${esc(o.cwd)}</code></div>`;
    if (o.type === 'create') {
      const roots = picker.roots.length ? picker.roots.map(r => r.root) : [picker.defaultRoot];
      const select = roots.length > 1
        ? `<select data-create-root>${roots.map(r => `<option ${r === picker.createRoot ? 'selected' : ''}>${esc(r)}</option>`).join('')}</select>`
        : `<code>${esc(roots[0])}</code>`;
      return `<div class="nt-opt create ${on}" data-opt="${i}">+ 새 폴더 만들기 ${select}<code>\\${esc(o.name)}</code></div>`;
    }
    const head = o.root !== lastRoot ? `<div class="nt-root">${esc(o.root)}</div>` : '';
    lastRoot = o.root;
    const name = o.group ? `<span class="nt-group">${esc(o.group)} /</span>${esc(o.name)}` : esc(o.name);
    return `${head}<div class="nt-opt ${o.group ? 'nested' : ''} ${on}" data-opt="${i}">${name}${o.opened ? '<small>열려 있음 · 그 탭으로 옮긴다</small>' : ''}</div>`;
  });
  const empty = picker.roots.length ? '맞는 폴더 없음' : `드라이브 루트에 Projects 폴더가 없다. 이름을 입력하면 ${esc(picker.defaultRoot)} 에 만든다`;
  $('#nt-list').innerHTML = rows.join('') || `<div class="nt-empty">${empty}</div>`;
  $('#nt-list .nt-opt.on')?.scrollIntoView({ block: 'nearest' });
  pickerEnv();
}

// 고른 폴더가 바뀌면 그 프로젝트에 저장된 실행 환경을 채운다. 새로 만들 폴더는 빈 칸
async function pickerEnv() {
  const o = picker.options[picker.sel];
  const key = o ? `${o.type}:${o.cwd || o.name}` : '';
  if (key === picker.envFor) return;
  picker.envFor = key;
  $('#nt-env').hidden = !o;
  if (!o) return;
  const name = o.type === 'create' ? o.name : (o.name || o.cwd.split(/[\\/]/).filter(Boolean).pop());
  $('#nt-env-where').textContent = `${name}/.overseer 에 저장`;
  const data = o.type === 'create' ? { command: '' } : await api(`/api/launch?cwd=${encodeURIComponent(o.cwd)}`);
  if (picker.envFor !== key) return;
  $('#newtab [name=launch]').value = data?.command || '';
  envSync($('#nt-env'));
}

async function askNewTab() {
  const data = await api('/api/projects');
  if (!data) return null;
  picker.roots = data.roots;
  picker.defaultRoot = data.default_root;
  picker.createRoot = data.default_root;
  picker.sel = 0;
  picker.envFor = null;
  $('#nt-env-pick').innerHTML = envPickHTML(data.conda || []);
  const dlg = $('#newtab');
  const form = dlg.querySelector('form');
  form.q.value = '';
  form.skip.checked = true;
  renderPicker();
  dlg.showModal();
  form.q.focus();
  return new Promise(resolve => {
    const finish = ok => {
      const o = picker.options[picker.sel];
      dlg.close();
      if (!ok || !o) return resolve(null);
      const base = { skip_permissions: form.skip.checked, launch: form.launch.value };
      resolve(o.type === 'create' ? { ...base, create: { root: picker.createRoot, name: o.name } } : { ...base, cwd: o.cwd });
    };
    form.q.oninput = () => { picker.sel = 0; renderPicker(); };
    form.q.onkeydown = e => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        picker.sel = Math.max(0, Math.min(picker.options.length - 1, picker.sel + (e.key === 'ArrowDown' ? 1 : -1)));
        renderPicker();
      } else if (e.key === 'Enter' && !e.isComposing) {
        e.preventDefault();
        finish(true);
      }
    };
    form.onsubmit = e => e.preventDefault();
    $('#nt-list').onclick = e => {
      const row = e.target.closest('[data-opt]');
      if (!row || e.target.closest('select')) return;
      picker.sel = Number(row.dataset.opt);
      renderPicker();
      form.q.focus();
    };
    $('#nt-list').ondblclick = e => { if (e.target.closest('[data-opt]') && !e.target.closest('select')) finish(true); };
    $('#nt-list').onchange = e => { if (e.target.dataset.createRoot !== undefined) { picker.createRoot = e.target.value; renderPicker(); } };
    dlg.querySelector('[data-nt=open]').onclick = () => finish(true);
    dlg.querySelector('[data-nt=cancel]').onclick = () => finish(false);
    dlg.oncancel = e => { e.preventDefault(); finish(false); };
  });
}

async function openTab() {
  const opts = await askNewTab();
  if (!opts) return;
  // 서버는 새 탭 알림을 응답보다 먼저 보낸다. 응답을 받은 뒤 목록을 보면 새 탭도 이미 있으니 보내기 전에 적어 둔다
  const before = new Set(sessions.map(s => s.id));
  const t = await api('/api/tabs', 'POST', { ...opts, ...termSize() });
  if (!t) return;
  // 한 프로젝트에는 탭 하나. 이미 열린 폴더면 서버가 그 탭을 돌려준다. 그 탭으로 옮기기만 한다
  const existed = before.has(t.id);
  upsert(t);
  // 디렉터 폴더를 골랐으면 디렉터 세션이 돌려온다. 탭 줄에 두지 않으니 오버시어 페이지로 간다
  if (t.director) { ui.page = 'overseer'; ui.active = null; render({ keepScroll: false }); ovLoad(); return; }
  // 오버시어 페이지에서 새 탭을 열었으면 그 탭 화면으로 돌아간다
  ui.page = null;
  ui.cur = t.id;
  ui.active = null;
  if (existed) { render({ keepScroll: false }); return; }
  // 시작 확인 창은 터미널에서 처리한다. 정상으로 시작하면 접는다
  ui.term = true;
  ui.autoTerm = t.id;
  render({ keepScroll: false });
}

// 실행 환경 ----------------------------------------------------------------
// 탭을 열 때 claude 보다 먼저 실행할 한 줄. 새 세션 창과 터미널 머리줄의 바꾸기 창이 같은 단추 줄과 입력칸을 쓴다

// conda 단추 줄. 단추를 누르면 그 환경의 activate 한 줄이 칸에 채워진다. conda 가 없으면 줄을 숨긴다
function envPickHTML(conda) {
  if (!conda.length) return '';
  return `<span class="lbl">conda</span><button type="button" data-env="">없음</button>${conda.map(e =>
    `<button type="button" data-env="${esc(e.activate)}" title="${esc(e.prefix)}">${esc(e.name)}</button>`).join('')}`;
}

// 입력칸의 한 줄과 같은 단추를 켠다
function envSync(box) {
  const line = box.querySelector('.env-cmd').value.trim();
  box.querySelectorAll('[data-env]').forEach(b => b.classList.toggle('on', b.dataset.env === line));
}

// 머리줄에 보일 짧은 이름. conda 면 환경 이름, 아니면 줄 앞부분
function envLabel(line) {
  const m = /^(?:call\s+)?conda\s+activate\s+(.+)$/i.exec(line);
  if (m) return m[1].trim().split(/[\\/]/).filter(Boolean).pop();
  return line.length > 18 ? `${line.slice(0, 17)}…` : line;
}

function envBadge(s) {
  const b = $('#term-env');
  b.hidden = !s || !LIVE;
  if (b.hidden) { $('#env-pop').hidden = true; return; }
  b.textContent = s.launch ? `환경 ${envLabel(s.launch)}` : '환경 기본';
  b.title = s.launch || '서버 환경 그대로 띄운다. 눌러서 정한다';
  b.classList.toggle('dim', !s.launch);
  const pop = $('#env-pop');
  if (!pop.hidden && pop.dataset.tab !== s.id) pop.hidden = true;
}

async function openEnvPop() {
  const s = cur();
  const pop = $('#env-pop');
  if (!s || !pop.hidden) { pop.hidden = true; return; }
  const data = await api('/api/projects');
  if (!data) return;
  const line = s.launch || '';
  pop.dataset.tab = s.id;
  pop.innerHTML = `<div class="ps-title">이 프로젝트의 실행 환경<button class="x" type="button" data-env-close>×</button></div>
    <div class="env-pick">${envPickHTML(data.conda || [])}</div>
    <input class="env-cmd" value="${esc(line)}" placeholder="비우면 서버 환경 그대로" autocomplete="off" spellcheck="false">
    <div class="env-note">${s.alive ? '지금 떠 있는 세션은 그대로다. 바로 적용하려면 저장하고 다시 띄운다(대화는 이어진다).' : '다음 이어서 띄우기부터 적용된다.'}</div>
    <div class="nt-actions"><button type="button" data-env-save>저장</button>
      <button type="button" class="primary" data-env-save="restart">${s.alive ? '저장하고 다시 띄우기' : '저장하고 이어서 띄우기'}</button></div>`;
  envSync(pop);
  pop.hidden = false;
  pop.querySelector('.env-cmd').focus();
}

async function saveEnv(restart) {
  const s = cur();
  const pop = $('#env-pop');
  if (!s || pop.dataset.tab !== s.id) return;
  if (restart && s.alive && !confirm(`${s.project} 세션을 끝내고 바꾼 환경으로 다시 띄운다. 대화는 이어진다`)) return;
  const t = await api(`/api/tabs/${s.id}/launch`, 'PUT', { command: pop.querySelector('.env-cmd').value, restart, ...termSize() });
  if (!t) return;
  pop.hidden = true;
  upsert(t);
  if (restart) { ui.term = true; ui.autoTerm = t.id; }
  render();
}

$('#term-env').addEventListener('click', openEnvPop);
// 단추 줄과 입력칸은 새 세션 창과 바꾸기 창에서 같이 동작한다
document.addEventListener('click', e => {
  const pick = e.target.closest('.env-pick [data-env]');
  if (pick) {
    const box = pick.closest('.nt-env, .env-pop');
    box.querySelector('.env-cmd').value = pick.dataset.env;
    envSync(box);
    return;
  }
  if (e.target.closest('[data-env-close]')) $('#env-pop').hidden = true;
  const save = e.target.closest('[data-env-save]');
  if (save) saveEnv(save.dataset.envSave === 'restart');
});
document.addEventListener('input', e => {
  if (e.target.classList?.contains('env-cmd')) envSync(e.target.closest('.nt-env, .env-pop'));
});

async function resumeTab(id) {
  const t = await api(`/api/tabs/${id}/resume`, 'POST', termSize());
  if (!t) return;
  upsert(t);
  ui.term = true;
  ui.autoTerm = t.id;
  render();
}

async function closeTab(id) {
  const s = sessions.find(x => x.id === id);
  if (s?.alive && !confirm(`${s.project} 세션을 끝내고 탭을 닫는다`)) return;
  if (await api(`/api/tabs/${id}`, 'DELETE')) removeTab(id);
}

// 새 응답이 왔고 이어서 처리할 입력이 없으면 턴이 끝난 것이다. 한 턴에 응답이 이어 붙으면 parts 가 는다
function turnEnded(prev, s) {
  const a = prev.turns.at(-1), b = s.turns.at(-1);
  return !!b && !s.running && (a?.id !== b.id || a.parts !== b.parts);
}

// 턴이 끝나면 내는 '띵' 소리. 브라우저는 사용자가 페이지를 한 번 누르기 전에는 소리를 막는다
const audio = new AudioContext();
['pointerdown', 'pointerup', 'keydown'].forEach(type => window.addEventListener(type, () => {
  if (audio.state !== 'running') audio.resume().catch(() => {});
}, true));
function ding() {
  // 막혀 있을 때 걸어 두면 나중에 페이지를 누르는 순간 뒤늦게 울린다
  if (audio.state !== 'running') return;
  const at = audio.currentTime;
  [[1318.5, 0.2, 1.1], [2637, 0.06, 0.5]].forEach(([freq, volume, length]) => {
    const osc = audio.createOscillator(), gain = audio.createGain();
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0, at);
    gain.gain.linearRampToValueAtTime(volume, at + 0.005);
    gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
    osc.connect(gain).connect(audio.destination);
    osc.start(at);
    osc.stop(at + length);
  });
}

// 이어 붙이지 못한 알림이면 그 탭의 전체 상태를 다시 받아 넣고 null
function upsert(t) {
  const i = sessions.findIndex(s => s.id === t.id);
  const prev = i >= 0 ? sessions[i] : null;
  const turns = mergeTurns(prev, t);
  if (!turns) { refetchTab(t.id); return null; }
  const s = fromServer(t, prev, turns);
  if (i >= 0) sessions[i] = s; else sessions.push(s);
  if (prev && turnEnded(prev, s)) ding();
  openNew(s);
  return s;
}

function removeTab(id) {
  sessions = sessions.filter(s => s.id !== id);
  terms[id]?.dispose();
  delete terms[id];
  if (ui.cur === id) { ui.cur = tabSessions()[0]?.id ?? null; ui.active = null; ui.mpPin = null; }
  render({ keepScroll: false });
}

// 다시 그려도 입력하던 칸과 커서 자리를 되살린다
function renderKeepFocus() {
  const f = document.activeElement;
  const sel = f?.dataset?.note ? `[data-note="${f.dataset.note}"]`
    : f?.dataset?.summary ? `[data-summary="${f.dataset.summary}"]`
    : f && 'extra' in (f.dataset || {}) ? '[data-extra]' : null;
  const range = sel && [f.selectionStart, f.selectionEnd];
  render();
  const el = sel && document.querySelector(sel);
  if (el) { el.focus(); el.setSelectionRange(...range); }
}

// 놓친 알림이 있던 탭은 전체 상태를 다시 받는다. 같은 탭을 겹쳐 받지 않는다
const refetching = new Set();
async function refetchTab(id) {
  if (refetching.has(id)) return;
  refetching.add(id);
  try {
    const res = await fetch('/api/tabs');
    const t = res.ok ? (await res.json()).find(x => x.id === id) : null;
    if (!t || !upsert(t)) return;
    if (!ui.cur && !t.director) ui.cur = id;
    if (id === cur()?.id) renderKeepFocus(); else renderTabs();
  } catch { /* 다음 알림에서 다시 맞춘다 */ } finally {
    refetching.delete(id);
  }
}

// 탭 상태 알림. 끊기면 다시 붙는다
let listened = false;
function listen() {
  const ws = new WebSocket(`${WS}//${location.host}/ws/events`);
  ws.onopen = () => { if (listened) spReset(); listened = true; };
  ws.onmessage = e => {
    const msg = JSON.parse(e.data);
    if (msg.type === 'closed') { if (sessions.some(s => s.id === msg.id)) removeTab(msg.id); return; }
    if (msg.type === 'modules') { onModulesEvent(msg); return; }
    if (msg.type === 'spec') { onSpecEvent(msg); return; }
    if (msg.type === 'nets') { onNetsEvent(msg); return; }
    if (msg.type === 'usage') { usage = msg.usage || {}; renderTabs(); return; }
    if (msg.type === 'models') { models = msg.models || {}; if (cur()) renderKeepFocus(); return; }
    // 디렉터 기록이 바뀌었다(디렉터 세션이 도구로 쓴 것 포함). 오버시어 페이지가 다시 받는다
    if (msg.type === 'director') { ovLoad(); return; }
    if (msg.type === 'work') { if (ui.page === 'overseer') ovWorkLoad(); return; }
    // tab: 전체 상태(예전 서버), tab-delta: 바뀐 턴만 실은 상태
    if (msg.type !== 'tab' && msg.type !== 'tab-delta') return;
    const was = sessions.find(s => s.id === msg.tab.id)?.starting;
    if (!upsert(msg.tab)) return;
    autoFold(msg.tab, was);
    if (!ui.cur && !msg.tab.director) ui.cur = msg.tab.id;
    if (msg.tab.id === cur()?.id) renderKeepFocus(); else renderTabs();
  };
  ws.onclose = () => setTimeout(listen, 1000);
}

// 띄우며 연 터미널 창은 시작 훅이 오면 접는다. 시작이 막혔으면(확인 창, 실패로 꺼짐) 펼친 채로 두어 이유를 보게 한다
function autoFold(t, was) {
  if (ui.autoTerm !== t.id || !was || t.starting) return;
  ui.autoTerm = null;
  if (t.alive && cur()?.id === t.id) ui.term = false;
}

// 터미널 창: 탭마다 xterm 하나. 처음 볼 때 만들고 WebSocket 으로 PTY 에 붙인다
const terms = {};
function makeTerm(s) {
  const host = document.createElement('div');
  host.className = 'xterm-host';
  $('#term-body').appendChild(host);
  const term = new Terminal({
    fontFamily: '"Cascadia Code", Consolas, monospace', fontSize: 13, scrollback: 5000,
    theme: { background: getComputedStyle(document.documentElement).getPropertyValue('--term-bg').trim() || '#05080c' },
  });
  const fit = new FitAddon.FitAddon();
  term.loadAddon(fit);
  term.open(host);
  const t = {
    host, term, fit, ws: null, gone: false,
    dispose() { t.gone = true; if (t.ws) { t.ws.onclose = null; t.ws.close(); } term.dispose(); host.remove(); },
  };
  const sendJSON = obj => { if (t.ws?.readyState === 1) t.ws.send(JSON.stringify(obj)); };
  // 서버를 다시 띄우면 끊긴다. 세션은 보관 프로세스에 남아 있으니 다시 붙고, 서버가 보내는 최근 출력으로 처음부터 다시 그린다
  let opened = false;
  const connect = () => {
    const ws = new WebSocket(`${WS}//${location.host}/ws/term/${s.id}`);
    t.ws = ws;
    ws.onmessage = e => term.write(e.data);
    ws.onopen = () => {
      if (opened) term.reset();
      opened = true;
      sendJSON({ type: 'resize', rows: term.rows, cols: term.cols });
    };
    ws.onclose = () => { if (!t.gone) setTimeout(connect, 1500); };
  };
  connect();
  term.onData(data => sendJSON({ type: 'input', data }));
  term.onResize(({ rows, cols }) => sendJSON({ type: 'resize', rows, cols }));
  return t;
}

function showTerm(s) {
  $('#term-title').textContent = s ? `${s.project} · ${s.agent}` : '';
  $('#term-title').title = s?.cwd || '';
  $('.term-note').textContent = '키 입력은 그대로 claude 로 간다';
  $('#term-body').classList.add('live');
  Object.entries(terms).forEach(([id, t]) => { t.host.hidden = !s || id !== s.id; });
  // 모바일은 터미널을 만들지 않는다. 붙으면 휴대폰 크기로 PTY 를 줄여 PC 의 터미널 화면이 깨진다
  if (!s || !ui.term || MOBILE.matches) { ui.termShown = null; return; }
  const t = terms[s.id] ||= makeTerm(s);
  // 처음 보일 때만 터미널로 입력을 옮긴다. 다시 그릴 때마다 옮기면 카드 입력칸에서 포커스를 빼앗는다
  const fresh = ui.termShown !== s.id;
  ui.termShown = s.id;
  requestAnimationFrame(() => { t.fit.fit(); if (fresh) t.term.focus(); });
}

window.addEventListener('resize', () => {
  fitNotes();
  requestAnimationFrame(paintComments);
  const t = cur() && terms[cur().id];
  if (t && ui.term && !MOBILE.matches) t.fit.fit();
});
// 화면을 돌리거나 창 폭이 바뀌어 모바일 화면을 드나들면 다시 그린다. 지난 턴과 터미널이 따라 바뀐다
MOBILE.addEventListener('change', () => { if (MOBILE.matches) ui.past = false; render(); });

async function boot() {
  try {
    const res = await fetch('/api/tabs');
    if (res.ok) {
      LIVE = true;
      (await res.json()).forEach(upsert);
    }
  } catch { /* 목업 서버. API 가 없다 */ }
  if (!LIVE) {
    sessions = mockSessions();
    usage = mockUsage();
    models = mockModels();
    // 처음엔 미처리 사안만 펼쳐 둔다
    sessions.forEach(s => allItems(s).forEach(i => { if (statusOf(s, i) === 'todo') ui.open.add(i.id); }));
  } else {
    document.querySelector('.mock-tag').hidden = true;
    listen();
    // 서버를 막 띄웠으면 아직 비어 있다. 받는 대로 usage 알림이 온다
    // 알림이 먼저 왔으면 그쪽이 새 값이라 덮지 않는다
    fetch('/api/usage').then(r => r.ok ? r.json() : {}).then(u => {
      if (Object.keys(usage).length) return;
      usage = u;
      renderTabs();
    }).catch(() => {});
    fetch('/api/models').then(r => r.ok ? r.json() : {}).then(m => {
      if (Object.keys(models).length) return;
      models = m;
      if (cur()) renderKeepFocus();
    }).catch(() => {});
  }
  // 새로고침해도 보던 탭으로 돌아온다
  const last = pref('overseer.tab', '');
  ui.cur = tabSessions().some(s => s.id === last) ? last : tabSessions()[0]?.id ?? null;
  applyFonts();
  render({ keepScroll: false });
  document.fonts?.ready.then(() => { showFocus(); paintComments(); });
}
boot();

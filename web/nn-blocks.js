// 신경망 패널의 블록들: 종류마다 색, 아이콘, 크기, 닫힌 모습, 펼친 모습
// 블록 하나는 nnShape 가 정한다. 폭과 높이, 선이 드나드는 자리, 그릴 HTML 을 함께 돌려준다. 놓는 일과 잇는 일은 nn-layout.js 가 한다
// 펼친 블록은 닫힌 블록의 헤더와 파라미터 칸을 그대로 두고 그 아래 왼쪽에 속, 오른쪽에 설명을 편다. 속의 선과 상자는 그 블록 색을 쓴다
// app.js 의 전역(esc)은 함수 안에서만 쓴다
'use strict';

// 색 ------------------------------

const NN_BG = '#070b10', NN_PANEL = '#0a1118', NN_TEXT = '#e6edf3', NN_MUTED = '#8fa1b1', NN_DARK = '#0b0d10';
const NN_KIND = {
  linear: '#6cc4ff', conv: '#ff8fb1', causal: '#f2604f', tconv: '#e66fe0', attn: '#b8e05a', rnn: '#9fb4ff', emb: '#d9b48f',
  norm: '#4fd6a0', act: '#ffb347', drop: '#8fa1b1', mod: '#c29bff', io: '#bfe2f9', cat: '#7fb6da',
};
const NN_KIND_NAME = {
  io: '입력, 출력', linear: 'Linear', conv: 'Conv', causal: 'CausalConv, TCN', tconv: 'ConvTranspose', attn: 'Attention', rnn: 'LSTM, GRU', emb: 'Embedding',
  norm: 'Normalization', act: 'Activation', drop: 'Dropout', mod: '커스텀 모듈', cat: 'Concat',
};
// c 를 p 만큼, 나머지는 base
function nnMix(c, base, p) {
  const ch = (s, i) => parseInt(s.slice(i, i + 2), 16);
  return '#' + [1, 3, 5].map(i => Math.round(ch(c, i) * p + ch(base, i) * (1 - p)).toString(16).padStart(2, '0')).join('');
}
// 선, 연산 상자, 글자의 색. 구조 노드와 커스텀 모듈, 펼친 블록의 속은 그 블록 색으로, 그 밖에는 도면의 기본 색으로
const NN_THEME = {
  base: { wire: '#5b93b8', num: '#9fd0f0', line: '#2d4a61', op: NN_PANEL, ring: '#6a8aa3', bold: '#c5d3df', mut: NN_MUTED, off: '#1d2d3a', dot: '#7fb6da', body: '#b6c4d0', bg: '#0b131c', acc: '#6cc4ff', join: '#7fb6da' },
};
for (const [k, c] of Object.entries(NN_KIND)) NN_THEME[k] = {
  wire: nnMix(c, NN_PANEL, .62), num: nnMix(c, NN_TEXT, .55), line: nnMix(c, NN_PANEL, .36), op: nnMix(c, NN_DARK, .12), ring: nnMix(c, NN_PANEL, .55),
  bold: nnMix(c, NN_TEXT, .18), mut: nnMix(c, '#98a2ab', .22), off: nnMix(c, NN_DARK, .18), dot: nnMix(c, NN_PANEL, .8), body: nnMix(c, '#c3c9ce', .10),
  bg: nnMix(c, '#0a0c0f', .065), acc: c, join: nnMix(c, NN_PANEL, .8),
};
// 테마(.nt-종류)와 종류(.nk-종류)의 CSS 변수. 규칙은 nn.css 에 있다
(() => {
  const css = [];
  for (const [k, t] of Object.entries(NN_THEME)) css.push(`.nt-${k}{${Object.entries({ ...t, jl: nnMix(t.join, NN_PANEL, .4), jb: nnMix(t.join, NN_PANEL, .5),
    f1: nnMix(t.acc, NN_BG, .26), f2: nnMix(t.acc, NN_BG, .6), fb: nnMix(t.acc, t.bg, .035), ft: nnMix(t.acc, '#c3ccd4', .25), s1: nnMix(t.acc, NN_BG, .30), s2: nnMix(t.acc, NN_BG, .20) }).map(([a, b]) => `--n-${a}:${b}`).join(';')}}`);
  for (const [k, c] of Object.entries(NN_KIND)) css.push(`.nk-${k}{--c:${c};--hd:${nnMix(c, NN_PANEL, .13)};--ic:${nnMix(c, NN_PANEL, .30)};--dm:${nnMix(c, NN_TEXT, .72)};--cb:${nnMix(c, NN_DARK, .11)};` +
    `--cl:${nnMix(c, NN_PANEL, .28)};--bd:${nnMix(c, NN_PANEL, .5)};--tb:${nnMix(c, NN_PANEL, .15)};--tt:${nnMix(c, NN_TEXT, .78)};--nh:${nnMix(c, NN_PANEL, .16)};--nl:${nnMix(c, NN_PANEL, .4)};--pt:${nnMix(c, NN_TEXT, .55)};--pb:${nnMix(c, NN_BG, .6)}}`);
  const el = document.createElement('style');
  el.textContent = css.join('\n');
  document.head.appendChild(el);
})();

// 아이콘 ------------------------------

const nnDots = (list, r) => list.map(([x, y]) => `<circle cx="${x}" cy="${y}" r="${r}"/>`).join('');
const NN_ICON = {
  linear: '<path d="M6.5 3.5 3.5 16.5M6.5 3.5 10 16.5M6.5 3.5l10 13M13.5 3.5l-10 13M13.5 3.5 10 16.5M13.5 3.5l3 13" fill="none" stroke="currentColor" stroke-width=".9" stroke-opacity=".66"/>' +
    `<g fill="currentColor">${nnDots([[6.5, 3.5], [13.5, 3.5], [3.5, 16.5], [10, 16.5], [16.5, 16.5]], 1.9)}</g>`,
  conv: '<path d="M6 16.5 2.5 3.5M6 16.5l.25-13M6 16.5l4-13M10 16.5l-3.75-13M10 16.5v-13M10 16.5l3.75-13M14 16.5l-4-13M14 16.5l-.25-13M14 16.5l3.5-13" fill="none" stroke="currentColor" stroke-width=".9" stroke-opacity=".66"/>' +
    `<g fill="currentColor">${nnDots([[2.5, 3.5], [6.25, 3.5], [10, 3.5], [13.75, 3.5], [17.5, 3.5]], 1.5)}${nnDots([[6, 16.5], [10, 16.5], [14, 16.5]], 1.8)}</g>`,
  tconv: '<path d="M6 3.5 2.5 16.5M6 3.5l.25 13M6 3.5l4 13M10 3.5l-3.75 13M10 3.5v13M10 3.5l3.75 13M14 3.5l-4 13M14 3.5l-.25 13M14 3.5l3.5 13" fill="none" stroke="currentColor" stroke-width=".9" stroke-opacity=".66"/>' +
    `<g fill="currentColor">${nnDots([[2.5, 16.5], [6.25, 16.5], [10, 16.5], [13.75, 16.5], [17.5, 16.5]], 1.5)}${nnDots([[6, 3.5], [10, 3.5], [14, 3.5]], 1.8)}</g>`,
  mod: '<path d="M7.5 3C5.7 3 5 3.8 5 5.4v2c0 1.4-.6 2-1.7 2.4C4.4 10.2 5 10.8 5 12.2v2.4C5 16.2 5.7 17 7.5 17M12.5 3c1.8 0 2.5.8 2.5 2.4v2c0 1.4.6 2 1.7 2.4-1.1.4-1.7 1-1.7 2.4v2.4c0 1.6-.7 2.4-2.5 2.4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
  tcn: '<path d="M10 17 5 10M10 17l5-7M5 10 2.5 3M5 10l2.5-7M15 10l-2.5-7M15 10l2.5-7" fill="none" stroke="currentColor" stroke-width="1.1" stroke-opacity=".75"/>' +
    `<g fill="currentColor"><circle cx="10" cy="17" r="1.9"/>${nnDots([[5, 10], [15, 10]], 1.7)}${nnDots([[2.5, 3], [7.5, 3], [12.5, 3], [17.5, 3]], 1.5)}</g>`,
  rnn: '<rect x="6" y="9" width="8" height="8" fill="currentColor"/><path d="M14 13h4V3.5H2V13h1.5" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M2.8 10.2 6 13l-3.2 2.8z" fill="currentColor"/>',
  attn: `<g fill="currentColor">${[[1, .35, .15, .15], [.5, 1, .25, .15], [.15, .7, 1, .25], [.15, .25, .55, 1]].map((r, j) => r.map((o, i) => `<rect x="${(2 + i * 4.1).toFixed(1)}" y="${(2 + j * 4.1).toFixed(1)}" width="3.7" height="3.7" fill-opacity="${o}"/>`).join('')).join('')}</g>`,
  emb: '<g fill="none" stroke="currentColor" stroke-width="1.2" stroke-opacity=".7"><rect x="3" y="3" width="14" height="14"/><path d="M3 7.7h14M3 12.3h14"/></g><rect x="3" y="7.7" width="14" height="4.6" fill="currentColor"/>',
  in: '<path d="M3 10h9M8.5 6l4 4-4 4M16.5 3.5v13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
  out: '<path d="M3.5 3.5v13M7.5 10h9M12.5 6l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/>',
};
NN_ICON.causal = NN_ICON.conv;
const nnIcon = (name, h = 40) => `<svg class="nn-ic" aria-hidden="true" viewBox="0 0 20 20" style="height:${h}px;padding:${(h - 20) / 2}px 8px">${NN_ICON[name]}</svg>`;
const NN_UP = '<svg class="nn-chev" aria-hidden="true" viewBox="0 0 20 20"><path d="M5 12l5-5 5 5"/></svg>', NN_DOWN = '<svg class="nn-chev" aria-hidden="true" viewBox="0 0 20 20"><path d="M5 8l5 5 5-5"/></svg>';

// 글과 숫자 ------------------------------

const nnFmt = n => Number(n).toLocaleString('ko-KR');
const nnR = v => Math.round(v * 10) / 10;
const NN_FONT = {};
const nnCtx = document.createElement('canvas').getContext('2d');
// 글의 폭. 글꼴 변수는 테마 CSS 에 있다
function nnTw(s, px, weight = 400, fam = 'mono') {
  const f = NN_FONT[fam] ||= getComputedStyle(document.documentElement).getPropertyValue(`--font-${fam}`).trim() || 'sans-serif';
  nnCtx.font = `${weight} ${px}px ${f}`;
  return Math.ceil(nnCtx.measureText(String(s)).width);
}
// 폭 w 안에서 몇 줄이 되는지. 낱말 단위로 넘긴다
function nnLines(s, w, px, fam = 'body') {
  let n = 0;
  for (const par of String(s).split('\n')) {
    let cur = 0;
    n++;
    for (const word of par.split(' ')) {
      const x = nnTw(word + ' ', px, 400, fam);
      if (cur && cur + x > w) { n++; cur = x; } else cur += x;
    }
  }
  return n;
}
const nnDim = s => String(s).split('×');
const nnLast = (shape, w) => [...nnDim(shape).slice(0, -1), w].join('×');
// 여러 선이 들어오거나 나갈 때 i 번째 자리
const nnSpread = (w, n, i, gap = 72) => n <= 1 ? w / 2 : w / 2 + (i - (n - 1) / 2) * Math.min(gap, (w - 36) / (n - 1));

// 선: 두께 3, 꺾은선, 끝에 화살촉 ------------------------------

function nnPath(pts, arrow) {
  const p = pts.filter((q, i) => !i || Math.abs(q[0] - pts[i - 1][0]) + Math.abs(q[1] - pts[i - 1][1]) > .4);
  if (p.length < 2) return '';
  const [x, y] = p[p.length - 1], [px, py] = p[p.length - 2];
  const len = Math.hypot(x - px, y - py), ux = (x - px) / len, uy = (y - py) / len;
  let tip = '';
  if (arrow) {
    p[p.length - 1] = [x - ux * 8, y - uy * 8];
    tip = `<polygon points="${nnR(x)},${nnR(y)} ${nnR(x - ux * 11 - uy * 6)},${nnR(y - uy * 11 + ux * 6)} ${nnR(x - ux * 11 + uy * 6)},${nnR(y - uy * 11 - ux * 6)}"/>`;
  }
  return `<path class="ln" d="M${p.map(q => q.map(nnR).join(' ')).join('L')}"/>${tip}`;
}

// 펼친 블록의 속을 그리는 종이. 자리는 블록의 왼쪽 위에서 잰 px
class NnSheet {
  constructor(kind) { this.kind = kind; this.c = NN_KIND[kind]; this.t = NN_THEME[kind]; this.wires = []; this.parts = []; this.back = []; }
  wire(pts, arrow = true, color = '') { this.wires.push(color ? `<g style="--n-wire:${color}">${nnPath(pts, arrow)}</g>` : nnPath(pts, arrow)); }
  v(x, y1, y2, num = '', arrow = true, ny = null) { this.wire([[x, y1], [x, y2]], arrow); this.num(x + 9, (ny ?? (y1 + y2 - (arrow ? 8 : 0)) / 2) - 8, num); }
  h(x1, x2, y, arrow = true, color = '') { this.wire([[x1, y], [x2, y]], arrow, color); }
  num(x, y, s) { if (s !== '') this.parts.push(`<span class="nn-num" style="left:${nnR(x)}px;top:${nnR(y)}px">${esc(s)}</span>`); }
  txt(x, y, s, style = '') { this.parts.push(`<span class="nn-cap" style="left:${x}px;top:${y}px;${style}">${esc(s)}</span>`); }
  dot(x, y, color = '') { this.wires.push(`<circle class="jt" cx="${x}" cy="${y}" r="4"${color ? ` style="fill:${color}"` : ''}/>`); }
  add(x, y, b) { this.parts.push(`<div class="nn-at" style="left:${nnR(x)}px;top:${nnR(y)}px;width:${b.w}px;height:${b.h}px">${b.html}</div>`); }
  svg(x, y, w, h, alt, body) { this.parts.push(`<svg class="nn-pic" role="img" aria-label="${esc(alt)}" viewBox="0 0 ${w} ${h}" style="left:${x}px;top:${y}px;width:${w}px;height:${h}px">${body}</svg>`); }
  // 설명 글. 차지한 높이를 돌려준다
  note(x, y, w, title, body, params = '') {
    this.parts.push(`<div class="nn-note" style="left:${x}px;top:${y}px;width:${w}px">${title ? `<h5>${esc(title)}</h5>` : ''}<p>${esc(body)}</p>${params ? `<div class="pm">params <b>${esc(params)}</b></div>` : ''}</div>`);
    return (title ? 24 : 0) + nnLines(body, w - 4, 13) * 20 + (params ? 8 + nnLines('params ' + params, w - 4, 12, 'mono') * 18 : 0);
  }
  html(w, h) { return `${this.back.join('')}<svg class="nn-in" width="${w}" height="${h}">${this.wires.join('')}</svg>${this.parts.join('')}`; }
}

// 작은 조각 ------------------------------

const nnBox = (title, right = '', w = 0, dash = false) => {
  const need = nnTw(title, 13, 600) + (right ? nnTw(right, 12) + 8 : 0) + 24;
  w = Math.max(w, need);
  return { w, h: 32, html: `<div class="nn-op${dash ? ' dash' : ''}"><b>${esc(title)}</b>${right ? `<i>${esc(right)}</i>` : ''}</div>` };
};
const nnCirc = sym => ({ w: 30, h: 30, html: `<div class="nn-o">${esc(sym)}</div>` });
// 모양을 바꾸는 연산: 앞 모양 -이름-> 뒤 모양
const nnShapeOp = (a, name, b) => ({ w: 2 * Math.round((nnTw(a, 12, 600) + nnTw(b, 12, 600) + nnTw(name, 12) + 74) / 2), h: 32,
  html: `<div class="nn-op sh"><b>${esc(a)}</b><u></u><i>${esc(name)}</i><svg aria-hidden="true" viewBox="0 0 16 8"><path d="M0 4h10"/><polygon points="9,.5 16,4 9,7.5"/></svg><b>${esc(b)}</b></div>` });
const nnTag = (kind, text, w = 0) => { w = Math.max(w, nnTw(text, 13, 600, 'body') + 30); return { w, h: 28, html: `<div class="nn-tag nk-${kind}">${esc(text)}</div>` }; };
function nnJoin(segs, total) {
  const named = segs.length <= 10 ? segs : [{ name: `${segs.length}개`, w: '' }];
  let x = 0;
  const out = named.map(s => {
    const w = Math.max(56, (s.name ? nnTw(s.name, 12) + 6 : 0) + nnTw(s.w, 12, 600) + 24), o = { ...s, x, bw: w };
    x += w;
    return o;
  });
  const tw = nnTw('= ' + total, 12, 600) + 16;
  return { w: x + tw, h: 30, at: i => { const s = out[named === segs ? i : 0]; return s.x + s.bw / 2; },
    html: `<div class="nn-j">${out.map(s => `<span style="width:${s.bw}px">${s.name ? `<i>${esc(s.name)}</i>` : ''}<b>${s.w}</b></span>`).join('')}<span class="tt" style="width:${tw}px">= ${total}</span></div>` };
}
function nnHeat(n, size, kind, row = null) {
  const c = NN_KIND[kind], lo = nnMix(c, NN_PANEL, .13), u = (size - n + 1) / n, out = [];
  for (let j = 0; j < n; j++) {
    const w = Array.from({ length: n }, (_, i) => Math.exp(-Math.abs(i - j) * .55 + (i === 2 || i === n - 4 ? 1.5 : 0))), top = Math.max(...w);
    w.forEach((v, i) => out.push(`<rect x="${nnR(i * (u + 1))}" y="${nnR(j * (u + 1))}" width="${nnR(u)}" height="${nnR(u)}" fill="${nnMix(c, lo, v / top)}"/>`));
  }
  if (row !== null) out.push(`<rect x="-2" y="${nnR(row * (u + 1) - 2)}" width="${size + 4}" height="${nnR(u + 4)}" fill="none" stroke="${NN_TEXT}" stroke-width="1.5"/>`);
  return out.join('');
}

// 닫힌 블록 ------------------------------

const NN_TITLE_PX = 15;
const nnDimsHTML = d => d ? `<span class="dm">${esc(d[0])}<br>${esc(d[1])}</span>` : '';
const nnDimsW = d => d ? Math.max(nnTw(d[0], 12, 600), nnTw(d[1], 12, 600)) + 24 : 12;
const nnCellsHTML = (cells, ws) => `<div class="nn-cells">${cells.map((c, i) => `<span class="${c[2] ? 'df' : ''}" style="width:${ws[i]}px">${esc(c[0])}<b>${esc(c[1])}</b></span>`).join('')}</div>`;
function nnCellW(cells, w) {
  const ws = cells.map(c => Math.max(58, nnTw(c[1], 12, 600) + 20, nnTw(c[0], 11, 400, 'body') + 18)), sum = ws.reduce((a, b) => a + b, 0);
  const total = Math.max(w, sum), more = (total - sum) / cells.length;
  return { w: total, ws: ws.map(x => x + more) };
}
// 가중치 층: 그림 칸 + 이름 + 치수 두 줄(위 들어오는 수, 아래 나가는 수), 있으면 아래에 파라미터 칸
function nnLayer(n) {
  const dims = [n.din, n.dout], cells = n.cells || [];
  let w = Math.max(cells.length ? 240 : 170, 36 + 12 + nnTw(n.title, NN_TITLE_PX, 600, 'body') + nnDimsW(dims) + 10), ws = [];
  if (cells.length) ({ w, ws } = nnCellW(cells, w));
  w = Math.round(w);
  return { w, h: cells.length ? 76 : 40, html: `<div class="nn-b nk-${n.type}"><div class="nn-hd">${nnIcon(n.type)}<b>${esc(n.title)}</b>${nnDimsHTML(dims)}</div>${cells.length ? nnCellsHTML(cells, ws) : ''}</div>` };
}
// 커스텀 모듈과 그 밖의 모듈의 이름표: 이름 + 설명, 오른쪽에 모양 변화
function nnModHead(title, desc, right) {
  const w = 36 + 12 + Math.max(nnTw(title, NN_TITLE_PX, 600, 'body') + (right ? nnTw(right, 12, 600) + 20 : 0), desc ? nnTw(desc, 12) : 0) + 24;
  const h = desc ? 58 : 40;
  return { w, h, html: (tail = '') => `<div class="nn-hd" style="height:${h}px">${nnIcon('mod', h)}<span class="tx"><span><b>${esc(title)}</b>${right ? `<em>${esc(right)}</em>` : ''}</span>${desc ? `<small>${esc(desc)}</small>` : ''}</span>${tail}</div>` };
}

// 블록 하나의 모양: { w, h, html, inX(포트), outX(포트) }. text: 들어오는 선의 숫자 폭 가운데 가장 큰 것. pair: 셈 동그라미에 둘이 들어온다. 옆으로 들어올 선의 자리를 양쪽에 둔다 ------------------------------

const NN_OPENABLE = new Set(['linear', 'emb', 'conv', 'causal', 'tconv', 'attn', 'rnn', 'norm', 'act', 'drop']);
function nnShape(n, open, text = 0, pair = false) {
  const ni = n.inPorts?.length || 1, no = n.outPorts?.length || 1, gap = Math.max(72, text + 22), pad = Math.max(34, text + 10);
  const ports = b => ({ ...b, inX: p => nnSpread(b.w, ni, Math.max(0, (n.inPorts || []).indexOf(p)), gap), outX: p => nnSpread(b.w, no, Math.max(0, (n.outPorts || []).indexOf(p))) });
  const roomy = Math.max(ni, no) > 1 ? 40 + (Math.max(ni, no) - 1) * Math.max(64, text + 22) : 0;
  if (open && NN_OPENABLE.has(n.type)) return nnOpened(n);
  switch (n.type) {
    case 'pin': return { w: 10, h: 0, html: '', inX: () => 5, outX: () => 5 };
    case 'in': case 'out': {
      const w = 36 + 12 + nnTw(n.title, 15, 600, 'body') + 16 + nnTw(n.shape, 12, 600) + 12;
      return ports({ w: Math.max(140, w), h: 40, html: `<div class="nn-io">${nnIcon(n.type)}<b>${esc(n.title)}</b><span>${esc(n.shape)}</span></div>` });
    }
    case 'calc': return pair ? { w: 30 + 2 * pad, h: 30, pad, html: nnCirc(n.title).html, inX: () => 15 + pad, outX: () => 15 + pad } : ports(nnCirc(n.title));
    case 'norm': case 'act': case 'drop': return ports(nnTag(n.type, n.title));
    case 'cat': { const j = nnJoin(n.segs, n.w); return { ...j, inX: j.at, outX: () => j.w / 2 }; }
    case 'shape': return ports(n.a && n.b ? nnShapeOp(n.a, n.title, n.b) : nnBox(n.title, '', roomy));
    case 'op': return ports(nnBox(n.title, n.right || n.sub || '', roomy));
    case 'const': return ports(nnBox(n.title, n.shape, 0, true));
    case 'mod': { const b = nnModHead(n.title, n.info || '', n.sub || ''); return ports({ ...b, w: Math.max(b.w, roomy), html: `<div class="nn-b nk-mod">${b.html()}</div>` }); }
    default: { const b = nnLayer(n); return ports(b); }
  }
}

// 펼친 블록 ------------------------------

// 속에서 쓰는 값은 묶기 전 첫 블록의 것이다(반복 블록은 칸마다 값이 1·2·4·8 처럼 모여 있다)
const nnCell = (n, name) => (n.cells0 || n.cells || []).find(c => c[0] === name)?.[1];
const nnNums = s => (String(s ?? '').match(/\d+/g) || []).map(Number);

function nnOpened(n) {
  const S = new NnSheet(n.type);
  const draw = { linear: nnOpenLinear, emb: nnOpenEmb, conv: nnOpenConv, causal: nnOpenConv, tconv: nnOpenConv, attn: nnOpenAttn, rnn: nnOpenRnn, norm: nnOpenNorm, act: nnOpenAct, drop: nnOpenDrop }[n.type];
  const tag = ['norm', 'act', 'drop'].includes(n.type), cells = n.cells || [], top = 40 + (cells.length ? 36 : 0);
  const o = draw(S, n, top);   // { w, h, split, inX, outX }
  const title = n.title + (n.rep > 1 ? ` · ×${n.rep} 가운데 첫째` : '');
  const head = tag ? `<div class="nn-hd tag"><b>${esc(title)}</b>${NN_UP}</div>` : `<div class="nn-hd">${nnIcon(n.type)}<b>${esc(title)}</b>${nnDimsHTML([n.din, n.dout])}${NN_UP}</div>`;
  return { w: o.w, h: o.h, inX: typeof o.inX === 'function' ? o.inX : () => o.inX, outX: typeof o.outX === 'function' ? o.outX : () => o.outX, opened: true,
    html: `<div class="nn-b open nk-${n.type} nt-${n.type}">${head}${cells.length ? nnCellsHTML(cells, nnCellW(cells, o.w).ws) : ''}${o.split ? `<hr style="left:${o.split}px;top:${top}px">` : ''}${S.html(o.w, o.h)}</div>` };
}
// 위에서 아래로 이어지는 계산. steps: { box } | { shape } | { bias }, 앞 선의 숫자는 num. 다음 선이 시작하는 y 를 돌려준다
function nnFlow(S, f, y, steps, gap = 38) {
  for (const s of steps) {
    S.v(f, y, y + gap, s.num);
    y += gap;
    if (s.bias !== undefined) {
      const b = nnBox('bias', s.bias);
      S.add(f - 15, y, nnCirc('+'));
      S.add(f + 60, y - 1, b);
      S.h(f + 60, f + 16, y + 15);
      y += 30;
    } else { S.add(f - s.b.w / 2, y, s.b); y += s.b.h; }
  }
  return y;
}
const nnTail = 40;   // 마지막 계산에서 카드 아래까지

function nnOpenLinear(S, n, b) {
  const f = 110, rx = 320, c = S.c;
  const steps = [{ num: n.din, b: nnBox('× weight', `${n.dout}×${n.din}`, 170) }];
  if (n.bias) steps.push({ num: n.dout, bias: n.dout });
  const y = nnFlow(S, f, b, steps, 46);
  const ix = [0, 1, 2, 3, 4, 5].slice(0, Math.max(1, Math.min(6, +n.din || 6))), ox = [0, 1, 2, 3, 4, 5, 6, 7].slice(0, Math.max(1, Math.min(8, +n.dout || 8)));
  const X = (i, k) => k === 1 ? 140 : 12 + i * 256 / (k - 1), hot = Math.min(5, ox.length - 1);
  S.svg(rx, b + 22, 280, 110, 'input 유닛 모두가 output 유닛 하나하나에 이어진다',
    ox.flatMap(o => ix.map(i => `<path d="M${X(i, ix.length)} 12 ${X(o, ox.length)} 98" stroke="${c}" stroke-width="${o === hot ? 2 : .7}" stroke-opacity="${o === hot ? 1 : .28}"/>`)).join('') +
    ix.map(i => `<circle cx="${X(i, ix.length)}" cy="12" r="5" fill="${c}"/>`).join('') + ox.map(o => `<circle cx="${X(o, ox.length)}" cy="98" r="5" fill="${o === hot ? c : nnMix(c, NN_PANEL, .45)}"/>`).join(''));
  const less = +n.din > 6 || +n.dout > 8;
  const hn = S.note(rx, b + 148, 300, '', `output 유닛 하나는 input 유닛 ${n.din}개에 각자의 weight를 곱해 더한 값${n.bias ? '에 bias를 더한 것' : ''}입니다.${less ? ' 그림은 유닛 수를 줄여 그렸습니다.' : ''}`,
    `${n.din}×${n.dout}${n.bias ? ` + ${n.dout}` : ''} = ${nnFmt(n.din * n.dout + (n.bias ? n.dout : 0))}`);
  const h = Math.max(y + nnTail, b + 148 + hn + 18);
  S.v(f, y, h - 1, n.dout);
  return { w: 640, h, split: 300, inX: f, outX: f };
}

function nnOpenEmb(S, n, b) {
  const f = 150, rx = 320, c = S.c, row = Math.min(417, Math.max(0, n.din - 1));
  const y = nnFlow(S, f, b, [{ num: '1 (번호)', b: nnBox('weight[번호]', `${n.din}×${n.dout}`, 190) }], 60);
  S.svg(rx, b + 20, 280, 124, `${n.din}줄짜리 표에서 번호에 맞는 줄 하나를 꺼낸다`,
    Array.from({ length: 77 }, (_, k) => `<rect x="${60 + k % 11 * 20}" y="${Math.floor(k / 11) * 18}" width="18" height="16" fill="${Math.floor(k / 11) === 3 ? c : S.t.off}"/>`).join('') +
    `<path d="M32 62h16" stroke="${S.t.wire}" stroke-width="3"/><polygon points="46,56.5 56,62 46,67.5" fill="${S.t.wire}"/>`);
  S.num(rx, b + 73, String(row));
  const hn = S.note(rx, b + 160, 300, '', `번호 ${row}${/[2459]$/.test(String(row)) ? '가' : '이'} 들어오면 표의 ${row}번 줄 ${n.dout}값을 그대로 꺼냅니다. 곱하기나 bias는 없습니다.`, `${n.din}×${n.dout} = ${nnFmt(n.din * n.dout)}`);
  const h = Math.max(y + nnTail, b + 160 + hn + 18);
  S.v(f, y, h - 1, n.dout);
  return { w: 640, h, split: 300, inX: f, outX: f };
}

// Conv1d, Conv2d, CausalConv, ConvTranspose
function nnOpenConv(S, n, b) {
  const f = 124, rx = 320, c = S.c, t = S.t, groups = n.groups || 1, up = n.type === 'tconv', [Lin, Lout] = n.size || [[], []], nd = Lin.length || 1;
  const ax = name => { const v = nnNums(nnCell(n, name)); return Array.from({ length: nd }, (_, i) => v[i] ?? v[0] ?? (name === 'padding' ? 0 : 1)); };
  const K = ax('kernel'), St = ax('stride'), D = ax('dilation'), pt = nnCell(n, 'padding') || '0', span = K.map((k, i) => (k - 1) * D[i]);
  const front = /^앞/.test(pt), pair = /, /.test(pt), P = ax('padding'), pad = pt === 'same' ? span : front ? P : pair ? [nnNums(pt)[0] + nnNums(pt)[1]] : P.map(p => p * 2);
  const label = pt === 'same' ? 'same' : front ? pt : pair ? pt : nd === 1 ? `양끝 ${P[0]}` : P.join('×');
  const sh = (L, ch) => [...L, ch].join('×'), w = nnBox('× weight', up ? `${n.din}×${n.dout / groups}×${K.join('×')}` : `${n.dout}×${n.din / groups}×${K.join('×')}`, 170), any = pad.some(Boolean);
  const steps = [];
  if (up) {
    const full = Lin.map((L, i) => (L - 1) * St[i] + span[i] + 1);
    steps.push({ num: n.din, b: w });
    if (any) steps.push({ num: n.dout, b: nnShapeOp(sh(full, n.dout), `crop ${label}`, sh(Lout, n.dout)) });
  } else {
    if (any) steps.push({ num: n.din, b: nnShapeOp(sh(Lin, n.din), `pad ${label}`, sh(Lin.map((L, i) => L + pad[i]), n.din)) });
    steps.push({ num: n.din, b: w });
  }
  if (n.bias) steps.push({ num: n.dout, bias: n.dout });
  const y = nnFlow(S, f, b, steps);
  const half = nnMix(c, NN_PANEL, .5), k = K[0], s = St[0], d = D[0], one = nnFmt(k);
  let alt, pic, ph = 92, text;
  const cell = (x, yy, fill, size, dash) => `<rect x="${nnR(x)}" y="${yy}" width="${nnR(size)}" height="${nnR(size)}" fill="${fill}"${dash ? ` stroke="${t.mut}" stroke-width="1" stroke-dasharray="3 2"` : ''}/>`;
  const len = Lin.join('×') === Lout.join('×') ? `길이 ${Lin[0]}은 그대로입니다.` : `길이 ${Lin[0]}에서 ${Lout[0]}${Lout[0] < Lin[0] ? '로 줄어듭니다.' : '로 늘어납니다.'}`;
  if (nd > 1) {
    const kk = Math.min(7, k), p0 = Math.min(3, Math.floor(pad[0] / 2)), u = 9;
    const real = (i, j) => i >= p0 && i < 13 - p0 && j >= p0 && j < 13 - p0;
    let g = '';
    for (let j = 0; j < 13; j++) for (let i = 0; i < 13; i++) {
      const on = i >= 2 && i < 2 + kk && j >= 2 && j < 2 + kk, r = real(i, j);
      g += `<rect x="${i * u + .5}" y="${j * u + .5}" width="7" height="7" fill="${on ? half : r ? t.off : 'none'}" stroke="${r ? 'none' : t.line}" stroke-width="1"/>`;
    }
    const e = 17 + kk * 9 + 1;
    g += `<rect x="17" y="17" width="${kk * 9 + 1}" height="${kk * 9 + 1}" fill="none" stroke="${c}" stroke-width="2"/>`;
    for (let j = 0; j < 4; j++) for (let i = 0; i < 4; i++) g += `<rect x="${196 + i * 18}" y="${23 + j * 18}" width="16" height="16" fill="${i === 1 && j === 1 ? c : t.off}"/>`;
    g += `<path d="M${e} 17 214 41M${e} ${e} 214 57" stroke="${c}" stroke-width="2" fill="none"/>`;
    [alt, pic, ph] = [`output 한 자리가 input의 ${K.join('×')} 구역을 읽는다`, g, 117];
    text = up ? `input 한 자리가 output의 ${K.join('×')} 구역에 퍼지고, 겹치는 자리는 더합니다.` : `output 한 자리가 input의 ${K.join('×')} 구역을 읽고, 다음 output은 ${St.join('×')}칸 옆에서 읽습니다.`;
    text += `${any && !up ? ' 테두리만 있는 자리는 padding입니다.' : ''} 크기는 ${Lin.join('×')}에서 ${Lout.join('×')}${Lin.join() === Lout.join() ? ' 그대로입니다.' : '로 바뀝니다.'} 그림은 크기를 줄여 그렸습니다.`;
  } else if (front) {
    const R = Math.min(Lin[0], span[0] + 4), N = pad[0] + R, p = Math.min(26, 290 / N), z = Math.max(2, p - (p > 12 ? 6 : 2)), reads = Array.from({ length: k }, (_, i) => N - 1 - i * d), top = 4 + z + 4;
    pic = Array.from({ length: N }, (_, i) => cell(i * p, 4, reads.includes(i) ? c : t.off, z, i < pad[0])).join('') + Array.from({ length: R }, (_, i) => cell((i + pad[0]) * p, 72, i === R - 1 ? c : t.off, z)).join('') +
      reads.map(i => `<path d="M${nnR(i * p + z / 2)} ${nnR(top)} ${nnR((N - 1) * p + z / 2)} 70" stroke="${c}" stroke-width="2"/>`).join('');
    const back = Array.from({ length: k }, (_, i) => i ? `${i * d} step 전` : '지금').slice(0, 5).join(', ');
    alt = `output step 하나가 input의 ${back}을 읽는다`;
    text = `output step 하나는 input의 ${back}${k > 5 ? ' …' : ''}을 읽습니다. 점선은 앞에 덧댄 padding입니다. 앞에만 덧대므로 뒤의 step은 보지 않습니다.`;
  } else {
    // 넓은 쪽(conv 는 input, ConvTranspose 는 output) 여러 칸과 좁은 쪽 한 칸이 이어진다
    const p1 = pt === 'same' ? Math.floor(span[0] / 2) : pair ? nnNums(pt)[0] : P[0], wide = span[0] + 1 + 3 * s, N = wide, p = Math.min(28, 290 / N), z = Math.max(2, p - (p > 14 ? 12 : 3));
    const hit = i => Array.from({ length: k }, (_, j) => i * s + j * d), A = hit(1), B = hit(2), mid = i => (i * s + span[0] / 2) * p, yw = up ? 72 : 4, yn = up ? 4 : 72, zy = Math.min(16, Math.max(z, 6));
    const bar = (x, yy, fill, dash) => `<rect x="${nnR(x)}" y="${yy}" width="${nnR(z)}" height="${nnR(zy)}" fill="${fill}"${dash ? ` stroke="${t.mut}" stroke-width="1" stroke-dasharray="3 2"` : ''}/>`;
    const line = (i, j) => { const x1 = nnR(j * p + z / 2), x2 = nnR(mid(i) + z / 2), strong = i === 1; return `<path d="M${up ? x2 : x1} ${nnR(4 + zy + 2)} ${up ? x1 : x2} 70" stroke="${c}" stroke-width="${strong ? 2 : 1.2}" stroke-opacity="${strong ? 1 : .5}"/>`; };
    pic = Array.from({ length: N }, (_, i) => bar(i * p, yw, A.includes(i) ? c : B.includes(i) ? half : t.off, i < p1 || (!up && p1 > 0 && i >= N - p1) || (up && i >= N - p1))).join('') +
      B.map(j => line(2, j)).join('') + A.map(j => line(1, j)).join('') + [0, 1, 2, 3].map(i => bar(mid(i), yn, i === 1 ? c : i === 2 ? half : t.off)).join('');
    const each = d > 1 ? `${d}칸씩 띄운 ${one} step` : `${one} step`;
    alt = up ? `input step 하나가 output ${each}에 퍼지고 겹치는 자리는 더한다` : `output step 하나가 input ${each}을 읽는다`;
    text = up ? `Conv1d와 방향이 반대입니다. input step 하나가 output ${each}에 퍼지고, 겹치는 자리는 더합니다.${any ? ' 점선은 잘라 내는 양끝입니다.' : ''} ${len}`
      : `output step 하나가 input ${each}을 모아 읽고, 다음 output은 ${s} step 옆에서 읽습니다.${any ? ' 점선은 양끝에 덧댄 padding입니다.' : ''} ${len}`;
  }
  if (groups > 1) text += ` channel을 ${groups}묶음으로 나눠 묶음끼리만 계산합니다.`;
  S.svg(rx, b + 16, 290, ph, alt, pic);
  const total = n.din * n.dout / groups * K.reduce((a, q) => a * q, 1) + (n.bias ? n.dout : 0);
  const hn = S.note(rx, b + ph + 28, 304, '', text, `${groups > 1 ? `${n.din}×${n.dout}×${K.join('×')} ÷ ${groups}` : `${n.din}×${n.dout}×${K.join('×')}`}${n.bias ? ` + ${n.dout}` : ''} = ${nnFmt(total)}`);
  const h = Math.max(y + nnTail, b + ph + 28 + hn + 18);
  S.v(f, y, h - 1, n.dout);
  return { w: 640, h, split: 300, inX: f, outX: f };
}

function nnOpenAttn(S, n, b) {
  const heads = +nnCell(n, 'heads'), hd = +nnCell(n, 'head dim'), E = n.dout, split = 356, h = b + 480, q = 72, k = 176, v = 278, m = 124;
  const T = +nnDim(n.ins?.[0]?.shape || '').slice(-2)[0] || 24, names = (n.ins || []).map(p => p.name), many = (n.inPorts || []).length > 1;
  S.back.push(`<div class="nn-f stack in" style="left:18px;top:${b + 112}px;width:316px;height:204px"><span class="nn-n">×${heads}</span></div>`);
  if (!many) { S.v(k, b, b + 22, E, false, b + 11); S.h(q, v, b + 22, false); }
  for (const [x, nm] of [[q, 'Q'], [k, 'K'], [v, 'V']]) {
    const t = nnTag('linear', `Linear ${nm}`, 92);
    S.v(x, many ? b : b + 22, b + 56);
    S.add(x - t.w / 2, b + 56, t);
  }
  S.v(q, b + 84, b + 148, hd, true, b + 99); S.v(k, b + 84, b + 148, hd, true, b + 99);
  S.num(v + 9, b + 91, hd);
  const a1 = nnBox(`Q·Kᵀ ÷ √${hd}`, '', 160), a2 = nnTag('act', 'softmax', 88), a3 = nnBox('× V', '', 100), a4 = nnShapeOp(`${heads}×${hd}`, 'concat', String(E)), a5 = nnTag('linear', 'Linear', 80);
  S.add(m - a1.w / 2, b + 148, a1); S.v(m, b + 180, b + 210, T);
  S.add(m - a2.w / 2, b + 210, a2); S.v(m, b + 238, b + 266, T);
  S.add(m - a3.w / 2, b + 266, a3);
  S.wire([[v, b + 84], [v, b + 282], [m + a3.w / 2 + 1, b + 282]]);
  S.txt(236, b + 296, 'head 하나');
  S.v(m, b + 298, b + 354, hd, true, b + 338);
  S.add(m - a4.w / 2, b + 354, a4); S.v(m, b + 386, b + 416, E);
  S.add(m - a5.w / 2, b + 416, a5); S.v(m, b + 444, h - 1, E);
  const rx = split + 22, N = Math.min(24, Math.max(4, T)), row = Math.round(N * .62);
  S.txt(rx, b + 18, `key ${T} step →`);
  S.svg(rx, b + 40, 190, 190, 'attention matrix. 행은 query, 열은 key', nnHeat(N, 190, 'attn', row));
  S.txt(rx + 198, b + 40 + Math.round((row + .5) * 190 / N) - 8, `query ${row + 1}`, `color:${NN_TEXT}`);
  S.note(rx, b + 246, 246, 'Attention matrix', `softmax를 지난 ${T}×${T} 값입니다.${T > 24 ? ' 그림은 24칸만 그렸습니다.' : ''} 한 줄이 query step 하나이고, 어느 key step을 얼마나 볼지 나타냅니다. 한 줄의 합은 1입니다. 색은 보기로 넣은 값입니다.`,
    `4 × (${n.din}×${E}${n.bias ? ` + ${E}` : ''}) = ${nnFmt(n.params)}`);
  const at = { query: q, key: k, value: v };
  return { w: 640, h, split, inX: p => many ? at[names[p]] ?? v + 50 : k, outX: p => p ? m + 60 : m };
}

function nnOpenRnn(S, n, b) {
  const H = n.hidden, layers = +nnCell(n, 'layers') || 1, bi = nnCell(n, 'bidirectional') === 'True', W = 640, c = S.c;
  const more = `${bi ? ' 반대 방향으로 한 번 더 읽어 두 결과를 이어 붙입니다.' : ''}${layers > 1 ? ' 그림은 첫째 layer이고, 다음 layer는 h(t)를 x로 받습니다.' : ''}`;
  const g0 = { LSTM: 4, GRU: 3, RNN: 1 }[n.title] || 1, per = i => g0 * ((i ? H * (bi ? 2 : 1) : n.din) * H + H * H + (n.bias ? 2 * H : 0)) * (bi ? 2 : 1);
  const params = layers > 1 && layers < 4 ? `${Array.from({ length: layers }, (_, i) => nnFmt(per(i))).join(' + ')} = ${nnFmt(n.params)}` : nnFmt(n.params);
  const jn = nnJoin([{ name: 'x(t)', w: n.din }, { name: 'h(t−1)', w: H }], n.din + H);
  if (n.title !== 'LSTM') {
    // GRU 와 기본 RNN: 이어 붙인 값에서 gate 와 새 값을 만들어 h 를 바꾼다
    const gru = n.title === 'GRU', jx = 40, f = jx + jn.w / 2;
    S.add(jx, b + 38, jn);
    S.v(jx + jn.at(0), b, b + 38, n.din); S.v(jx + jn.at(1), b, b + 38, H);
    const steps = gru ? [{ num: n.din + H, b: nnBox('σ(Linear)', 'reset r, update z') }, { num: H, b: nnBox('tanh(Linear)', 'x(t), r × h(t−1)') }, { num: H, b: nnBox('z × h(t−1) + (1−z) × 새 값', '') }]
      : [{ num: n.din + H, b: nnBox('tanh(Linear)', '') }];
    const y = nnFlow(S, f, b + 68, steps);
    const hn = S.note(380, b + 24, 240, gru ? 'Gate 둘' : 'Hidden state', (gru ? 'reset은 앞 step의 h를 새 값을 만들 때 얼마나 쓸지, update는 앞 step의 h를 얼마나 남길지 정합니다. h(t)가 다음 step으로 이어지는 기억입니다.'
      : '앞 step의 h와 지금 x로 새 h를 만듭니다. h(t)가 다음 step으로 이어지는 기억입니다.') + more, params);
    const h = Math.max(y + 44, b + 24 + hn + 18);
    S.v(f, y, h - 1, `h(t) ${H}`);
    return { w: W, h, split: 360, inX: p => jx + jn.at(p ? 1 : 0), outX: p => f + p * 60 };
  }
  const jx = 157, h = b + 480, G = [[110, 'forget', 'σ'], [240, 'input', 'σ'], [370, 'candidate', 'tanh'], [520, 'output', 'σ']], [g1, g2, g3, g4] = G.map(g => g[0]);
  S.add(jx, b + 38, jn);
  S.v(jx + jn.at(0), b, b + 38, n.din); S.v(jx + jn.at(1), b, b + 38, H);
  const jm = jx + jn.w / 2;
  S.v(jm, b + 68, b + 90, n.din + H, false, b + 79);
  S.h(g1, g4, b + 90, false);
  for (const [x, nm, a] of G) {
    S.v(x, b + 90, b + 116);
    S.add(x - 42, b + 116, nnTag('linear', 'Linear', 84)); S.add(x - 42, b + 146, nnTag('act', a, 84));
    S.txt(x + 9, b + 95, nm);
  }
  const yi = b + 220, yc = b + 278, yo = b + 364, xm = (g2 + g3) / 2, xt = 440;
  S.v(g1, b + 174, yc - 16, H, true, b + 192);
  S.wire([[g2, b + 174], [g2, yi], [xm - 16, yi]]); S.num(g2 + 9, b + 184, H);
  S.wire([[g3, b + 174], [g3, yi], [xm + 16, yi]]); S.num(g3 + 9, b + 184, H);
  S.add(xm - 15, yi - 15, nnCirc('×')); S.v(xm, yi + 15, yc - 16, H);
  S.h(24, g1 - 16, yc, true, c); S.h(g1 + 15, xm - 16, yc, true, c); S.h(xm + 15, W - 24, yc, true, c);
  S.add(g1 - 15, yc - 15, nnCirc('×')); S.add(xm - 15, yc - 15, nnCirc('+'));
  S.txt(24, yc + 8, 'c(t−1)', `color:${c};font-weight:600`); S.txt(W - 56, yc + 8, 'c(t)', `color:${c};font-weight:600`);
  S.dot(xt, yc, c);
  S.v(xt, yc, yc + 30); S.add(xt - 34, yc + 30, nnTag('act', 'tanh', 68));
  S.wire([[xt, yc + 58], [xt, yo], [g4 - 16, yo]]);
  S.wire([[g4, b + 174], [g4, yc - 7]], false); S.num(g4 + 9, b + 184, H);   // cell state 선과 닿지 않고 지나간다
  S.v(g4, yc + 7, yo - 16); S.add(g4 - 15, yo - 15, nnCirc('×'));
  S.v(g4, yo + 15, h - 1, `h(t) ${H}`, true, yo + 36);
  S.note(24, yc + 46, 350, 'Cell state', '가로로 지나는 선이 step마다 이어지는 기억입니다. forget은 남길 비율, input은 새 값을 넣을 비율, output은 내보낼 비율을 정합니다.' + more, params);
  return { w: W, h, inX: p => p === 2 ? 60 : jx + jn.at(p ? 1 : 0), outX: p => p === 2 ? g4 + 64 : p === 1 ? g4 + 32 : g4 };
}

function nnOpenNorm(S, n, b) {
  const f = 98, W = 424, w = n.w, ln = /^(LayerNorm|RMSNorm)/.test(n.title), rms = n.title.startsWith('RMS'), l2 = n.title.startsWith('L2');
  const steps = l2 ? [{ num: w, b: nnBox('÷ 길이(L2 norm)', '', 132) }] : rms ? [{ num: w, b: nnBox('÷ RMS', '', 132) }] : [{ num: w, b: nnBox('− mean', '', 132) }, { num: w, b: nnBox('÷ std', '', 132) }];
  if (n.affine) steps.push({ num: w, b: nnBox('× weight', w, 132) });
  if (n.affine && n.bias) steps.push({ num: w, b: nnBox('+ bias', w, 132) });
  const y = nnFlow(S, f, b, steps, 28);
  const before = [30, 52, 44, 64, 38, 58], mean = l2 || rms ? 0 : before.reduce((a, q) => a + q) / 6, z = mean ? 1.4 : .55, base = mean ? 40 : 70;
  S.svg(212, b + 16, 200, 76, '값들의 크기를 맞춘다',
    before.map((q, i) => `<rect x="${i * 15}" y="${70 - q}" width="11" height="${q}" fill="${nnMix(S.c, NN_PANEL, .5)}"/>`).join('') + `<path d="M0 70h88M112 ${base}h88" stroke="${S.t.mut}" stroke-width="1"/>` +
    before.map((q, i) => `<rect x="${112 + i * 15}" y="${nnR(base - Math.max(q - mean, 0) * z)}" width="11" height="${nnR(Math.abs(q - mean) * z)}" fill="${S.c}"/>`).join(''));
  const over = ln || l2 ? `step마다 ${w}값을` : /^Batch/.test(n.title) ? 'channel마다 배치 전체의 값을' : /^Group/.test(n.title) ? 'channel을 몇 묶음으로 나눠 묶음마다 값을' : 'channel마다 값을';
  const what = l2 ? '길이 1인 벡터로 맞춥니다.' : rms ? '제곱평균의 제곱근으로 나눠 크기를 맞춥니다.' : '평균 0, 표준편차 1로 맞춥니다.';
  const after = n.affine ? ` 그 뒤 weight${n.bias ? '와 bias' : ''}로 다시 조정합니다.` : '';
  const hn = S.note(212, b + 108, 196, '', `${over} ${what}${after}`, n.affine ? (n.bias ? `${w} + ${w} = ${nnFmt(2 * w)}` : `${w}`) : '');
  const h = Math.max(y + 34, b + 108 + hn + 16);
  S.v(f, y, h - 1, w);
  return { w: W, h, split: 196, inX: f, outX: f };
}

const NN_CURVE = {
  SiLU: ['x · σ(x)', t => t / (1 + Math.exp(-t))], ReLU: ['max(0, x)', t => Math.max(0, t)], LeakyReLU: ['음수는 0.01배', t => t > 0 ? t : .01 * t], tanh: ['−1 ~ 1', Math.tanh],
  sigmoid: ['0 ~ 1', t => 1 / (1 + Math.exp(-t))], GELU: ['x · Φ(x)', t => t * .5 * (1 + Math.tanh(.7978845 * (t + .044715 * t ** 3)))], ELU: ['음수는 eˣ − 1', t => t > 0 ? t : Math.exp(t) - 1],
  SELU: ['1.05 × ELU', t => 1.0507 * (t > 0 ? t : 1.67326 * (Math.exp(t) - 1))], softplus: ['log(1 + eˣ)', t => Math.log1p(Math.exp(t))], Mish: ['x · tanh(softplus(x))', t => t * Math.tanh(Math.log1p(Math.exp(t)))],
  hardtanh: ['−1 ~ 1 로 자름', t => Math.max(-1, Math.min(1, t))], ReLU6: ['0 ~ 6 으로 자름', t => Math.max(0, Math.min(6, t))], PReLU: ['음수의 기울기를 학습', t => t > 0 ? t : .25 * t],
  Hardswish: ['SiLU 를 꺾은선으로', t => t * Math.max(0, Math.min(6, t + 3)) / 6], softsign: ['x / (1 + |x|)', t => t / (1 + Math.abs(t))],
};
function nnOpenAct(S, n, b) {
  const f = 60, W = 424, soft = /softmax$/.test(n.title), name = n.title.replace(/\(.*/, ''), slope = +(n.title.match(/\(([\d.]+)\)/)?.[1] ?? .01);
  let [fm, fn] = NN_CURVE[name] || ['', null];
  if (name === 'LeakyReLU') { fm = `음수는 ${slope}배`; fn = t => t > 0 ? t : slope * t; }
  let hn;
  if (soft) {
    const x = [1.2, .2, 2.1, -.6, 1.5, .4], e = x.map(Math.exp), sum = e.reduce((a, q) => a + q);
    S.svg(140, b + 18, 250, 84, '여러 값을 합이 1인 비율로 바꾼다', '<path d="M0 62h104M140 78h104" stroke="' + S.t.line + '" stroke-width="1"/>' +
      x.map((q, i) => `<rect x="${i * 18}" y="${nnR(62 - Math.max(0, q) * 24)}" width="13" height="${nnR(Math.abs(q) * 24)}" fill="${nnMix(S.c, NN_PANEL, .5)}"/>`).join('') + e.map((q, i) => `<rect x="${140 + i * 18}" y="${nnR(78 - q / sum * 160)}" width="13" height="${nnR(q / sum * 160)}" fill="${S.c}"/>`).join(''));
    hn = S.note(140, b + 116, 264, '', `값들을 함께 보고 합이 1인 비율로 바꿉니다. 큰 값일수록 비율이 커집니다.${name === 'log_softmax' ? ' 그 비율에 log를 씌워 냅니다.' : ''}`);
  } else {
    if (fn) {
      const pts = Array.from({ length: 81 }, (_, i) => (i - 40) / 10).map(t => [90 + t * 22, 62 - fn(t) * 22]).filter(p => p[1] > -4 && p[1] < 100);
      S.svg(140, b + 14, 180, 100, `${name} 곡선`, `<path d="M0 62h180M90 2v96" stroke="${S.t.line}" stroke-width="1"/><polyline points="${pts.map(p => p.map(nnR).join(',')).join(' ')}" fill="none" stroke="${S.c}" stroke-width="2.5"/>`);
      S.txt(332, b + 30, fm, 'width:84px;white-space:normal');
    }
    hn = S.note(140, b + (fn ? 124 : 18), 264, '', '값마다 따로 이 계산을 지납니다. 유닛끼리 섞이지 않고 개수도 그대로입니다.');
  }
  const y = nnFlow(S, f, b, [{ num: n.w, b: nnBox(soft ? 'eˣ ÷ 합' : 'f(x)', '', 72) }], 62);
  const h = Math.max(y + 50, b + (soft ? 116 : fn ? 124 : 18) + hn + 16);
  S.v(f, y, h - 1, n.w);
  return { w: W, h, split: 120, inX: f, outX: f };
}

function nnOpenDrop(S, n, b) {
  const p = +(n.title.match(/\(([\d.]+)\)/)?.[1] ?? .5), f = 98, gone = new Set(), pct = nnR(p * 100), keep = +(1 - p).toFixed(3);
  for (let i = 0; gone.size < Math.round(30 * p) && i < 400; i++) gone.add((i * 7 + 6 + Math.floor(i / 30)) % 30);
  const y = nnFlow(S, f, b, p >= 1 ? [{ num: n.w, b: nnBox('모두 0으로', '', 140) }] : [{ num: n.w, b: nnBox(`${pct}%를 0으로`, '', 140) }, { num: n.w, b: nnBox(`÷ ${keep}`, '', 92) }], 46);
  S.svg(212, b + 24, 196, 56, `${pct}% 의 값이 0이 된다`, Array.from({ length: 30 }, (_, i) => `<rect x="${i % 10 * 20}" y="${Math.floor(i / 10) * 20}" width="16" height="16" fill="${gone.has(i) ? 'none' : S.c}"${gone.has(i) ? ` stroke="${S.t.mut}" stroke-dasharray="3 2"` : ''}/>`).join(''));
  const hn = S.note(212, b + 98, 196, '', `학습할 때만 값을 무작위로 0으로 바꾸고, 남은 값은 ${keep}로 나눠 크기를 맞춥니다. 추론할 때는 그대로 지나갑니다.`);
  const h = Math.max(y + 46, b + 98 + hn + 16);
  S.v(f, y, h - 1, n.w);
  return { w: 424, h, split: 196, inX: f, outX: f };
}

// 구조 노드(TCN, Transformer) ------------------------------

// 구조가 널리 알려진 망은 블록 하나로 두고, 누르면 속을 편다. 클래스 이름과 속에 든 층으로 알아본다
// convs: 속의 causal convolution [{ k, d, ch, T, block }], attns: 속의 attention 블록들
function nnNetOf(cls, convs, attns) {
  if (/^(TCN|TemporalConv\w*)$/i.test(cls) && convs.length) return 'tcn';
  if (/^Transformer(Encoder|Decoder)?$/.test(cls) && attns.length) return 'transformer';
  return '';
}
const nnSame = list => [...new Set(list)].join('·');
function nnNetInfo(net, g) {
  if (net === 'tcn') {
    const cs = g.convs, blocks = Math.max(...cs.map(c => c.block)) + 1, dil = [];
    for (let b = 0; b < blocks; b++) dil.push(nnSame(cs.filter(c => c.block === b).map(c => c.d)));
    const short = dil.length > 6 ? [...dil.slice(0, 4), '…', dil[dil.length - 1]] : dil;
    return { kind: 'causal', icon: 'tcn', chips: [['blocks', blocks], ['kernel', nnSame(cs.map(c => c.k))], ['channels', nnSame(cs.map(c => c.ch))], ['dilation', short.join('·')]], blocks };
  }
  const a = g.attns, layers = new Set(a.map(x => x.block)).size;
  return { kind: 'attn', icon: 'attn', chips: [['layers', layers], ['heads', nnSame(a.map(x => x.heads))], ['model dim', nnSame(a.map(x => x.dim))]] };
}
// 블록을 하나씩 지날 때마다 마지막 step 의 값에 담기는 input step 수
function nnReach(g, blocks) {
  let n = 1;
  return Array.from({ length: blocks }, (_, b) => {
    const cs = g.convs.filter(c => c.block === b), before = n;
    cs.forEach(c => { n += (c.k - 1) * c.d; });
    return { before, n, cs };
  });
}
function nnNetPicture(net, g, info) {
  if (net !== 'tcn') return `<svg class="pic" role="img" aria-label="attention matrix" viewBox="0 0 50 50" width="50" height="50">${nnHeat(8, 50, 'attn')}</svg>`;
  const T = g.convs[0].T, rows = nnReach(g, info.blocks), show = rows.length > 5 ? [...rows.slice(0, 4), rows[rows.length - 1]] : rows, c = NN_KIND.causal;
  return `<svg class="pic" role="img" aria-label="블록을 지날 때마다 receptive field 가 넓어진다" viewBox="0 0 88 ${show.length * 14 - 8}" width="88" height="${show.length * 14 - 8}">${show.map((r, i) =>
    `<rect y="${i * 14}" width="88" height="6" fill="${nnMix(c, NN_PANEL, .16)}"/><rect x="${nnR(88 - 88 * Math.min(1, r.n / T))}" y="${i * 14}" width="${nnR(88 * Math.min(1, r.n / T))}" height="6" fill="${c}"/>`).join('')}</svg>`;
}
const nnChips = list => `<div class="chips">${list.map(([k, v]) => `<span>${k} <b>${esc(v)}</b></span>`).join('')}</div>`;
function nnNetHead(g, info, opened) {
  return `<div class="nn-nh">${nnIcon(info.icon, 36)}<b>${esc(g.cls)}</b>${g.name.toLowerCase() === g.cls.toLowerCase() || /^\d+$/.test(g.name) ? '' : `<i>${esc(g.name)}</i>`}<span class="pm">${nnFmt(g.params)}</span>${opened ? NN_UP : NN_DOWN}</div>`;
}
// 들어오는 모양과 나가는 모양은 위와 아래 모서리의 표에 적는다
const nnPort = (txt, x, y) => `<span class="nn-port" style="left:${nnR(x)}px;top:${nnR(y)}px">${esc(txt)}</span>`;
const NN_PORT = 22;
function nnNetClosed(g, info, inX, outX) {
  const w = 380, h = 124;
  return { w, h: h + 2 * NN_PORT, html: `<div class="nn-net nk-${info.kind} nt-${info.kind}" style="top:${NN_PORT}px;height:${h}px">${nnNetHead(g, info, false)}<div class="bd">${nnNetPicture(g.net, g, info)}${nnChips(info.chips)}</div></div>` +
    `<div class="nk-${info.kind}">${g.ishape.map((s, i) => nnPort(s, inX(i, w), 0)).join('')}${g.oshape.map((s, i) => nnPort(s, outX(i, w), h + NN_PORT)).join('')}</div>` };
}
// 연 구조 노드의 오른쪽 칸. { html, h }
const NN_SIDE = 360;
function nnNetSide(g, info) {
  const c = NN_KIND[info.kind], t = NN_THEME[info.kind], W = 320, out = [], values = [...info.chips];
  let h = 0;
  if (g.net === 'tcn') {
    const T = g.convs[0].T, p = `${T}번째 step의 값에 담기는 input step입니다. 블록을 지날 때마다 ${info.blocks && g.convs.length > info.blocks ? 'convolution마다 ' : ''}(kernel − 1) × dilation만큼 늘어납니다.`;
    out.push(`<h5>Receptive field</h5><p>${esc(p)}</p>`);
    h += 24 + nnLines(p, W - 4, 13) * 20 + 14;
    const u = 286 / T, gap = u > 5 ? 2 : u > 3 ? 1 : 0, cells = (from, to, fill) => gap ? Array.from({ length: to - from }, (_, i) => `<rect x="${nnR((from + i) * u)}" width="${nnR(u - gap)}" height="12" fill="${fill}"/>`).join('')
      : `<rect x="${nnR(from * u)}" width="${nnR((to - from) * u)}" height="12" fill="${fill}"/>`;
    nnReach(g, info.blocks).forEach((r, i) => {
      const n = Math.min(T, r.n), one = r.cs.length === 1 ? r.cs[0] : null, reads = one ? Array.from({ length: one.k }, (_, j) => T - j * one.d).filter(x => x >= 1).reverse() : [], add = r.n - r.before;
      out.push(`<div class="rf"><div><span>block ${i + 1} · dilation ${nnSame(r.cs.map(x => x.d))}</span><em>${r.before} + ${add} = ${r.n}${r.n > T ? ` (max ${T})` : ''}</em></div><svg width="286" height="12" viewBox="0 0 286 12" aria-hidden="true">${cells(0, T, t.off)}${cells(T - n, T, nnMix(c, NN_PANEL, .42))}${reads.map(x => cells(x - 1, x, c)).join('')}</svg>` +
        (one ? `<small>직접 읽는 step ${reads.join(' · ')}</small>` : '') + '</div>');
      h += 14 + 18 + 20 + (one ? 16 : 0);
    });
  } else {
    const p = 'Attention이 step끼리 값을 섞고, 그다음 Linear 둘이 step마다 따로 계산합니다. 두 계산 모두 들어온 값을 결과에 더하고(skip) LayerNorm을 지납니다. 같은 layer를 거듭 쌓습니다.';
    out.push(`<h5>Layer 하나의 흐름</h5><p>${esc(p)}</p>`);
    h += 24 + nnLines(p, W - 4, 13) * 20;
    values.push(['head dim', nnSame(g.attns.map(x => x.hd))]);
  }
  values.push(['params', nnFmt(g.params)]);
  out.push(`<h5 class="mt">구조를 정하는 값</h5><dl>${values.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`);
  return { html: out.join(''), h: h + 56 + values.length * 24 + 20 };
}

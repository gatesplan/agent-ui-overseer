// 신경망 패널: 모듈 패널 자리에서 [모듈 | 스펙 | 신경망] 으로 바꿔 보는 PyTorch 모델의 도면
// 도면은 프로젝트 에이전트가 기록기(scripts/nn_record.py)로 프로젝트의 nnview/ 에 남긴다. 패널은 읽어서 그리기만 한다. 파일이 바뀌면 서버가 nets 알림을 보내고 다시 그린다
// - 위에서 아래로만 흐른다. 선은 두께가 모두 같고 직각으로만 꺾이며, 넘어가는 유닛 수를 받는 쪽 선 오른쪽에 적는다
// - 마지막 축을 이어 붙이는 자리는 조각마다 칸이 나뉜 concat 막대로, 일부만 쓰는 선은 숫자 뒤의 [a:b] 로 나타낸다
// - 구조가 널리 알려진 망(TCN, Transformer)은 닫힌 블록 하나로 두고 누르면 속과 설명을 편다. 직접 짠 모듈은 이름표 안에 속을 펴 둔다
// - 같은 묶음이 거듭 나오면 한 장만 그리고 ×N 을 붙인다. 묶음마다 다른 값은 1·2·4·8 로 모은다
// - 멀리서 쓰이는 입력은 맨 위에 두지 않고 쓰이는 블록 바로 앞 옆자리에 둔다
// 블록 하나하나의 모양은 nn-blocks.js, 도면을 풀고 놓는 일은 nn-layout.js 에 있다. 셋 다 spec-panel.js 다음, app.js 보다 먼저 읽힌다
'use strict';

// 프로젝트별로 고른 도면, 도면별 보는 상태, 지금 그려 둔 것, 끌기, 마우스가 올라간 블록
const NN = { pick: {}, st: {}, drawn: null, view: null, drag: null, moved: false, hot: null };
// 보는 상태: 접은 묶음, 연 구조 노드, 펼친 기본 블록, 낱장으로 편 반복 묶음, 화면 위치
const nnState = key => (NN.st[key] ||= { shut: new Set(), nets: new Set(), open: new Set(), loose: new Set(), cam: null });

// 도면 받아 오기 ----------------------------------------------------------------

function nnLoad(s) {
  if (s.nets || s._nnLoading) return;
  if (!LIVE) { s.nets = window.MOCK_NN ? { status: 'ok', diagrams: window.MOCK_NN } : { status: 'none' }; return; }
  s._nnLoading = true;
  const id = s.id;
  const done = (nets, recorder) => {
    const t = sessions.find(x => x.id === id);
    if (!t) return;
    Object.assign(t, { nets, _nnLoading: false, nnRecorder: recorder || '' });
    if (id === ui.cur && spView(t) === 'nn') renderModules();
  };
  fetch(`/api/tabs/${id}/nets`).then(r => r.ok ? r.json() : null)
    .then(d => done(d?.nets || { status: 'error', message: '서버가 신경망 도면을 모른다. 패널 서버를 다시 띄운다' }, d?.recorder))
    .catch(() => done({ status: 'error', message: '서버에 닿지 않는다' }));
}
// 서버 알림: 도면이 생기거나 바뀌거나 지워지면 같은 폴더를 연 탭 모두에 적용한다
function onNetsEvent(msg) {
  let hit = false;
  sessions.filter(s => mpNorm(s.cwd) === mpNorm(msg.cwd)).forEach(s => { s.nets = msg.nets; if (s.id === ui.cur) hit = true; });
  if (hit && spView(cur()) === 'nn') renderModules();
}

// 화면 --------------------------------------------------------------------------

const nnKey = (s, d) => `${mpNorm(s.cwd)}|${d.file}`;
const nnPickKey = s => `overseer.nn.${mpNorm(s.cwd)}`;
function nnPicked(s) {
  const list = s.nets?.status === 'ok' ? s.nets.diagrams : [], file = NN.pick[nnPickKey(s)] ?? pref(nnPickKey(s), '');
  return { list, i: Math.max(0, list.findIndex(d => d.file === file)) };
}
// 도면이 없을 때: 남기는 법
const nnGuide = s => `이 프로젝트에는 신경망 도면이 아직 없다.<br>이 탭의 에이전트에게 모델의 도면을 남기라고 하면 여기에 나타난다.${s.nnRecorder ? `<p class="nn-guide">기록기 <code>${esc(s.nnRecorder)}</code><br>남기는 곳 <code>${esc(s.cwd)}\\nnview\\</code></p>` : ''}`;

function renderNets(s, host) {
  nnLoad(s);
  // 탭 알림마다 불린다. 보던 도면이 그대로면 다시 그리지 않는다
  const { list, i } = nnPicked(s), d = list[i], vp = $('#nn-vp');
  if (vp && host.contains(vp) && s.nets && NN.drawn?.tab === s.id && NN.drawn.nets === s.nets && NN.drawn.file === d?.file) return;
  const ok = d?.diagram, empty = !s.nets ? '도면을 불러오는 중' : s.nets.status === 'error' ? esc(s.nets.message) : d ? esc(d.error) : nnGuide(s);
  host.innerHTML = `<section class="sp-pane nn-pane">
    <header class="pane-bar">${spToggleHTML('nn')}<span class="pane-name">신경망 패널</span>
      ${d ? `<div class="nn-pick" id="nn-pick"><button type="button" data-nn-pick title="도면 고르기">${esc(ok ? ok.name : d.file)}${list.length > 1 ? `<small>${i + 1}/${list.length}</small>` : ''}<em>▼</em></button><div class="nn-list" hidden>${list.map((q, j) =>
        `<button type="button" data-nn-file="${esc(q.file)}" class="${j === i ? 'on' : ''}"><b>${esc(q.diagram?.name || q.file)}</b><span>${q.diagram ? nnFmt(q.diagram.params) : '읽지 못함'}</span><small>${esc(q.diagram?.note || q.error || '')}</small></button>`).join('')}</div></div>` : ''}
      <span class="pane-info">${ok ? `${esc(ok.model || '')} · params ${nnFmt(ok.params)}${ok.note ? ' · ' + esc(ok.note) : ''}` : ''}</span>
      ${ok ? `<button type="button" class="bar-btn" data-nn-zoom="out" aria-label="축소">−</button><span class="sp-zoom" id="nn-zoom"></span><button type="button" class="bar-btn" data-nn-zoom="in" aria-label="확대">+</button><button type="button" class="bar-btn" data-nn-zoom="fit" title="도면 전체가 보이게 맞춘다">맞춤</button>` : ''}</header>
    ${ok ? '<div class="sp-legend" id="nn-legend"></div>' : ''}
    <div class="nn-vp" id="nn-vp">${ok ? '<div class="nn-layer" id="nn-layer"></div><div class="nn-tip" id="nn-tip" hidden></div>' : `<div class="empty">${empty}</div>`}</div>
  </section>`;
  NN.drawn = { tab: s.id, nets: s.nets, file: d?.file };
  NN.view = null;
  NN.hot = null;
  if (ok) nnDraw(s);
}

// 놓인 것들을 겹마다 모은다: 테두리(바깥 묶음 먼저), 선, 블록, 숫자
const nnShapeAt = (list, pins) => pins.map(id => list[+id.split('_').pop()] || '');
function nnPaint(lay, ox, oy, out) {
  for (const it of lay.items.values()) {
    const x = ox + it.x, y = oy + it.y;
    out.pos.set(it.key, { x, y });
    if (it.type === 'open') {
      const g = it.g, s = it.sub, yy = y + it.port, at = `left:${nnR(x)}px;top:${nnR(yy)}px;width:${it.bw}px`, key = `data-k="${esc(it.key)}" data-nn-group="${esc(g.path)}"`, stk = g.stack ? ' stack' : '';
      if (it.plain) {
        const t = s.title;
        out.back.push(`<div class="nn-f nt-${s.theme}${stk}" style="${at};height:${it.bh}px"></div>`);
        out.front.push(`<div class="nn-fh nt-${s.theme}" ${key} style="${at}" title="눌러서 접기"><b>${esc(t.b)}</b>${t.i ? `<i>${esc(t.i)}</i>` : ''}<span>${t.p}</span>${nnBadge(g)}</div>`);
      } else {
        const k = s.info ? s.info.kind : 'mod';
        out.back.push(`<div class="nn-card nk-${k} nt-${k}${stk}" style="${at};height:${it.bh}px">${s.side ? `<hr style="left:${s.w}px;top:37px"><aside style="left:${s.w + 20}px">${s.side.html}</aside>` : ''}</div>`);
        out.front.push(`<div class="nn-ch nk-${k} nt-${k}" ${key} style="${at}">${s.info ? nnNetHead(g, s.info, true) : s.head.html(NN_UP)}${nnBadge(g)}</div>`);
        if (s.info) out.front.push(`<div class="nk-${k}">${nnShapeAt(g.ishape, g.inPins).map((q, i) => nnPort(q, x + s.inXs[i], y)).join('')}${nnShapeAt(g.oshape, g.outPins).map((q, i) => nnPort(q, x + s.outXs[i], yy + it.bh)).join('')}</div>`);
      }
      nnPaint(s, x, yy, out);
      continue;
    }
    if (it.n?.type === 'pin') continue;
    const can = it.n && NN_OPENABLE.has(it.n.type), pad = it.pad || 0;
    const what = it.type === 'shut' ? ` data-nn-group="${esc(it.g.path)}"` : can ? ` data-nn-open="${esc(it.key)}"` : '';
    out.front.push(`<div class="nn-at nt-${lay.theme}${it.opened ? ' opened' : what ? ' can' : ''}" data-k="${esc(it.key)}"${what} style="left:${nnR(x + pad)}px;top:${nnR(y)}px;width:${it.bw || it.w - 2 * pad}px;height:${it.bh || it.h}px">${it.html}</div>`);
  }
  for (const w of lay.wires) {
    const pts = w.pts.map(([x, y]) => [x + ox, y + oy]);
    out.wires.push(`<g class="nn-w nt-${lay.theme}" data-s="${esc(w.s)}" data-d="${esc(w.d)}">${nnPath(pts, w.arrow)}</g>`);
  }
  for (const d of lay.dots) out.wires.push(`<circle class="jt nt-${lay.theme}" cx="${nnR(d.x + ox)}" cy="${nnR(d.y + oy)}" r="4"/>`);
  for (const n of lay.nums) out.nums.push(`<span class="nn-num nt-${lay.theme}" style="left:${nnR(n.x + ox)}px;top:${nnR(n.y + oy)}px">${esc(n.text)}</span>`);
}

// 도면을 그린다. anchor 를 주면 그 블록이 화면에서 움직이지 않게 맞춘다
function nnDraw(s, anchor = '') {
  const { list, i } = nnPicked(s), d = list[i], layer = $('#nn-layer'), vp = $('#nn-vp');
  if (!d?.diagram || !layer) return;
  const st = nnState(nnKey(s, d)), before = anchor && NN.view?.pos.get(anchor), out = { back: [], wires: [], front: [], nums: [], pos: new Map() };
  let M, lay;
  try {
    M = nnPrep(d.diagram, st);
    lay = nnLayout(M, nnScopes(M), M.root, st, 'base');
    nnPaint(lay, 0, 0, out);
  } catch (err) {
    console.error(err);
    layer.innerHTML = '';
    vp.insertAdjacentHTML('beforeend', `<div class="empty">이 도면을 그리지 못했다: ${esc(err.message)}</div>`);
    return;
  }
  NN.view = { M, lay, pos: out.pos, st };
  layer.innerHTML = `${out.back.join('')}<svg class="nn-wires" width="${lay.w}" height="${lay.h}">${out.wires.join('')}</svg>${out.front.join('')}${out.nums.join('')}`;
  const kinds = new Set(['io', ...[...M.nodes.values()].map(n => n.type), ...[...M.groups.values()].filter(nnIsCard).map(g => g.net ? nnNetInfo(g.net, g).kind : 'mod')]);
  $('#nn-legend').innerHTML = Object.keys(NN_KIND_NAME).filter(k => kinds.has(k)).map(k => `<span><b style="background:${NN_KIND[k]}"></b>${NN_KIND_NAME[k]}</span>`).join('');
  const after = before && st.cam && out.pos.get(anchor);
  if (after) { st.cam.x += (before.x - after.x) * st.cam.k; st.cam.y += (before.y - after.y) * st.cam.k; }
  // 처음 보는 자리: 폭이 다 보이게, 위에서부터. 글자를 읽을 수 없을 만큼은 줄이지 않는다
  if (!st.cam) { const k = Math.max(.55, Math.min(1, (vp.clientWidth - 48) / lay.w)); st.cam = { k, x: Math.max(24, (vp.clientWidth - lay.w * k) / 2), y: 24 }; }
  nnCam(st);
}

function nnCam(st) {
  const layer = $('#nn-layer'), z = $('#nn-zoom');
  if (layer) layer.style.transform = `translate(${nnR(st.cam.x)}px, ${nnR(st.cam.y)}px) scale(${st.cam.k})`;
  if (z) z.textContent = Math.round(st.cam.k * 100) + '%';
}
function nnZoomAt(st, f, x, y) {
  const k = Math.min(2.5, Math.max(.1, st.cam.k * f));
  st.cam.x = x - (x - st.cam.x) * k / st.cam.k;
  st.cam.y = y - (y - st.cam.y) * k / st.cam.k;
  st.cam.k = k;
  nnCam(st);
}

// 조작 --------------------------------------------------------------------------

document.addEventListener('click', e => {
  const pick = $('#nn-pick'), t = q => e.target.closest(q), s = cur(), v = NN.view;
  if (pick && !t('#nn-pick')) pick.lastElementChild.hidden = true;
  if (!s || !t('.nn-pane')) return;
  if (t('[data-nn-pick]')) { pick.lastElementChild.hidden = !pick.lastElementChild.hidden; return; }
  if (t('[data-nn-file]')) {
    NN.pick[nnPickKey(s)] = t('[data-nn-file]').dataset.nnFile;
    savePref(nnPickKey(s), NN.pick[nnPickKey(s)]);
    pick.lastElementChild.hidden = true;
    renderModules();
    return;
  }
  if (!v) return;
  const z = t('[data-nn-zoom]')?.dataset.nnZoom, vp = $('#nn-vp');
  if (z === 'fit') {
    const k = Math.min(1, (vp.clientWidth - 48) / v.lay.w, (vp.clientHeight - 48) / v.lay.h);
    v.st.cam = { k, x: (vp.clientWidth - v.lay.w * k) / 2, y: 24 };
    nnCam(v.st);
    return;
  }
  if (z) { nnZoomAt(v.st, z === 'in' ? 1.2 : 1 / 1.2, vp.clientWidth / 2, vp.clientHeight / 2); return; }
  if (!t('#nn-layer')) return;
  if (NN.moved) { NN.moved = false; return; }
  const flip = (set, k) => set.has(k) ? set.delete(k) : set.add(k), loose = t('[data-nn-loose]'), group = t('[data-nn-group]'), open = t('[data-nn-open]');
  let key;
  if (loose) { flip(v.st.loose, loose.dataset.nnLoose); key = 'g:' + loose.dataset.nnLoose; }
  else if (group) { const g = v.M.groups.get(group.dataset.nnGroup); flip(g.net ? v.st.nets : v.st.shut, g.path); key = 'g:' + g.path; }
  else if (open) {
    // 펼친 블록은 헤더를 눌러야 닫힌다. 속의 글을 읽다 누른 것으로 닫히지 않게 한다
    key = open.dataset.nnOpen;
    if (v.st.open.has(key) && !t('.nn-hd')) return;
    flip(v.st.open, key);
  } else return;
  nnTip(null);
  nnDraw(s, key);
});

// 빈 곳이든 블록이든 끌면 화면이 움직인다. 손가락 둘이면 확대하고 축소한다
const nnTouch = new Map();
const nnGrab = (id, x, y) => ({ id, x, y, cx: NN.view.st.cam.x, cy: NN.view.st.cam.y });
document.addEventListener('pointerdown', e => {
  if (e.button !== 0 || !NN.view || !e.target.closest('#nn-vp')) return;
  nnTouch.set(e.pointerId, [e.clientX, e.clientY]);
  NN.moved = false;
  NN.drag = nnGrab(e.pointerId, e.clientX, e.clientY);
});
window.addEventListener('pointermove', e => {
  const d = NN.drag, vp = $('#nn-vp');
  if (!NN.view || !d || !vp) return;
  const st = NN.view.st, at = [e.clientX, e.clientY];
  if (nnTouch.size === 2 && nnTouch.has(e.pointerId)) {
    const o = [...nnTouch].find(([id]) => id !== e.pointerId)[1], r = vp.getBoundingClientRect(), gap = q => Math.hypot(q[0] - o[0], q[1] - o[1]) || 1;
    nnZoomAt(st, gap(at) / gap(nnTouch.get(e.pointerId)), (at[0] + o[0]) / 2 - r.left, (at[1] + o[1]) / 2 - r.top);
    nnTouch.set(e.pointerId, at);
    NN.moved = true;
    return;
  }
  if (d.id !== e.pointerId || (!NN.moved && Math.abs(at[0] - d.x) + Math.abs(at[1] - d.y) < 5)) return;
  if (!NN.moved) { NN.moved = true; nnTip(null); vp.classList.add('grabbing'); }
  nnTouch.set(e.pointerId, at);
  st.cam.x = d.cx + at[0] - d.x;
  st.cam.y = d.cy + at[1] - d.y;
  nnCam(st);
});
for (const ev of ['pointerup', 'pointercancel']) window.addEventListener(ev, e => {
  nnTouch.delete(e.pointerId);
  if (!NN.drag) return;
  // 두 손가락 가운데 하나를 떼면 남은 손가락으로 이어서 끈다
  const [rest] = nnTouch;
  NN.drag = rest && NN.view ? nnGrab(rest[0], ...rest[1]) : null;
  if (!NN.drag) $('#nn-vp')?.classList.remove('grabbing');
});
document.getElementById('modhost').addEventListener('wheel', e => {
  const vp = e.target.closest('#nn-vp');
  if (!vp || !NN.view) return;
  e.preventDefault();
  const r = vp.getBoundingClientRect(), st = NN.view.st;
  if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) { st.cam.x -= e.deltaX; nnCam(st); return; }
  if (e.deltaY) nnZoomAt(st, e.deltaY < 0 ? 1.1 : 1 / 1.1, e.clientX - r.left, e.clientY - r.top);
}, { passive: false });

// 마우스를 올리면 드나드는 선을 밝히고, 도면 속 이름과 모양, 파라미터 수를 띄운다
function nnTip(el, e) {
  const tip = $('#nn-tip');
  if (el !== NN.hot) {
    NN.hot = el;
    document.querySelectorAll('.nn-w.hot').forEach(x => x.classList.remove('hot'));
    if (tip) tip.hidden = true;
    const key = el?.dataset.k, M = NN.view?.M, n = key && M?.nodes.get(key), g = key && !n && M?.groups.get(key.slice(2));
    if (!tip || (!n && !g)) return;
    document.querySelectorAll('.nn-w').forEach(x => { if (x.dataset.s === key || x.dataset.d === key) x.classList.add('hot'); });
    const ins = n ? n.type === 'cat' ? n.segs.map(q => q.w) : n.ins.map(p => p.shape) : g.ishape, outs = n ? n.outs.map(p => p.shape) : g.oshape, path = (n || g).path, params = (n || g).params;
    const rows = [path && ['이름', path], n?.type !== 'in' && n?.type !== 'out' && ['모양', `${ins.join(', ')} → ${outs.join(', ')}`], params && ['params', nnFmt(params)], n?.eq && ['식', n.eq]].filter(Boolean);
    if (!rows.length) return;
    tip.innerHTML = `<b>${esc(n ? n.title : g.cls)}</b><dl>${rows.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`;
    tip.hidden = false;
  }
  if (!tip || tip.hidden || !e) return;
  const r = $('#nn-vp').getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
  tip.style.left = `${Math.max(4, x + 16 + tip.offsetWidth > r.width ? x - tip.offsetWidth - 12 : x + 16)}px`;
  tip.style.top = `${Math.max(4, y + 16 + tip.offsetHeight > r.height ? y - tip.offsetHeight - 12 : y + 16)}px`;
}
document.addEventListener('pointermove', e => {
  if (e.pointerType !== 'mouse' || !NN.view || NN.drag) return;
  const el = e.target.closest?.('#nn-layer [data-k]') || null;
  if (el || NN.hot) nnTip(el, e);
});

// 글꼴이 늦게 오면 블록 폭이 달라지니 다시 잰다
document.fonts?.addEventListener('loadingdone', () => { const s = !ui.page && NN.view && cur(); if (s && spView(s) === 'nn') nnDraw(s); });

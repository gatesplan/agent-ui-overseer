// 신경망 도면을 블록과 연결로 풀고(nnPrep), 자리를 정하고 선을 긋는다(nnLayout). 화면에는 손대지 않는다
// 기록의 유닛 조각 연결을 블록 사이의 선으로 바꾸고, 여러 조각이 모이는 자리에 concat 막대를 두고, 거듭 나오는 묶음을 한 장으로 모은다
'use strict';

// 도면을 블록으로 풀기 ------------------------------------------------------------

// 묶음마다 다른 글을 한 줄로 모은다: '앞 2', '앞 4' → '앞 2·4'
function nnMerge(list) {
  list = list.map(String);
  if (list.every(s => s === list[0])) return list[0];
  let p = 0;
  while (list.every(s => s[p] !== undefined && s[p] === list[0][p])) p++;
  p = list[0].lastIndexOf(' ', p - 1) + 1;
  const tail = list.map(s => s.slice(p)), short = tail.length > 6 ? [...tail.slice(0, 4), '…', tail[tail.length - 1]] : tail;
  return list[0].slice(0, p) + short.join('·');
}
const nnGroupName = g => /^\d*$/.test(g.name) ? g.path.split('.').slice(-2).join('.') || g.cls : g.name;

// D: 기록 하나, st: 보는 상태(낱장으로 편 반복 묶음만 본다). 블록의 포트(선이 닿는 자리)는 기록의 몇째 입력, 몇째 출력인지다
function nnPrep(D, st) {
  const nodes = new Map(), groups = new Map(), raw = new Map(D.nodes.map(n => [n.id, n]));
  for (const [path, g] of Object.entries(D.groups)) groups.set(path, { ...g, path, items: [], kids: [], convs: [], attns: [],
    ishape: (raw.get(g.gin)?.ins || []).map(p => p.shape), oshape: (raw.get(g.gout)?.outs || []).map(p => p.shape) });
  const ends = new Map();   // 묶음의 입력과 출력: '원래 노드.포트' → 새 블록
  for (const n of D.nodes) {
    if (n.type !== 'gin' && n.type !== 'gout') { nodes.set('n' + n.id, { ...n, id: 'n' + n.id, t: n.id, w: n.outs[0]?.w ?? 1, shape: n.outs.map(p => p.shape).join(', ') }); continue; }
    // 도면의 입력과 출력은 값마다 블록 하나, 묶음의 입력과 출력은 테두리를 지나는 자리(pin)
    const inn = n.type === 'gin', root = n.scope === D.root;
    n.ins.forEach((p, k) => {
      const id = `${root ? inn ? 'i' : 'o' : 'p'}${n.id}_${k}`, name = p.name || (inn ? '입력' : '');
      nodes.set(id, { id, scope: n.scope, t: n.id + k * .01, type: root ? (inn ? 'in' : 'out') : 'pin', side: inn ? 'in' : 'out', port: k, w: p.w, shape: p.shape, ins: [p], outs: [p], name,
        title: inn ? name : n.ins.length > 1 ? `출력 ${name}` : '출력' });
      ends.set(`${n.id}.${k}`, id);
    });
  }
  // 받는 포트마다: 조각이 하나면 그대로 잇고, 여럿이면 concat 막대를 둔다
  const into = new Map();
  for (const e of D.edges) {
    const s = ends.get(`${e.s}.${e.sg}`), d = ends.get(`${e.d}.${e.dg}`), q = { ...e, s: s || 'n' + e.s, sp: s ? 0 : e.sg, d: d || 'n' + e.d, dp: d ? 0 : e.dg }, k = q.d + '_' + q.dp;
    (into.get(k) || into.set(k, []).get(k)).push(q);
  }
  let edges = [];
  const link = (p, d, dp) => {
    const outs = nodes.get(p.s).outs, port = outs[p.sp] || outs[0];
    edges.push({ s: p.s, sp: p.sp, d, dp, w: p.s1 - p.s0, port: outs.length > 1 ? port.name : '', cut: p.s0 === 0 && p.s1 === port.w ? '' : p.s1 - p.s0 === 1 ? `[${p.s0}]` : `[${p.s0}:${p.s1}]` });
  };
  for (const [k, list] of into) {
    list.sort((a, b) => a.d0 - b.d0);
    const pieces = [];
    for (const p of list) {
      const q = pieces[pieces.length - 1];
      if (q && q.s === p.s && q.sp === p.sp && q.s1 === p.s0 && q.d1 === p.d0) { q.s1 = p.s1; q.d1 = p.d1; } else pieces.push({ ...p });
    }
    const dest = nodes.get(list[0].d), dp = list[0].dp;
    if (pieces.length === 1) { link(pieces[0], dest.id, dp); continue; }
    const w = pieces.reduce((a, p) => a + p.s1 - p.s0, 0), id = 'c' + k, shape = dest.ins[dp]?.shape || String(w);
    nodes.set(id, { id, type: 'cat', title: 'concat', scope: dest.type === 'pin' && dest.side === 'in' ? groups.get(dest.scope).parent : dest.scope, t: dest.t - .005, w, shape, ins: [], outs: [{ name: '', w, shape }], segs: [] });
    pieces.forEach((p, i) => link(p, id, i));
    edges.push({ s: id, sp: 0, d: dest.id, dp, w, port: '', cut: '' });
  }
  // 쓰지 않는 값이 지나는 자리는 지운다
  for (let again = true; again;) {
    const has = new Set(edges.map(e => e.s)), got = new Set(edges.map(e => e.d)), idle = [...nodes.values()].filter(n => n.type === 'pin' && (!has.has(n.id) || !got.has(n.id))).map(n => n.id);
    idle.forEach(id => nodes.delete(id));
    edges = edges.filter(e => !idle.includes(e.s) && !idle.includes(e.d));
    again = idle.length > 0;
  }
  // concat 칸마다 어디서 왔는지: 묶음에서 왔으면 묶음 이름, 입력이면 입력 이름, 모양만 바꾸는 연산이면 그 앞을 따라간다
  const origin = (id, hop = 0) => {
    const n = nodes.get(id);
    if (n.type === 'pin' && n.side === 'out') return nnGroupName(groups.get(n.scope));
    if (n.type === 'in' || n.type === 'pin') return n.name;
    const ins = edges.filter(e => e.d === id);
    if (['shape', 'op', 'act', 'norm', 'drop'].includes(n.type) && ins.length === 1 && hop < 5) return origin(ins[0].s, hop + 1);
    return n.type === 'cat' || n.type === 'calc' ? '' : n.title;
  };
  for (const c of nodes.values()) if (c.type === 'cat') c.segs = edges.filter(e => e.d === c.id).sort((a, b) => a.dp - b.dp).map(e => ({ w: e.w, name: origin(e.s) }));

  for (const n of nodes.values()) groups.get(n.scope).items.push(n.id);
  for (const g of groups.values()) if (g.parent !== null) groups.get(g.parent).kids.push(g.path);
  const tOf = g => (g.t = Math.min(Infinity, ...g.items.map(id => nodes.get(id).t), ...g.kids.map(k => tOf(groups.get(k)))));
  tOf(groups.get(D.root));
  for (const g of groups.values()) { g.items.sort((a, b) => nodes.get(a).t - nodes.get(b).t); g.kids.sort((a, b) => groups.get(a).t - groups.get(b).t); }
  const M = { root: D.root, nodes, groups, edges };
  nnFindNets(M);
  nnStack(M, st);
  const push = (n, key, p) => { const a = (n[key] ||= []); if (!a.includes(p)) a.push(p); };
  for (const e of M.edges) { push(nodes.get(e.s), 'outPorts', e.sp); push(nodes.get(e.d), 'inPorts', e.dp); }
  for (const n of nodes.values()) { n.inPorts?.sort((a, b) => a - b); n.outPorts?.sort((a, b) => a - b); }
  for (const g of groups.values()) for (const side of ['in', 'out']) g[side + 'Pins'] = g.items.map(id => nodes.get(id)).filter(n => n.type === 'pin' && n.side === side).sort((a, b) => a.port - b.port).map(n => n.id);
  return M;
}

// 구조가 널리 알려진 망을 찾아 속의 값(거듭 쌓은 블록마다 kernel, dilation, heads …)을 모은다. 반복 묶음을 모으기 전에 부른다
function nnFindNets({ root, nodes, groups }) {
  const walk = p => groups.get(p).items.concat(groups.get(p).kids.flatMap(walk));
  for (const g of groups.values()) {
    if (g.path === root) continue;
    const all = walk(g.path).map(id => nodes.get(id)), val = (n, k) => n.cells.find(c => c[0] === k)[1];
    // 층마다 몇째 블록에 들었는지. 묶음 길이 처음 갈라지는 자리가 블록이다
    const number = list => {
      const chains = list.map(n => { const out = []; for (let s = n.scope; s !== g.path; s = groups.get(s).parent) out.unshift(s); return out; }), seen = [];
      let d = 0;
      while (list.length > 1 && chains.every(c => c[d] !== undefined && c[d] === chains[0][d])) d++;
      return chains.map((c, i) => { const key = c[d] ?? 'n' + i; if (!seen.includes(key)) seen.push(key); return seen.indexOf(key); });
    };
    const cv = all.filter(n => n.type === 'causal'), at = all.filter(n => n.type === 'attn'), cb = number(cv), ab = number(at);
    g.convs = cv.map((n, i) => ({ k: +val(n, 'kernel'), d: +val(n, 'dilation'), ch: n.dout, T: n.size[0][0], block: cb[i] }));
    g.attns = at.map((n, i) => ({ heads: val(n, 'heads'), hd: val(n, 'head dim'), dim: n.dout, block: ab[i] }));
    g.net = nnNetOf(g.cls, g.convs, g.attns);
  }
}

// 같은 묶음이 거듭 나오면(이어서든 나란히든) 첫 장만 남기고 나머지의 연결을 첫 장으로 옮긴다
function nnStack(M, st) {
  const { nodes, groups } = M;
  const flatN = p => { const g = groups.get(p); return [...g.items, ...g.kids.flatMap(flatN)]; }, flatG = p => [p, ...groups.get(p).kids.flatMap(flatG)];
  const nsig = id => { const n = nodes.get(id); return [n.type, n.title, n.din, n.dout, n.side, n.type === 'pin' ? n.w : '', n.a, n.b].join(':'); };
  const sig = p => { const g = groups.get(p); return `${g.cls}{${g.items.map(nsig)}|${g.kids.map(sig)}}`; };
  const queue = [M.root];
  while (queue.length) {
    const P = groups.get(queue.shift()), kids = P.kids, used = new Set(), stacks = [], of = new Map(), X = new Map();
    if (kids.length > 1) {
      const sigs = new Map(kids.map(k => [k, sig(k)]));
      for (const k of kids) { X.set(k, { ins: [], outs: [] }); flatN(k).forEach(id => of.set(id, k)); }
      for (const e of M.edges) { const a = of.get(e.s), b = of.get(e.d); if (a === b) continue; if (a) X.get(a).outs.push(e); if (b) X.get(b).ins.push(e); }
      // 이어서 거듭: 앞 장의 출력이 모두 다음 장으로 가고, 다음 장의 입력이 모두 앞 장에서 온다
      for (const a of kids) {
        if (used.has(a)) continue;
        const run = [a];
        for (let at = a; ;) {
          const outs = X.get(at).outs, nxt = outs.length && of.get(outs[0].d);
          if (!nxt || used.has(nxt) || run.includes(nxt) || sigs.get(nxt) !== sigs.get(a) || !outs.every(e => of.get(e.d) === nxt) || !X.get(nxt).ins.every(e => of.get(e.s) === at)) break;
          run.push(nxt);
          at = nxt;
        }
        if (run.length > 1) { run.forEach(k => used.add(k)); stacks.push({ chain: true, run }); }
      }
      // 나란히 거듭: 같은 곳에서 받아 같은 곳으로 보낸다
      const same = new Map();
      for (const k of kids) {
        if (used.has(k)) continue;
        const x = X.get(k), key = sigs.get(k) + '#' + x.ins.map(e => `${e.s}.${e.sp}${e.cut}`).sort() + '>' + [...new Set(x.outs.map(e => e.d))].sort();
        (same.get(key) || same.set(key, []).get(key)).push(k);
      }
      for (const run of same.values()) if (run.length > 1) stacks.push({ chain: false, run });
    }
    for (const { chain, run } of stacks) {
      const rep = run[0], g = groups.get(rep);
      if (st.loose.has(rep)) { g.looseOf = run.length; continue; }
      const base = flatN(rep), alias = new Map(), member = new Map(base.map(id => [id, 0])), twins = base.map(id => [nodes.get(id)]);
      run.slice(1).forEach((m, mi) => flatN(m).forEach((id, i) => { alias.set(id, base[i]); member.set(id, mi + 1); twins[i].push(nodes.get(id)); }));
      // 지우는 장의 안쪽 연결과 장 사이 연결은 버린다
      M.edges = M.edges.filter(e => { const a = member.get(e.s) ?? -1, b = member.get(e.d) ?? -1; return !(a > 0 && a === b) && !(chain && a >= 0 && b >= 0 && a !== b); })
        .map(e => ({ ...e, s: alias.get(e.s) ?? e.s, d: alias.get(e.d) ?? e.d }));
      for (const list of twins) {
        const n = list[0];
        n.rep = (n.rep || 1) * run.length;
        if (!n.cells) continue;
        n.cells0 ||= n.cells;
        n.cells = n.cells.map((c, j) => [c[0], nnMerge(list.map(x => x.cells[j]?.[1] ?? '')), Math.min(...list.map(x => x.cells[j]?.[2] ?? 0))]);
      }
      for (const m of run.slice(1)) { flatN(m).forEach(id => nodes.delete(id)); flatG(m).forEach(p => groups.delete(p)); }
      P.kids = P.kids.filter(k => groups.has(k));
      g.stack = { n: run.length, chain };
    }
    queue.push(...P.kids);
  }
  const seen = new Map();
  for (const e of M.edges) { const k = [e.s, e.sp, e.d, e.dp].join('>'), v = seen.get(k); if (!v) seen.set(k, e); else if (v.cut !== e.cut) v.cut = ''; }
  M.edges = [...seen.values()];
}

// 묶음의 모양 ---------------------------------------------------------------------

const NN_GAP = 26, NN_STK = 10, NN_TRACK = 13;
// 테두리 대신 헤더가 있는 카드로 그리는 묶음: 구조 노드와 커스텀 모듈. 들어오는 선은 카드 위에서 끊고 속은 카드 색으로 잇는다
const nnIsCard = g => !!(g.net || g.own);
// 접혀 있는지. 구조 노드는 눌러서 연 것만 속을 보인다
const nnShut = (g, st) => g.net ? !st.nets.has(g.path) : st.shut.has(g.path);
const nnModOf = g => nnModHead(g.cls, g.desc, `${g.ishape.join(', ')} → ${g.oshape.join(', ')}`);
// 묶음의 제목: 번호뿐인 이름은 클래스 이름을 앞세운다
function nnFrameTitle(g) {
  const num = /^\d*$/.test(g.name), b = num ? g.cls : g.name, i = num ? (g.stack || !g.name ? '' : '#' + g.name) : g.cls === g.name ? '' : g.cls, p = nnFmt(g.params);
  return { b, i, p, w: nnTw(b, 13, 600, 'display') + b.length + (i ? nnTw(i, 12) + 8 : 0), pw: nnTw(p, 12) + (g.stack || g.looseOf ? 24 : 0) };
}
const nnBadge = g => g.stack ? `<button type="button" class="nn-n" data-nn-loose="${esc(g.path)}" title="같은 묶음이 ${g.stack.chain ? '이어서' : '나란히'} ${g.stack.n}번 나온다. 누르면 하나씩 편다">×${g.stack.n}</button>`
  : g.looseOf ? `<button type="button" class="nn-n off" data-nn-loose="${esc(g.path)}" title="한 장으로 다시 묶는다">×${g.looseOf} 묶기</button>` : '';

// 접힌 묶음. 구조 노드는 전용 블록, 나머지는 이름만 남은 블록 하나
function nnClosedGroup(g) {
  const stk = g.stack ? NN_STK : 0, inn = (i, w) => nnSpread(w, g.inPins.length, i ?? 0), out = (i, w) => nnSpread(w, g.outPins.length, i ?? 0);
  let b;
  if (g.net) b = nnNetClosed({ ...g, ishape: nnShapeAt(g.ishape, g.inPins), oshape: nnShapeAt(g.oshape, g.outPins) }, nnNetInfo(g.net, g), inn, out);
  else if (g.own) {
    const m = nnModOf(g);
    b = { w: Math.max(m.w + 28, 40 + (g.inPins.length - 1) * 64), h: m.h, html: `<div class="nn-b nk-mod nt-mod${stk ? ' stack' : ''}">${m.html(NN_DOWN)}</div>` };
  } else {
    const t = nnFrameTitle(g);
    b = { w: Math.max(116, nnTw(t.b, 15, 600, 'body') + (t.i ? nnTw(t.i, 12) + 8 : 0) + nnTw(t.p, 12) + 62), h: 40,
      html: `<div class="nn-g nt-base${stk ? ' stack' : ''}"><svg aria-hidden="true" viewBox="0 0 10 10"><path d="M2 1l6 4-6 4z"/></svg><b>${esc(t.b)}</b>${t.i ? `<i>${esc(t.i)}</i>` : ''}<span>${t.p}</span></div>` };
  }
  return { type: 'shut', g, w: b.w + stk, h: b.h + stk, bw: b.w, bh: b.h, html: b.html + nnBadge(g), inX: i => inn(i, b.w), outX: i => out(i, b.w), tail: stk };
}
// 펼친 묶음. 속을 먼저 놓아 크기를 얻는다
function nnOpenGroup(M, by, g, st, theme) {
  const sub = nnLayout(M, by, g.path, st, theme), stk = g.stack ? NN_STK : 0, port = g.net ? NN_PORT : 0, w = sub.w + (sub.side ? NN_SIDE : 0), at = xs => i => xs[i ?? -1] ?? sub.w / 2;
  return { type: 'open', g, sub, plain: !nnIsCard(g), headH: sub.headH, w: w + stk, h: sub.h + stk + 2 * port, bw: w, bh: sub.h, port, tail: stk, inX: at(sub.inXs), outX: at(sub.outXs) };
}

// 배치 --------------------------------------------------------------------------

// 연결마다 어느 묶음 안에 그릴지 정한다: { a, ap, b, bp, e }. 묶음에 드나드는 선은 테두리에서 안과 밖으로 나뉜다
function nnScopes(M) {
  const by = new Map(), parent = s => M.groups.get(s).parent;
  for (const e of M.edges) {
    const s = M.nodes.get(e.s), d = M.nodes.get(e.d);
    let A = s.type === 'pin' && s.side === 'out' ? [parent(s.scope), 'g:' + s.scope, M.groups.get(s.scope).outPins.indexOf(s.id)] : [s.scope, s.id, e.sp];
    let B = d.type === 'pin' && d.side === 'in' ? [parent(d.scope), 'g:' + d.scope, M.groups.get(d.scope).inPins.indexOf(d.id)] : [d.scope, d.id, e.dp];
    // 인자로 넘기지 않고 건너 쓴 값은 두 블록을 함께 담은 묶음까지 올려 잇는다
    if (A[0] !== B[0]) {
      const up = X => { const out = [X]; for (let p = X[0]; parent(p) !== null; p = parent(p)) out.push([parent(p), 'g:' + p, null]); return out; };
      const b = up(B), hit = up(A).find(x => b.some(y => y[0] === x[0]));
      A = hit;
      B = b.find(y => y[0] === hit[0]);
      if (A[1] === B[1]) continue;
    }
    (by.get(A[0]) || by.set(A[0], []).get(A[0])).push({ a: A[1], ap: A[2], b: B[1], bp: B[2], e });
  }
  return by;
}

// 묶음 하나의 안을 놓는다. 자리는 이 묶음의 왼쪽 위에서 잰다
// 돌려주는 것: 폭과 높이, 놓인 것들, 선, 갈림점, 숫자, 테두리에서 선이 드나드는 x(inXs, outXs), 헤더
function nnLayout(M, by, gp, st, theme) {
  const g = M.groups.get(gp), root = gp === M.root, card = !root && nnIsCard(g), items = new Map(), info = !root && g.net ? nnNetInfo(g.net, g) : null;
  if (!root) theme = info ? info.kind : g.own ? 'mod' : theme;
  const E = (by.get(gp) || []).filter(x => x.a !== x.b);
  // 선마다 적을 글. 테두리만 지나는 선에는 적지 않는다. 안에서 받는 블록 앞에 적힌다
  for (const x of E) {
    const src = M.nodes.get(x.e.s), n = M.nodes.get(x.b), kg = !n && M.groups.get(x.b.slice(2)), named = card && x.a === src.id && src.type === 'pin' && g.inPins.length > 1;
    x.through = kg ? !nnIsCard(kg) && !nnShut(kg, st) : n.type === 'pin' && !card;
    x.text = x.through && !x.e.cut ? '' : [named ? src.name : x.e.port, x.e.w, x.e.cut].filter(q => q !== '' && q != null).join(' ');
    x.tw = x.text ? nnTw(x.text, 12, 600) : 0;
  }
  for (const id of g.items) {
    const n = M.nodes.get(id);
    // 셈 동그라미에 둘이 들어오면 하나는 위로, 다른 하나는 옆으로 잇는다
    const ins = E.filter(x => x.b === id), pair = n.type === 'calc' && ins.length === 2;
    items.set(id, { key: id, type: 'node', n, t: n.t, pair, ...nnShape(n, st.open.has(id), Math.max(0, ...ins.map(x => x.tw)), pair) });
  }
  for (const k of g.kids) {
    const kg = M.groups.get(k), key = 'g:' + k;
    items.set(key, { key, t: kg.t, ...(nnShut(kg, st) ? nnClosedGroup(kg) : nnOpenGroup(M, by, kg, st, theme)) });
  }
  const L = E.filter(x => items.has(x.a) && items.has(x.b)).map(x => ({ ...x, net: x.a + '|' + x.ap })), pre = new Map(), suc = new Map();
  for (const k of items.keys()) { pre.set(k, []); suc.set(k, []); }
  for (const x of L) { pre.get(x.b).push(x); suc.get(x.a).push(x); }
  const isPin = (it, side) => it.n?.type === 'pin' && it.n.side === side;

  // 줄 번호: 앞선 줄 + 1
  const rank = new Map(), busy = new Set(), floor = [...items.values()].some(it => isPin(it, 'in')) ? 1 : 0;
  const rankOf = k => {
    if (rank.has(k)) return rank.get(k);
    if (busy.has(k)) return 0;
    busy.add(k);
    const r = isPin(items.get(k), 'in') ? 0 : Math.max(floor, ...pre.get(k).map(x => rankOf(x.a) + 1));
    rank.set(k, r);
    return r;
  };
  for (const k of items.keys()) rankOf(k);
  // 한 곳에서만 쓰이는 입력과 그 뒤의 블록은 쓰이는 블록 바로 앞으로 내린다
  const alone = new Map(), aloneOf = k => {
    if (!alone.has(k)) { alone.set(k, false); alone.set(k, items.get(k).n?.type !== 'pin' && pre.get(k).every(x => suc.get(x.a).length === 1 && aloneOf(x.a))); }
    return alone.get(k);
  };
  for (const k of [...items.keys()].sort((a, b) => rank.get(b) - rank.get(a))) if (aloneOf(k) && suc.get(k).length) rank.set(k, Math.min(...suc.get(k).map(x => rank.get(x.b))) - 1);
  const last = Math.max(0, ...[...items.values()].filter(it => !isPin(it, 'out')).map(it => rank.get(it.key)));
  for (const it of items.values()) if (isPin(it, 'out')) rank.set(it.key, last + 1);
  const used = [...new Set(rank.values())].sort((a, b) => a - b), R = used.length, rows = used.map(() => []);
  for (const it of items.values()) { it.r = used.indexOf(rank.get(it.key)); rows[it.r].push(it); }
  const headRow = k => Math.min(items.get(k).r, ...pre.get(k).map(x => headRow(x.a)));
  for (const it of items.values()) it.late = aloneOf(it.key) && headRow(it.key) > 0;

  // 옆으로 들어갈 선을 고른다. 빼기와 나누기는 첫째 값이 위, 더하기와 곱하기는 가까운 쪽이 위
  for (const it of items.values()) if (it.pair) {
    const [p, q] = pre.get(it.key).sort((x, y) => x.bp - y.bp);
    ('+×'.includes(it.n.title) && items.get(q.a).r > items.get(p.a).r ? p : q).side = true;
  }
  for (const x of L) x.long = items.get(x.b).r - items.get(x.a).r > 1;

  // 가로 자리: 앞줄에 곧게 맞추고 겹치면 민다. 내려온 입력은 빈 자리로 간다
  const X = new Map(), outC = x => X.get(x.a) + items.get(x.a).outX(x.ap), inC = x => X.get(x.b) + items.get(x.b).inX(x.bp);
  const mean = list => list.length ? list.reduce((a, b) => a + b, 0) / list.length : null;
  const settle = (list, want) => {
    list.forEach(it => { it.want = want(it); });
    list.sort((p, q) => (p.want === null) - (q.want === null) || Math.round((p.want ?? 0) + p.w / 2) - Math.round((q.want ?? 0) + q.w / 2) || p.t - q.t);
    let end = null, dev = 0, nd = 0;
    for (const it of list) {
      const at = end === null ? null : end + (it.n?.type === 'pin' ? 76 : NN_GAP);
      it.tmp = it.want === null ? at ?? 0 : at === null ? it.want : Math.max(it.want, at);
      end = it.tmp + it.w;
      if (it.want !== null) { dev += it.tmp - it.want; nd++; }
    }
    for (const it of list) X.set(it.key, it.tmp - (nd ? dev / nd : 0));
  };
  for (const row of rows) settle(row.filter(it => !it.late), it => {
    const ins = pre.get(it.key).filter(x => !x.side && X.has(x.a)), near = ins.filter(x => !x.long);
    return mean((near.length ? near : ins).map(x => outC(x) - it.inX(x.bp)));
  });
  // 맨 윗줄이 여럿이면 아랫줄에 맞춰 다시 놓는다
  const first = rows[0]?.filter(it => !it.late) || [];
  if (first.length > 1) settle(first, it => mean(suc.get(it.key).filter(x => !x.long && X.has(x.b)).map(x => inC(x) - it.outX(x.ap) + (x.side ? 90 : 0))));
  const occ = rows.map(row => row.filter(it => X.has(it.key)).map(it => [X.get(it.key), X.get(it.key) + it.w])), free = (r, lo, hi) => occ[r].every(([a, b]) => hi <= a || lo >= b);
  for (let r = R - 1; r >= 0; r--) for (const it of rows[r].filter(q => q.late).sort((p, q) => p.t - q.t)) {
    const want = mean(suc.get(it.key).filter(x => X.has(x.b)).map(x => inC(x) - it.outX(x.ap))) ?? 0;
    const cand = [want, ...occ[r].flatMap(([a, b]) => [b + NN_GAP, a - NN_GAP - it.w])].filter(c => free(r, c - NN_GAP + 1, c + it.w + NN_GAP - 1));
    const x = cand.sort((p, q) => Math.abs(p - want) - Math.abs(q - want) || q - p)[0] ?? want;
    X.set(it.key, x);
    occ[r].push([x, x + it.w]);
  }
  // 줄을 건너뛰는 선은 사이 줄의 블록을 피해 곧은 세로 길 하나로 지나간다. 한 출력에서 나온 선은 길을 함께 쓴다
  const lanes = new Map();
  for (const x of L.filter(q => q.long).sort((p, q) => items.get(q.b).r - items.get(q.a).r - items.get(p.b).r + items.get(p.a).r)) {
    const r1 = items.get(x.a).r + 1, r2 = items.get(x.b).r - 1, sx = outC(x), dx = inC(x), right = x.side ? 16 + x.tw : 14;
    const same = lanes.get(x.net)?.find(l => l.r1 <= r1 && l.r2 >= r2);
    if (same) { x.lane = same.x; continue; }
    const cand = [sx, dx];
    for (let r = r1; r <= r2; r++) for (const [a, b] of occ[r]) cand.push(a - right, b + 14);
    const ok = c => { for (let r = r1; r <= r2; r++) if (!free(r, c - 13, c + right - 1)) return false; return true; };
    const cost = c => Math.abs(c - sx) + .6 * Math.abs(c - dx) + (c > sx + 1 ? 1 : 0);
    x.lane = cand.filter(ok).sort((p, q) => cost(p) - cost(q))[0] ?? sx;
    for (let r = r1; r <= r2; r++) occ[r].push([x.lane - 4, x.lane + (x.side ? x.tw + 12 : 4)]);
    (lanes.get(x.net) || lanes.set(x.net, []).get(x.net)).push({ x: x.lane, r1, r2 });
  }
  // 옆으로 들어가는 선이 내려올 자리: 온 길 그대로, 다른 블록에 막히면 동그라미 바로 옆
  for (const x of L) if (x.side) {
    const it = items.get(x.b), from = x.long ? x.lane : outC(x), c = inC(x), left = from <= c, lo = X.get(it.key), far = left ? from <= lo + 12 : from >= lo + it.w - 12;
    const clear = rows[it.r].every(o => o === it || (left ? X.get(o.key) + o.w < from - 8 || X.get(o.key) > lo : X.get(o.key) > from + 8 || X.get(o.key) < lo));
    x.sideX = far && clear ? from : left ? lo + 8 : lo + it.w - 8;
    x.end = left ? c - 15 : c + 15;
  }

  // 줄 사이: 가로로 가는 선마다 길을 나누고, 그만큼 사이를 벌린다
  const buses = rows.map(() => []), bus = (r, net, x1, x2) => {
    if (Math.abs(x1 - x2) < 1) return null;
    let b = buses[r].find(q => q.net === net && Math.abs(q.x1 - x1) < 1);
    if (!b) buses[r].push(b = { net, x1, xs: [] });
    b.xs.push(x2);
    return b;
  };
  for (const x of L) {
    const a = items.get(x.a).r, b = items.get(x.b).r, sx = outC(x), dx = x.side ? x.sideX : inC(x);
    x.turns = x.long ? [[a, bus(a, x.net, sx, x.lane), x.lane], [b - 1, bus(b - 1, x.net, x.lane, dx), dx]] : [[a, bus(a, x.net, sx, dx), dx]];
  }
  for (const list of buses) {
    for (const b of list) { b.lo = Math.min(b.x1, ...b.xs) - 8; b.hi = Math.max(b.x1, ...b.xs) + 8; }
    // q 가 내려오는 자리로 p 가 빠져나가면 q 가 위에 있어야 세로선이 겹치지 않는다
    const over = p => list.filter(q => q !== p && p.xs.some(x => Math.abs(x - q.x1) < 8));
    const depth = (p, seen) => seen.includes(p) ? 0 : Math.max(0, ...over(p).map(q => depth(q, [...seen, p]) + 1));
    for (const b of list) b.depth = depth(b, []);
    list.sort((p, q) => p.depth - q.depth || p.x1 - q.x1);
    for (const b of list) {
      let k = Math.max(0, ...over(b).filter(q => q.k !== undefined).map(q => q.k + 1));
      while (list.some(q => q.k === k && q.lo < b.hi && b.lo < q.hi)) k++;
      b.k = k;
    }
  }
  const top = [], bot = [], tracks = buses.map(list => Math.max(0, ...list.map(b => b.k + 1))), H = rows.map(row => Math.max(0, ...row.map(it => it.h)));
  let y = 0;
  for (let r = 0; r < R; r++) {
    top[r] = y;
    bot[r] = y + H[r];
    const label = L.some(x => items.get(x.b).r === r + 1 && !x.through), n = tracks[r];
    y = bot[r] + (r === R - 1 ? 0 : (n ? 14 + (n - 1) * NN_TRACK : 0) + (label ? (n ? 34 : 40) : n ? 14 : 18));
  }

  // 테두리와 여백
  let lo = 0, hi = 0;
  if (items.size) { lo = Math.min(...[...items.values()].map(it => X.get(it.key))); hi = Math.max(...[...items.values()].map(it => X.get(it.key) + it.w)); }
  for (const x of L) for (const c of [x.lane, x.sideX]) if (c !== undefined) { lo = Math.min(lo, c - 6); hi = Math.max(hi, c + (x.side ? x.tw + 12 : 6)); }
  for (const x of L) if (!x.side) hi = Math.max(hi, inC(x) + 9 + x.tw);
  const padX = root ? 0 : card ? 26 : 18, pins = side => side.map(id => X.get(id) + 5), out = { items, wires: [], nums: [], dots: [], theme, info, headH: 0 };
  let ox = padX - lo, w = hi - lo + 2 * padX;
  const grow = min => { if (w < min) { ox += (min - w) / 2; w = min; } };
  if (info) { out.headH = 36; out.side = nnNetSide(g, info); grow(340); }
  else if (card) { out.head = nnModOf(g); out.headH = out.head.h; grow(out.head.w + 28); }
  else if (!root) {
    // 선이 제목과 파라미터 수를 지나가지 않게 벌린다
    out.title = nnFrameTitle(g);
    out.headH = 32;
    const xs = pins(g.inPins), need = out.title.w + 30, lack = xs.length ? need - (Math.min(...xs) + ox) : 0;
    if (lack > 0) { ox += lack; w += lack; }
    w = Math.max(w, need + out.title.pw + 14, xs.length ? Math.max(...xs) + ox + out.title.pw + 26 : 0);
  }
  const oy = out.headH, h = Math.max(y + oy + (root || g.outPins.length ? 0 : 18), out.side ? out.side.h + 24 : 0);
  for (const it of items.values()) { it.x = X.get(it.key) + ox; it.y = isPin(it, 'out') ? h : oy + top[it.r] + (it.late ? H[it.r] - it.h : 0); }

  // 선 긋기
  const nets = new Map();
  for (const x of L) {
    const a = items.get(x.a), b = items.get(x.b), pts = [[outC(x) + ox, a.y + a.h - (a.tail || 0)]];
    let cx = pts[0][0];
    for (const [r, t, nx] of x.turns) {
      if (t) { const ty = oy + bot[r] + 14 + t.k * NN_TRACK; pts.push([cx, ty], [nx + ox, ty]); }
      cx = nx + ox;
    }
    if (x.side) pts.push([cx, b.y + 15], [x.end + ox, b.y + 15]);
    else pts.push([cx, b.plain ? b.y + b.headH : b.y]);
    out.wires.push({ pts, arrow: !x.through, s: x.a, d: x.b });
    if (x.text) {
      // 곧은 선이라도 곁을 지나는 가로선보다 아래에 적는다
      const n = pts.length, r = b.r - 1, [p0, q] = x.side ? [pts[n - 3], pts[n - 2]] : [pts[n - 2], pts[n - 1]];
      const p = [p0[0], x.side || !tracks[r] ? p0[1] : Math.max(p0[1], oy + bot[r] + 14 + (tracks[r] - 1) * NN_TRACK)], len = q[1] - p[1];
      if (x.side && len < 34) out.nums.push({ x: (q[0] + x.end + ox - x.tw) / 2 - (x.end + ox > q[0] ? 4 : -4), y: q[1] - 20, text: x.text });
      else out.nums.push({ x: q[0] + 9, y: (x.side ? (p[1] + q[1]) / 2 : len < 60 ? (p[1] + q[1] - 10) / 2 : q[1] - 25) - 8, text: x.text });
    }
    (nets.get(x.net) || nets.set(x.net, []).get(x.net)).push(pts);
  }
  // 곧게 내려가는 선에서 옆으로 갈라지는 자리에 점을 찍는다
  for (const list of nets.values()) {
    const seen = new Set(), passes = (q, x, yy) => q.some((c, j) => j && Math.abs(c[0] - x) < .5 && Math.abs(q[j - 1][0] - x) < .5 && q[j - 1][1] < yy + .5 && c[1] > yy + 1);
    for (const p of list) for (let i = 1; i < p.length - 1; i++) {
      const [x, yy] = p[i], key = nnR(x) + ',' + nnR(yy), turns = Math.abs(p[i - 1][0] - x) < .5 && Math.abs(p[i + 1][1] - yy) < .5;
      if (turns && !seen.has(key) && list.some(q => q !== p && passes(q, x, yy))) { seen.add(key); out.dots.push({ x, y: yy }); }
    }
  }
  const px = side => root ? [] : pins(side).map(x => x + ox);
  return { ...out, w: Math.round(w), h: Math.round(h), inXs: px(g.inPins), outXs: px(g.outPins) };
}

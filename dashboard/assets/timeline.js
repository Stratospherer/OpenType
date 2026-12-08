/* 声纹时间轴：列表的缩略图。每句话在列表里的位置 → 轴上的位置，句子越长起伏越大；
   天和天之间（夜里、没说话的日子）只隔一个日期标题，所以空着的时间自然折成一道缝。
   玻璃框住列表正在看的那段：拖它、点轴、在轴上滚轮都往回翻，列表跟着滚；滚列表，玻璃也跟着走 */
const TL = { list: $('#list'), track: $('#tl-track'), scrub: $('#tl-scrub'), days: $('#tl-days'), probe: $('#tl-probe') };
const MIN_SCRUB = 30;          // 记录很多时，玻璃最窄也有这么宽，好抓
let tlPts = [], tlRaf = 0, tlMode = '', tlTarget = 0, tlVel = 0, tlDrag = null;

/* 光标带来的彩色：一道淡彩（蓝 → 紫 → 杏 → 金 → 青 → 蓝），铺满整条轴，不动；p 是 tl.css 里的颜色变量前缀（--c 框外、--k 框里） */
function iridescent(id, span, p = '--c') {
  const c = [1, 2, 3, 4, 5, 1];
  return `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${span}" y2="0">`
    + c.map((v, i) => `<stop offset="${i / (c.length - 1)}" style="stop-color:var(${p}${v})"/>`).join('') + '</linearGradient>';
}
/* 流光：每 SHEEN 像素有一段亮的，往右（往「现在」）流。base / peak 是暗处和亮处 <stop> 的样式 */
const SHEEN = 220, SHEEN_S = 2.6, CALM = matchMedia('(prefers-reduced-motion: reduce)').matches;
const WHITE = ['stop-color:var(--fb);stop-opacity:var(--fba)', 'stop-color:var(--fh);stop-opacity:var(--fha)'];   // 白色流光（颜色在 tl.css）
const LUM = ['stop-color:#fff;stop-opacity:.28', 'stop-color:#fff;stop-opacity:1'];                                  // 当遮罩用：亮的地方透出来
function sheen(id, base, peak) {
  const st = [[0, base], [.34, base], [.5, peak], [.66, base], [1, base]];
  return `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${SHEEN}" y2="0" spreadMethod="repeat">`
    + st.map(([o, s]) => `<stop offset="${o}" style="${s}"/>`).join('')
    + (CALM ? '' : `<animateTransform attributeName="gradientTransform" type="translate" from="0 0" to="${SHEEN} 0" dur="${SHEEN_S}s" repeatCount="indefinite"/>`)
    + '</linearGradient>';
}

function smoothPath(pts) {      // 过中点的二次曲线：平滑，而且不会冲过 0 线
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 1; i < pts.length - 1; i++) d += ` Q${pts[i][0]},${pts[i][1]} ${(pts[i][0] + pts[i + 1][0]) / 2},${(pts[i][1] + pts[i + 1][1]) / 2}`;
  const l = pts[pts.length - 1]; return d + ` L${l[0]},${l[1]}`;
}

function renderTimeline() {
  const L = TL.list, W = TL.track.clientWidth, H = TL.track.clientHeight, mid = H / 2, amp = H / 2 - 3, sh = L.scrollHeight || 1;
  const recs = new Map(DATA.recent.map(r => [String(r.ts), r]));
  // 每个元素在整张列表里的位置（不受滚动影响）；吸顶的日期标题此刻吸在别处，它原本的位置 = 它那天 <section> 的顶
  const base = L.getBoundingClientRect().top - L.scrollTop, top = new Map(), items = [];
  for (const sec of L.querySelectorAll('.dg')) for (const el of sec.children) {
    top.set(el, (el.classList.contains('day') ? sec : el).getBoundingClientRect().top - base); items.push(el);
  }
  tlPts = [];
  const pts = [[0, 0]];
  for (const el of items) {
    const x = (top.get(el) + el.offsetHeight / 2) / sh * W;
    if (el.classList.contains('row')) {
      const r = recs.get(el.dataset.ts), n = r ? (r.n || [...(r.out || '')].length) : 0;
      const a = .2 + .8 * Math.min(1, Math.sqrt(n / 160));
      pts.push([x, a]); tlPts.push({ x, ts: r ? r.ts : 0 });
    } else pts.push([x, 0]);                                    // 日期标题 = 一道缝
  }
  pts.push([W, 0]);
  const shape = k => smoothPath(pts.map(([x, a]) => [x, mid - a * amp * k])) + ' ' + smoothPath(pts.map(([x, a]) => [x, mid + a * amp * k]).reverse()).replace(/^M/, 'L') + ' Z';
  // 同一条声纹画四遍：底下灰的；框外光标照到的（彩色，不动）；框里的白色流光；框里光标照到的（彩色跟着流光一起流）
  const out = shape(1), inn = shape(.45);
  const svgFor = (id, g) => tlPts.length ? (g ? `<defs>${g}</defs>` : '')
    + `<path${id ? ` stroke="url(#${id})" fill="url(#${id})"` : ''} d="${out}"/><path class="in"${id ? ` stroke="url(#${id})"` : ''} d="${inn}"/>` : '';
  TL.track.querySelector('.tl-base').innerHTML = svgFor('', '');
  TL.track.querySelector('.tl-glow').innerHTML = svgFor('tlIri', iridescent('tlIri', W));
  TL.track.querySelector('.tl-lit').innerHTML = svgFor('tlFlow', sheen('tlFlow', ...WHITE));
  // 彩色的线，再拿同一道流光当遮罩：亮白流到哪，哪里的彩色就亮——光标照到玻璃框时，看到的是流动的彩色
  TL.track.querySelector('.tl-flowc').innerHTML = tlPts.length ? `<defs>${iridescent('tlIriK', W, '--k')}${sheen('tlLum', ...LUM)}`
    + `<mask id="tlLumMask" maskUnits="userSpaceOnUse" x="0" y="-8" width="${W}" height="${H + 16}"><rect x="0" y="-8" width="${W}" height="${H + 16}" fill="url(#tlLum)"/></mask></defs>`
    + `<g mask="url(#tlLumMask)">${svgFor('tlIriK', '')}</g>` : '';
  TL.track.querySelectorAll('svg').forEach(s => s.setAttribute('viewBox', `0 0 ${W} ${H}`));
  // 日期：从最新的往左排，挤不下的就不写
  TL.days.innerHTML = [...L.querySelectorAll('.day')].map(el => {
    const k = el.dataset.day, x = top.get(el) / sh * W, t = dayTitle(k);
    return `<span data-x="${x}">${/月/.test(t) ? `${+k.slice(5, 7)}/${+k.slice(8)}` : t}</span>`;
  }).join('');
  let edge = Infinity;
  [...TL.days.children].reverse().forEach(s => {
    const w = s.offsetWidth, x = Math.max(0, Math.min(W - w, +s.dataset.x));
    s.style.left = x + 'px';
    if (x + w > edge - 14) s.style.visibility = 'hidden'; else edge = x;
  });
  placeScrub(); markStuck();
}
/* 只给此刻吸在顶上的那个日期标题加底色；其余的就是一行普通的字 */
function markStuck() {
  const t = TL.list.getBoundingClientRect().top;
  TL.list.querySelectorAll('.day:not(.today)').forEach(el => el.classList.toggle('stuck', el.getBoundingClientRect().top - t < 1 && el.parentNode.getBoundingClientRect().top - t < -.5));
}
TL.list.addEventListener('scroll', markStuck, { passive: true });

/* 列表滚到哪 → 玻璃在哪 */
function scrubGeom() {
  const L = TL.list, W = TL.track.clientWidth, sh = L.scrollHeight || 1, ch = L.clientHeight;
  return { W, w: Math.min(W, Math.max(MIN_SCRUB, ch / sh * W)), range: Math.max(0, sh - ch) };
}
function placeScrub() {
  const g = scrubGeom(), x = g.range ? TL.list.scrollTop / g.range * (g.W - g.w) : 0;
  TL.scrub.style.transform = `translateX(${x}px)`; TL.scrub.style.width = g.w + 'px';
  TL.track.style.setProperty('--sl', x + 'px'); TL.track.style.setProperty('--sr', Math.max(0, g.W - x - g.w) + 'px');
  const near = tlPts.length ? tlPts.reduce((b, p) => Math.abs(p.x - (x + g.w / 2)) < Math.abs(b.x - (x + g.w / 2)) ? p : b) : null;
  const r = near && byTs(near.ts);
  TL.scrub.setAttribute('aria-valuemin', 0); TL.scrub.setAttribute('aria-valuemax', 100);
  TL.scrub.setAttribute('aria-valuenow', g.range ? Math.round(TL.list.scrollTop / g.range * 100) : 100);
  TL.scrub.setAttribute('aria-valuetext', r ? `${dayTitle(dayKey(new Date(r.ts * 1000)))} ${clock(r.ts)}` : '');
}
const scrollFor = left => { const g = scrubGeom(); return g.W > g.w ? Math.max(0, Math.min(1, left / (g.W - g.w))) * g.range : 0; };
TL.list.addEventListener('scroll', placeScrub, { passive: true });

/* 动起来：拖的时候跟手；松手按速度滑一小段；点轴 / 滚轮是缓缓滑过去 */
function tlLoop() {
  const L = TL.list;
  if (tlMode === 'glide') {
    const d = tlTarget - L.scrollTop;
    if (Math.abs(d) < 1) { L.scrollTop = tlTarget; tlMode = ''; }
    else L.scrollTop += Math.sign(d) * Math.max(1, Math.abs(d) * .18);
  } else if (tlMode === 'fling') {
    L.scrollTop += tlVel; tlVel *= .9;            // 一共再滑约 10 倍初速那么远
    if (Math.abs(tlVel) < .5 || L.scrollTop <= 0 || L.scrollTop >= L.scrollHeight - L.clientHeight) tlMode = '';
  }
  placeScrub();
  tlRaf = tlMode ? requestAnimationFrame(tlLoop) : 0;
}
const tlGo = (mode, v) => { tlMode = mode; if (mode === 'glide') tlTarget = Math.max(0, Math.min(TL.list.scrollHeight - TL.list.clientHeight, v)); else tlVel = v; if (!tlRaf) tlRaf = requestAnimationFrame(tlLoop); };

TL.track.addEventListener('pointerdown', e => {
  if (e.button !== 0) return;
  const tr = TL.track.getBoundingClientRect(), g = scrubGeom(), sr = TL.scrub.getBoundingClientRect();
  const onScrub = e.clientX >= sr.left && e.clientX <= sr.right;
  tlMode = '';
  tlDrag = { grab: onScrub ? e.clientX - sr.left : g.w / 2, samples: [[performance.now(), e.clientX]], moved: false, tr };
  if (!onScrub) tlGo('glide', scrollFor(e.clientX - tr.left - g.w / 2));   // 点轴：玻璃滑过去，按住不放就接着拖
  try { TL.track.setPointerCapture(e.pointerId); } catch {}       // 拖出轴外也跟手
  TL.track.classList.add('drag');
});
TL.track.addEventListener('pointermove', e => {
  if (!tlDrag) return tlProbe(e.clientX);
  tlDrag.moved = true; tlMode = '';
  TL.list.scrollTop = scrollFor(e.clientX - tlDrag.tr.left - tlDrag.grab);
  placeScrub();                                   // 当场就挪玻璃，不等下一帧的 scroll 事件，免得落后手一拍
  tlDrag.samples.push([performance.now(), e.clientX]); if (tlDrag.samples.length > 5) tlDrag.samples.shift();
  tlProbe(e.clientX - tlDrag.grab + scrubGeom().w / 2);
});
function tlEnd(e) {
  if (!tlDrag) return;
  const s = tlDrag.samples, [t0, x0] = s[0], [t1, x1] = s[s.length - 1], g = scrubGeom();
  if (tlDrag.moved && t1 - t0 > 0 && performance.now() - t1 < 80) {      // 甩一下：按松手前的速度再滑一段
    const v = (x1 - x0) / (t1 - t0) * 16 * (g.W > g.w ? g.range / (g.W - g.w) : 0);
    if (Math.abs(v) > 3) tlGo('fling', Math.max(-90, Math.min(90, v)));
  }
  tlDrag = null; TL.track.classList.remove('drag');
  if (e.type !== 'pointercancel' && !TL.track.matches(':hover')) TL.probe.classList.remove('on');
}
TL.track.addEventListener('pointerup', tlEnd);
TL.track.addEventListener('pointercancel', tlEnd);
TL.track.addEventListener('pointerleave', () => { if (!tlDrag) TL.probe.classList.remove('on'); });
TL.track.addEventListener('wheel', e => {         // 在轴上滚轮 / 触控板左右划：翻列表
  e.preventDefault();
  const d = (Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY) * (e.deltaMode === 1 ? 40 : 1);
  tlGo('glide', (tlMode === 'glide' ? tlTarget : TL.list.scrollTop) + d);
}, { passive: false });
TL.scrub.addEventListener('keydown', e => {
  const L = TL.list, step = { ArrowLeft: -.4, ArrowRight: .4, PageUp: -1, PageDown: 1 }[e.key];
  if (step) tlGo('glide', L.scrollTop + step * L.clientHeight);
  else if (e.key === 'Home') tlGo('glide', 0);
  else if (e.key === 'End') tlGo('glide', L.scrollHeight);
  else return;
  e.preventDefault(); e.stopPropagation();
});

/* 悬停 / 拖动时：轴上方浮出离光标最近的那句 */
function tlProbe(cx) {
  if (!tlPts.length) return;
  const tr = TL.track.getBoundingClientRect(), x = cx - tr.left;
  const p = tlPts.reduce((b, q) => Math.abs(q.x - x) < Math.abs(b.x - x) ? q : b), r = byTs(p.ts);
  if (!r) return;
  const d = new Date(r.ts * 1000);
  TL.probe.innerHTML = `<b>${d.getMonth() + 1}/${d.getDate()} ${clock(r.ts)}</b>${appIcon(r.app)}<span>${esc((r.out || '').slice(0, 40))}</span>`;
  TL.probe.classList.add('on');
  const w = TL.probe.offsetWidth;
  TL.probe.style.left = Math.max(0, Math.min(tr.width - w, p.x - w / 2)) + 'px';
}

/* 没往上翻过，就一直停在最新的那句：窗口刚打开时 Edge 会先按一个大小排、再换成记住的大小，这时也要贴着最底下 */
let tlFollow = true, tlResize = 0;
TL.list.addEventListener('scroll', () => { const L = TL.list; tlFollow = L.scrollHeight - L.scrollTop - L.clientHeight < 40; }, { passive: true });
const tlSoon = () => { cancelAnimationFrame(tlResize); tlResize = requestAnimationFrame(() => { if (tlFollow) TL.list.scrollTop = TL.list.scrollHeight; renderTimeline(); }); };
new ResizeObserver(tlSoon).observe(TL.list);
new ResizeObserver(tlSoon).observe(TL.track);

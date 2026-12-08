/* 新手引导的底子：和客户端说话（/api/live）、跟着鼠标的光、成功时扫过的一道光 */
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const Q = new URLSearchParams(location.search);
const CALM = matchMedia('(prefers-reduced-motion: reduce)').matches || Q.has('still');   // ?still 是截图用的

async function api(action, body = {}, { keepalive = false } = {}) {     // keepalive：关窗口时发的那一下也要送到
  const res = await fetch('/api/' + action, { method: 'POST', keepalive, headers: { 'Content-Type': 'application/json', 'X-CW-Token': window.CW_TOKEN || '' }, body: JSON.stringify(body) });
  const out = await res.json();
  if (!res.ok) throw new Error(out.error || 'failed');
  return out;
}

/* 客户端那边发生的事：录音时 90ms 问一次（音量要跟得上），平时 400ms；连不上 2 秒后再试
   页面收到的：{kind:'start'|'stop'|'cancel'|'result'|'selection'|'circles'|'pick'|'preset'|'learned'|'note', ...}
   另外两种是页面自己造的：'tick'（录音中的音量）、'link'（连上 / 断开 / 引擎好没好） */
const LIVE = { seq: -1, on: null, engine: false, rec: false, subs: [] };
const onLive = fn => LIVE.subs.push(fn);
const fire = e => LIVE.subs.forEach(fn => { try { fn(e); } catch (err) { console.error(err); } });
async function poll() {
  let wait = 400;
  try {
    const r = await api('live', { since: LIVE.seq });
    LIVE.seq = r.seq;
    if (LIVE.on !== true || LIVE.engine !== r.engine) { LIVE.on = true; LIVE.engine = r.engine; fire({ kind: 'link', on: true, engine: r.engine }); }
    r.events.forEach(fire);
    LIVE.rec = r.recording;
    if (r.recording) { fire({ kind: 'tick', level: r.level }); wait = 90; }
  } catch {
    if (LIVE.on !== false) { LIVE.on = false; fire({ kind: 'link', on: false }); }
    wait = 2000;
  }
  setTimeout(poll, wait);
}

/* 光：和后台一样，鼠标是光源，慢半拍跟过去；照亮卡片的玻璃边 */
let px = innerWidth * .5, py = innerHeight * .3, lx = px, ly = py, lightUntil = performance.now() + 1500;
addEventListener('pointermove', e => { px = e.clientX; py = e.clientY; lightUntil = performance.now() + 1200; });
function shine() {
  $('#glow').style.transform = `translate(${lx}px,${ly}px)`;
  $('#core').style.transform = `translate(${px * .5 + lx * .5}px,${py * .5 + ly * .5}px)`;
  document.querySelectorAll('.glass').forEach(el => {
    const r = el.getBoundingClientRect();
    el.style.setProperty('--x', lx - r.left + 'px'); el.style.setProperty('--y', ly - r.top + 'px');
    el.style.setProperty('--sx', Math.max(-14, Math.min(14, (r.left + r.width / 2 - lx) * .025)).toFixed(1) + 'px');
    el.style.setProperty('--sy', Math.max(-4, Math.min(18, (r.top + r.height / 2 - ly) * .025 + 7)).toFixed(1) + 'px');
  });
}
(function light() {
  requestAnimationFrame(light);
  if (performance.now() > lightUntil && Math.abs(px - lx) < .3 && Math.abs(py - ly) < .3) return;
  lx += (px - lx) * .12; ly += (py - ly) * .12;
  shine();
})();

/* 做到了：一道光从左往右扫过卡片（样子在 welcome.css .glint） */
function glint() {
  const c = $('#card'); if (CALM || !c) return;
  const g = document.createElement('i'); g.className = 'glint'; c.append(g); setTimeout(() => g.remove(), 1200);
}

/* 后台那边换了外观：这边跟着换（黑白用浅色） */
addEventListener('storage', e => { if (e.key === 'cw-theme' && e.newValue) document.documentElement.dataset.theme = e.newValue === 'mono' ? 'light' : e.newValue; });

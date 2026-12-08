/* 光：鼠标是光源，光慢半拍跟过去；写到背景光、每块玻璃（--x/--y 光，--sx/--sy 背光的影子）和热词上。还有主题切换、悬停提示、启动 */
let px = innerWidth * .38, py = innerHeight * .34, lx = px, ly = py, lights = [], wake = performance.now() + 2500;
const glow = $('#glow'), core = $('#core'), bump = () => { wake = performance.now() + 1200; };
function refreshLights() { lights = [...document.querySelectorAll('.glass, .lightable')]; bump(); }
addEventListener('pointermove', e => { px = e.clientX; py = e.clientY; });
addEventListener('scroll', bump, { passive: true, capture: true });   // 列表、右栏各自滚动
addEventListener('resize', bump);
function frame() {
  requestAnimationFrame(frame);
  const dx = px - lx, dy = py - ly;
  if (Math.abs(dx) < .3 && Math.abs(dy) < .3 && performance.now() > wake) return;   // 光停了、页面也没动：这一帧不用改
  lx += dx * .12; ly += dy * .12;
  apply();
}
function apply() {
  glow.style.transform = `translate(${lx}px,${ly}px)`;
  core.style.transform = `translate(${px * .5 + lx * .5}px,${py * .5 + ly * .5}px)`;
  const rects = lights.map(el => el.getBoundingClientRect());
  lights.forEach((el, i) => {
    const r = rects[i];
    el.style.setProperty('--x', lx - r.left + 'px'); el.style.setProperty('--y', ly - r.top + 'px');
    const sx = Math.max(-14, Math.min(14, (r.left + r.width / 2 - lx) * .025)), sy = Math.max(-4, Math.min(18, (r.top + r.height / 2 - ly) * .025 + 7));
    el.style.setProperty('--sx', sx.toFixed(1) + 'px'); el.style.setProperty('--sy', sy.toFixed(1) + 'px');
    if (el.classList.contains('words')) el.classList.toggle('near', lx > r.left - 30 && lx < r.right + 30 && ly > r.top - 30 && ly < r.bottom + 30);
  });
}

/* 外观：深色 / 浅色 / 黑白。设置里点一块换；侧栏底下的按钮按这个顺序轮着换。新的从点的地方一圈铺开 */
const LOOKS = ['dark', 'light', 'mono'], LOOK_NAME = { dark: '深色', light: '浅色', mono: '黑白' };
const look = () => document.documentElement.dataset.look === 'mono' ? 'mono' : document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
function lookTip() {
  const now = look(), next = LOOKS[(LOOKS.indexOf(now) + 1) % LOOKS.length], t = `外观：${LOOK_NAME[now]} · 点一下换成${LOOK_NAME[next]}`;
  $('#theme').dataset.tip = t; $('#theme').setAttribute('aria-label', t);
}
function setLook(next, e) {
  if (!LOOKS.includes(next) || next === look()) return;
  const flip = () => {
    const h = document.documentElement;
    h.dataset.theme = next === 'dark' ? 'dark' : 'light';
    if (next === 'mono') h.dataset.look = 'mono'; else delete h.dataset.look;
    try { localStorage.setItem('cw-theme', next); } catch {}
    lookTip(); bump();
    if (S.view === 'settings') renderInsp(true);           // 设置里那三块：换选中的那块
  };
  if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return flip();
  const b = e?.currentTarget?.getBoundingClientRect?.() || e?.target?.getBoundingClientRect?.() || { left: innerWidth / 2, top: innerHeight / 2, width: 0, height: 0 };
  const x = e?.clientX || b.left + b.width / 2, y = e?.clientY || b.top + b.height / 2;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(flip).ready.then(() => document.documentElement.animate(
    { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
    { duration: 700, easing: 'cubic-bezier(.2,.8,.2,1)', pseudoElement: '::view-transition-new(root)' }));
}
$('#theme').addEventListener('click', e => setLook(LOOKS[(LOOKS.indexOf(look()) + 1) % LOOKS.length], e));
$('#insp').addEventListener('click', e => { const b = e.target.closest('[data-set-look]'); if (b) setLook(b.dataset.setLook, e); });
lookTip();

/* 悬停提示：任何带 data-tip 的东西 */
const tip = $('#tip');
document.addEventListener('pointerover', e => {
  let el = e.target.closest('[data-tip]');
  if (el && el.closest('.side') && !railed() && !el.matches('.theme')) el = null;   // 侧栏写着字的时候不用提示；只剩图标时才提示（换外观的按钮一直只有图标）
  if (!el) { tip.classList.remove('show'); return; }
  tip.textContent = el.dataset.tip;
  const r = el.getBoundingClientRect();
  tip.style.left = Math.min(innerWidth - tip.offsetWidth - 8, Math.max(8, r.left + r.width / 2 - tip.offsetWidth / 2)) + 'px';
  tip.style.top = (r.top - tip.offsetHeight - 6 < 8 ? r.bottom + 6 : r.top - tip.offsetHeight - 6) + 'px';
  tip.classList.add('show');
});

/* 应用图标的图片丢了（被删、还没生成）：换成写着首字的小方块 */
document.addEventListener('error', e => {
  const im = e.target;
  if (im.tagName !== 'IMG' || !im.classList.contains('aico')) return;
  const i = document.createElement('i'); i.className = im.className + ' ph'; i.textContent = im.dataset.ch || '?'; im.replaceWith(i);
}, true);

/* 本地截图 / 调试用，平时打开不带参数就什么都不做：
   ?still 不等动画 &page=home|talk|dict|styles|presets|settings（view= 也行）&q=搜索词 &mode= &find=某句里的字（选中它）&seg=diff &hot=2
   &frac=0~1 把列表滚到那（0 最早）&tlx=0~1 在时间轴那个位置悬停 &lx=&ly= 或 &at=选择器&fx=&fy= 光的位置 */
const Q = new URLSearchParams(location.search);
if (Q.has('still')) document.documentElement.classList.add('still');

/* 启动：打开是首页；「说过的话」停在最新的几句上 */
refresh(false);
const PAGE0 = Q.get('page') || Q.get('view') || (['find', 'q', 'mode', 'frac', 'tlx'].some(k => Q.has(k)) ? 'talk' : 'home');
go(PAGE0 === 'styles' ? 'home' : PAGE0);          // 整理风格等 styles.js 加载完再开
document.fonts.ready.then(() => { renderList(true); renderHome(); apply(); requestAnimationFrame(frame); });
setInterval(poll, 3000);

if (['find', 'view', 'page', 'q', 'lx', 'at', 'mode', 'frac', 'tlx'].some(k => Q.has(k))) {
  if (Q.get('q')) { S.q = Q.get('q'); $('#q').value = S.q; }
  if (Q.get('mode')) S.mode = Q.get('mode');
  if (Q.get('seg')) seg = Q.get('seg');
  renderLeft(true);
  const f = Q.get('find'), r = f && rows().find(x => (x.out || '').includes(f));
  if (r) { go('talk'); select(r.ts, true); }
  if (Q.has('hot')) document.querySelectorAll(`#insp [data-i="${Q.get('hot')}"]`).forEach(el => el.classList.add('hot'));
  if (Q.has('lx')) { px = lx = +Q.get('lx'); py = ly = +Q.get('ly'); }
  document.fonts.ready.then(() => {
    renderTimeline();
    if (Q.has('frac')) { const L = $('#list'); L.scrollTop = +Q.get('frac') * (L.scrollHeight - L.clientHeight); }
    else if (r) document.querySelector('.row.sel')?.scrollIntoView({ block: 'center' });
    placeScrub(); markStuck();                  // 无头截图时 scroll 事件可能来不及，直接摆好
    if (Q.has('tlx')) { const t = $('#tl-track').getBoundingClientRect(); tlProbe(t.left + t.width * +Q.get('tlx')); }
    const at = Q.get('at') && $(Q.get('at'));
    if (at) { const b = at.getBoundingClientRect(); px = lx = b.left + b.width * (+Q.get('fx') || .5); py = ly = b.top + b.height * (+Q.get('fy') || .5); }
    refreshLights(); apply();
  });
}

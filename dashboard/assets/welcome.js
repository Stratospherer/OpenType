/* 新手引导：换步、进度珠子、状态那一行、成功、把客户端的事分给当前这一步；启动 */
const KEYN = { ctrl: '左 Ctrl', ctrl_l: '左 Ctrl', ctrl_r: '右 Ctrl', alt_r: '右 Alt', alt_gr: '右 Alt', caps_lock: 'CapsLock', scroll_lock: 'ScrollLock',
  pause: 'Pause', insert: 'Insert', menu: '菜单键', esc: 'Esc', x1: '鼠标后退键', x2: '鼠标前进键' };
if (/Mac/.test(navigator.platform)) Object.assign(KEYN, { alt_r: '右 Option', alt_gr: '右 Option', alt: 'Option', alt_l: '左 Option', ctrl_l: '左 Control', ctrl_r: '右 Control', ctrl: 'Control', cmd: '左 ⌘', cmd_r: '右 ⌘', fn: 'fn' });   // Mac 键盘上的叫法
const keyN = k => KEYN[k] || String(k || '').toUpperCase();
const CFG = { key: /Mac/.test(navigator.platform) ? '右 Option' : '右 Ctrl', hold: false, cancel: 'Esc', presets: ['纠错', '润色', '正式', '翻译', '精简'], llm: true, hot: 0, fixAt: 0, say0: '' };   // say0：说话时默认用的预设（练「换预设」之前的）
const DONE = new Set();
let cur = -1, navId = 0, resumeT = 0;
const ST = {};                                  // 这一步临时记的：before 按键前框里的字、preset 用了哪个预设、fixed / won 做到了没有、typed 框里最后一次变的时间
const card = $('#card'), dots = $('#dots'), next = $('#next'), prev = $('#prev');

dots.innerHTML = STEPS.map((s, i) => `<button class="dot" type="button" data-i="${i}" aria-label="第 ${i + 1} 步：${esc(s.label)}"><i><span>${i + 1}</span></i><b>${esc(s.label)}</b></button>`).join('');
function nav() {
  const s = STEPS[cur], last = cur === STEPS.length - 1;
  dots.querySelectorAll('.dot').forEach((d, i) => {
    d.classList.toggle('cur', i === cur); d.classList.toggle('ok', DONE.has(STEPS[i].id));
    d.toggleAttribute('aria-current', i === cur);
  });
  prev.hidden = cur === 0;
  next.textContent = cur === 0 ? '开始' : last ? '开始用吧' : s.practice && !DONE.has(s.id) ? '跳过这步' : '下一步';
  next.classList.toggle('go', cur === 0 || last || DONE.has(s.id));
}

async function go(i) {
  if (i < 0 || i >= STEPS.length || i === cur) return;
  const id = ++navId, rev = i < cur, old = card.querySelector('.inner');
  stopDemo(); clearTimeout(resumeT);
  if (cur >= 0) STEPS[cur].leave?.();
  if (old && !CALM) { old.classList.add(rev ? 'out-r' : 'out'); await nap(200); if (id !== navId) return; }
  if (cur >= 0 && !STEPS[cur].practice) DONE.add(STEPS[cur].id);   // 你好 / 完成：看过就算
  cur = i; for (const k in ST) delete ST[k];
  const s = STEPS[i];
  card.innerHTML = `<div class="inner ${rev ? 'rev' : ''}" data-step="${s.id}"><div class="stage" data-in style="--i:0">${s.stage()}</div>${s.body()}</div>`;
  requestAnimationFrame(() => card.querySelector('.inner').classList.add('in'));
  const t = $('#t');
  if (t) {
    t.addEventListener('input', () => { ST.typed = performance.now(); });
  }
  const rs = $('#resel');
  if (rs) { rs.addEventListener('mousedown', e => e.preventDefault()); rs.addEventListener('click', reselect); }   // 按钮不抢焦点：选区留在框里
  s.enter && s.enter();
  if (t && !s.enter) t.focus({ preventScroll: true });
  nav(); idle(); shine(); lightUntil = performance.now() + 1500;
  demo(s.demo);
}

/* 状态那一行：idle 等你、listen 在听、busy 在处理、done 成功、warn 没成 */
function stat(ph, html) {
  const el = $('#stat'); if (!el) return;
  const k = ph + '|' + html; if (el.dataset.k === k) return;
  el.dataset.k = k; el.dataset.ph = ph;
  el.innerHTML = `<span><i></i><em>${html}</em></span>`;
}
function idle() {
  const s = STEPS[cur]; if (!s.practice) return;
  if (LIVE.on === false) return stat('warn', '没连上 OpenType：从托盘菜单「新手引导」重新打开这里');
  if (LIVE.on && !LIVE.engine) return stat('warn', '识别引擎还在准备，等它好了再试…');
  stat('idle', DONE.has(s.id) ? `做到了。想再来一次：${s.idle()}` : s.idle());
}
function win(html) {                            // 这一步做到了：状态变绿、框的边变绿、一道光扫过卡片、「下一步」亮起来
  const s = STEPS[cur], first = !DONE.has(s.id);
  DONE.add(s.id); ST.won = true;
  stat('done', html);
  const box = $('#card .box');
  if (box) { box.classList.remove('won', 'fade'); void box.offsetWidth; box.classList.add('won'); requestAnimationFrame(() => box.classList.add('fade')); }
  if (first) glint();
  nav();
}
function resume(ms = 2600) {                    // 没成：过一会儿接着演示（期间又开始录音就算了）
  clearTimeout(resumeT);
  const at = cur;
  resumeT = setTimeout(() => { if (cur === at && !LIVE.rec) { restage(); demo(STEPS[cur].demo); } }, ms);
}
const restage = () => { const st = $('#card .stage'); if (st) st.innerHTML = STEPS[cur].stage(); };

/* 客户端那边的事 → 当前这一步 */
onLive(e => {
  const s = STEPS[cur]; if (!s) return;
  if (e.kind === 'link') idle();
  if (s.practice && e.kind === 'start') { stopDemo(); clearTimeout(resumeT); ST.won = false; restage(); $('#card .box')?.classList.remove('won', 'fade'); }
  const box = $('#card .box');                   // 在录音：框的边一圈彩光转着
  if (box && e.kind === 'start') box.classList.add('live');
  if (box && ['stop', 'cancel', 'preset', 'result', 'fixed', 'note'].includes(e.kind)) box.classList.remove('live');
  if (s.practice && e.kind === 'note' && /服务端|引擎|未连接|断开/.test(e.text)) { stat('warn', esc(e.text)); return; }
  s.live && s.live(e);
});

/* 字打进框里要一点时间（粘贴 / 一个个敲）：等框里安静 0.26 秒再看多了什么，最多等 1.5 秒 */
function settle() {
  const t0 = performance.now();
  return new Promise(res => (function chk() {
    const now = performance.now(), last = ST.typed || 0;
    if ((last > t0 - 2000 && now - last > 260) || now - t0 > 1500) return res($('#t') ? $('#t').value : '');
    setTimeout(chk, 60);
  })());
}

/* 「重新选中」/「全选」：选上框里整段（框空了先放回这步的句子） */
function reselect() {
  const t = $('#t'); if (!t) return;
  if (!t.value.trim()) t.value = STEPS[cur].id === 'edit' ? EDIT_OLD : FIX_RAW;
  t.focus({ preventScroll: true }); t.setSelectionRange(0, t.value.length);
}

function bye() {
  STEPS[cur]?.leave?.(); stopDemo(); document.body.classList.add('bye');
  setTimeout(() => {
    window.close();
    setTimeout(() => { document.body.classList.remove('bye'); next.textContent = '可以关掉这个窗口了'; }, 400);   // 不是脚本开的窗口关不掉
  }, 380);
}
next.addEventListener('click', () => (cur === STEPS.length - 1 ? bye() : go(cur + 1)));
addEventListener('pagehide', () => restoreSay(true));      // 直接关掉窗口：练「换预设」改了的也放回去
addEventListener('focus', () => {                           // 没 Key：去后台「设置」填好了再切回来，这几步接着就能练
  if (!CFG.llm) api('state').then(st => { if (st?.settings?.llm) { keyed(st.settings); if (cur >= 0) idle(); } }).catch(() => {});
});
/* 最后一步那一栏（keybox.js）：Key 存好了，前面那几步也就能练了 */
const keyed = s => { CFG.llm = !!s.llm; CFG.key = s.key; CFG.model = s.llm_name || ''; };
KB.onSettings = keyed;
KB.wire(card, () => CFG.key || {}, () => { const w = $('#card .wkey'); if (w) w.outerHTML = wkey(); }, api);
prev.addEventListener('click', () => go(cur - 1));
$('#close').addEventListener('click', bye);
dots.addEventListener('click', e => { const d = e.target.closest('.dot'); if (d) go(+d.dataset.i); });

/* 启动：先拿快捷键和预设（界面上的字跟着你的设置走），拿不到就用默认的 */
(async () => {
  try {
    const st = await Promise.race([api('state'), nap(1500).then(() => null)]);
    const s = st && st.settings;
    if (s) {
      const k = (s.shortcuts || []).find(x => !x.hold) || (s.shortcuts || [])[0];
      if (k) { CFG.key = keyN(k.key); CFG.hold = !!k.hold; }
      CFG.cancel = keyN(s.cancel_key || 'esc');
      if (s.presets && s.presets.length) CFG.presets = s.presets.map(p => p.name);
      CFG.llm = !!s.llm;
      CFG.fixAt = (s.presets || []).findIndex(p => p.ask === null);   // 「纠错」：要求是空的那个预设
      CFG.say0 = s.dictate_preset || '';
      CFG.key = s.key; CFG.model = s.llm_name || ''; KB.where = s.home || '';
    }
    if (st && st.hotwords) CFG.hot = st.hotwords.length;
  } catch {}
  if (Q.has('still')) document.documentElement.classList.add('still');
  go(Math.max(0, Math.min(STEPS.length - 1, +Q.get('step') || 0)));
  if (Q.has('sim')) return sim(Q.get('sim'));
  poll();
})();

/* 截图 / 自测用：?step=1&sim=link~start~tick:{"level":0.7}~stop~type:{"text":"明天下午三点开会。"}~result:{"n":9}
   一项一项隔 0.3 秒发（type 是往框里打字）；平时不带参数就什么都不做 */
async function sim(q) {
  await nap(700);
  for (const part of q.split('~')) {
    const [kind, ...rest] = part.split(':'), data = rest.length ? JSON.parse(rest.join(':')) : {};
    if (kind === 'link') { LIVE.on = true; LIVE.engine = data.engine !== false; fire({ kind, on: true, engine: LIVE.engine }); }
    else if (kind === 'type') { const t = $('#t'); t.setRangeText(data.text, t.selectionStart, t.selectionEnd, 'end'); t.dispatchEvent(new Event('input')); }
    else { if (kind === 'start') LIVE.rec = true; if (['stop', 'cancel'].includes(kind)) LIVE.rec = false; fire({ kind, ...data }); }
    await nap(+(Q.get('gap') || 300));
  }
}

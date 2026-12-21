/* 检查更新（客户端在 core/client/updater.py）：
   - 侧栏左下角的图标：平时绿色；有新版本变黄、右上角一个小黄点；下载时变成一圈进度；点一下到「设置」最下面的「更新」
   - 「更新」：当前版本、有没有新版本、下载（进度条 + 速度 + 剩余时间，下面提示可以开代理）、下好了重启换上；不展示更新内容
   版本状态平时跟着 data.js（DATA.settings.update）；检查、下载、重启的时候每 0.3 秒直接问客户端 /api/update */
const UP = { s: null, poll: 0, shown: 0, raf: 0, back: 0 };
const UP_BUSY = ['connecting', 'downloading', 'restarting'];
const upState = () => UP.s || DATA.settings.update || null;
const upPct = s => s && s.total ? Math.min(1, s.got / s.total) : 0;
const upMB = n => (n / 1048576).toFixed(n < 10485760 ? 1 : 0);
const upSpeed = b => b >= 1048576 ? (b / 1048576).toFixed(1) + ' MB/s' : Math.max(1, Math.round(b / 1024)) + ' KB/s';
const upEta = (left, sp) => { if (!sp) return ''; const t = left / sp; return t < 60 ? `剩余 ${Math.max(1, Math.round(t))} 秒` : t < 3600 ? `约 ${Math.round(t / 60)} 分钟` : '1 小时以上'; };
const upAgo = ts => { if (!ts) return ''; const m = (Date.now() / 1000 - ts) / 60; return m < 1 ? '刚刚' : m < 60 ? `${Math.round(m)} 分钟前` : m < 1440 ? `${Math.round(m / 60)} 小时前` : `${Math.round(m / 1440)} 天前`; };

/* ---------- 侧栏的图标 ---------- */
function upSide() {
  const b = $('#upd'), s = upState();
  if (!b) return;
  const st = !s ? 'ok' : s.state === 'downloading' || s.state === 'connecting' ? 'dl' : s.state === 'ready' || s.state === 'restarting' ? 'ready' : s.newer ? 'new' : s.checking ? 'busy' : 'ok';
  b.dataset.u = st;
  const tip = !s ? '检查更新'
    : st === 'dl' ? `正在下载 ${s.latest}${s.total ? ` · ${Math.round(upPct(s) * 100)}%` : ''}`
    : st === 'ready' ? `新版本 ${s.latest} 已就绪 · 重启后生效`
    : st === 'new' ? `发现新版本 ${s.latest}`
    : st === 'busy' ? '正在检查更新…'
    : s.check_error ? '更新检查失败 · 点击查看' : `OpenType ${s.current} · 已是最新`;
  b.dataset.tip = tip; b.setAttribute('aria-label', tip);
  b.style.setProperty('--p', st === 'dl' ? UP.shown.toFixed(4) : 0);
}

/* ---------- 设置页最下面的「更新」 ----------
   只比当前版本新的才叫「新版本」：GitHub 上还没有新版本时只显示「已是最新版本」，不把比现在旧的版本号摆出来；
   最近一次检查失败时说检查失败、给重试，不一边失败一边说「已是最新」 */
function upHtml() {
  const s = upState();
  if (!s) return '';
  const can = EDIT && s.can_install, busy = UP_BUSY.includes(s.state);
  const failed = !s.newer && !s.checking && !!s.check_error;
  const head = `<div class="lab">更新<button class="btn sm" data-act="upd-check" ${!EDIT || s.checking || busy ? 'disabled' : ''}>${s.checking ? '检查中…' : failed ? '重试' : '检查更新'}</button></div>
    <dl class="kv left set"><dt>当前版本</dt><dd>OpenType ${esc(s.current)}</dd></dl>`;
  const ago = s.checked ? `上次检查：${upAgo(s.checked)}` : '';
  const status = s.newer ? ''
    : s.check_error && !s.checking ? `<p class="ustat bad">${UP_ALERT}检查更新失败</p><p class="uhint uerrp">无法连接到更新服务器，请检查网络连接，或开启代理后重试</p>`
    : s.checking && !s.latest ? '<p class="ustat"><span>正在检查更新…</span></p>'
    : !s.checked ? '<p class="ustat"><span>尚未检查更新</span></p>'
    : `<p class="ustat ok">${UP_CHECK}已是最新版本${ago ? `<span class="usub">${ago}</span>` : ''}</p>`;
  const just = s.just && s.just.state === 'ok' && s.just.version === s.current
    ? `<p class="ujust ok">${UP_CHECK}已更新至 OpenType ${esc(s.current)}</p>`
    : s.just && s.just.state === 'rolled_back'
    ? `<div class="ujust bad"><p>更新未完成，已恢复到 OpenType ${esc(s.just.from)}</p>${s.just.error ? `<p class="uhint">${esc(s.just.error)}</p>` : ''}</div>`
    : s.just && s.just.state === 'failed'
    ? `<div class="ujust bad"><p>更新未能安装，当前仍为 OpenType ${esc(s.current)}</p>${s.just.error ? `<p class="uhint">${esc(s.just.error)}</p>` : ''}</div>` : '';
  if (!s.newer) return `<section class="upd-sec" id="upd-sec">${head}${status}${just}</section>`;
  return `<section class="upd-sec" id="upd-sec">${head}${just}
    <div class="uc glass${s.state === 'ready' ? ' won' : ''}" data-st="${esc(s.state)}">
      <h4>OpenType ${esc(s.latest)}<span class="utag">新版本</span></h4>
      <div class="ua">${can ? upAct(s) : upNoAct(s)}</div>
    </div></section>`;
}
const UP_CHECK = '<svg class="uck" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="m8 12.4 2.7 2.7L16.2 9.5"/></svg>';
const UP_ALERT = '<svg class="uck" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7.6v5.2M12 16.3v.1"/></svg>';
function upNoAct(s) {
  if (!EDIT) return '<p class="uhint">请从系统托盘打开「后台」，即可在此处更新</p>';
  return `<div class="urow"><button class="btn pri" data-act="upd-page">打开发布页面</button><span class="uhint">下载完整安装包后替换原应用即可</span></div>`;
}
function upBar(ph, p) {
  return `<div class="ubar" data-ph="${ph}" style="--p:${p.toFixed(4)}"><i class="fill"><b class="sheen"></b></i><i class="head"></i></div>`;
}
function upAct(s) {
  const p = UP.shown, got = s.got || 0, tot = s.total || 0;
  if (s.state === 'connecting')
    return `${upBar('seek', 0)}<div class="umeta"><span class="ust">正在获取下载地址…</span><button class="lnk" data-act="upd-cancel">取消</button></div>`;
  if (s.state === 'downloading') {
    const meta = tot ? `${upMB(got)} / ${upMB(tot)} MB${s.speed ? ` · ${upSpeed(s.speed)}` : ''}${s.speed ? ' · ' + upEta(tot - got, s.speed) : ''}` : `已下载 ${upMB(got)} MB`;
    const hint = s.proxy ? '正在通过系统代理下载' : s.slow ? '当前速度较慢：开启系统代理（或 TUN 模式）后，点击「暂停」再「继续」即可提速' : '直连下载速度较慢时，可开启系统代理';
    return `${upBar('dl', p)}<div class="umeta"><span class="pct">${Math.round(p * 100)}<small>%</small></span><span class="usz">${meta}</span><button class="lnk" data-act="upd-cancel">暂停</button></div>
      <p class="uhint${s.slow && !s.proxy ? ' slow' : ''}">${hint}</p>`;
  }
  if (s.state === 'ready')
    return `${upBar('done', 1)}<div class="urow"><span class="ust ok">${UP_CHECK}${esc(s.latest)} 已下载完成</span><button class="btn pri" data-act="upd-apply">重启并更新</button></div>
      <p class="uhint">重启约需十余秒，期间将暂停语音输入；设置与历史记录不受影响</p>`;
  if (s.state === 'restarting')
    return `${upBar('seek', 1)}<div class="umeta"><span class="ust">正在重启并应用更新…</span></div><p class="uhint">页面将自动刷新</p>`;
  if (s.state === 'error') {
    if (s.error === 'nopatch')
      return `<div class="urow"><span class="uerr">${esc(s.msg || '此版本需要下载完整安装包')}</span><button class="btn pri" data-act="upd-page">打开发布页面</button></div>`;
    const why = s.error === 'bad' ? '更新包校验未通过，请重新下载' : '无法连接到下载服务器，请检查网络或开启代理后重试';
    return `${got ? upBar('stop', p) : ''}<div class="urow"><span class="uerr">${why}</span><button class="btn pri" data-act="upd-start">重试</button></div>`;
  }
  if (s.state === 'paused')
    return `${upBar('stop', p)}<div class="umeta"><span class="pct">${Math.round(p * 100)}<small>%</small></span><span class="usz">已暂停${tot ? ` · ${upMB(got)} / ${upMB(tot)} MB` : ''}</span></div>
      <div class="urow"><button class="btn pri" data-act="upd-start">继续下载</button><span class="uhint">开启代理后继续下载可提速</span></div>`;
  return `<div class="urow"><button class="btn pri" data-act="upd-start">立即更新</button><span class="uhint">仅下载有变更的文件，无需重新安装</span></div>`;
}

/* 只重画「更新」这一块（下载时每 0.3 秒一次；整页右栏不动，免得别的东西闪） */
function upPaint() {
  const sec = $('#upd-sec');
  if (!sec || S.view !== 'settings') return;
  const fresh = document.createElement('div'); fresh.innerHTML = upHtml();
  const nu = fresh.firstElementChild; if (!nu) return;
  const oc = sec.querySelector('.uc'), nc = nu.querySelector('.uc');
  if (oc && nc && oc.dataset.st === nc.dataset.st) {            // 同一个状态：只换数字和提示，进度条留着（动画不断）
    sec.querySelector('.kv').replaceWith(nu.querySelector('.kv'));
    sec.querySelector('.lab').replaceWith(nu.querySelector('.lab'));
    const om = oc.querySelector('.umeta'), nm = nc.querySelector('.umeta');
    if (om && nm) om.replaceWith(nm);
    const oh = oc.querySelector('.ua .uhint'), nh = nc.querySelector('.ua .uhint');
    if (oh && nh) oh.replaceWith(nh);
  } else { nu.classList.add('calm'); sec.replaceWith(nu); }   // calm：别再放一遍右栏整页浮上来的动画
  refreshLights?.();
}

/* 进度条：数字和长度都慢慢追上真实进度（每 0.3 秒才知道一次，直接跳会一顿一顿的） */
const upWant = s => s ? (s.state === 'ready' ? 1 : ['downloading', 'paused', 'error'].includes(s.state) ? upPct(s) : 0) : 0;
function upDraw() {
  const bar = $('#upd-sec .ubar:not([data-ph="seek"])');
  if (bar) bar.style.setProperty('--p', UP.shown.toFixed(4));
  const pct = $('#upd-sec .pct'); if (pct) pct.firstChild.nodeValue = Math.round(UP.shown * 100);
  upSide();
}
function upTick() {
  const s = upState(), want = upWant(s), d = want - UP.shown;
  UP.shown = Math.abs(d) < .0005 ? want : UP.shown + d * .14;
  UP.ticked = performance.now();
  upDraw();
  UP.raf = Math.abs(d) >= .0005 || (s && UP_BUSY.includes(s.state)) ? requestAnimationFrame(upTick) : 0;
}
const upAnimate = () => { if (!UP.raf) UP.raf = requestAnimationFrame(upTick); };

function upSet(s) {
  const was = upState();
  UP.s = s;
  if (was && was.state !== 'ready' && s.state === 'ready') setTimeout(() => $('#upd-sec .uc')?.classList.add('won'), 30);
  if (s.state === 'connecting') UP.shown = 0;
  if (performance.now() - (UP.ticked || 0) > 700) UP.shown = upWant(s);   // 窗口藏着时动画不跑：直接跳到真实进度
  upSide(); upPaint(); upDraw(); upAnimate(); upPoll();
}
function upPoll() {
  clearTimeout(UP.poll); UP.poll = 0;
  const s = upState();
  if (!EDIT || !s || !(UP_BUSY.includes(s.state) || s.checking)) return;
  if (s.state === 'restarting') return upWaitBack();
  UP.poll = setTimeout(async () => { try { upSet(await api('update')); } catch { upPoll(); } }, 300);
}
/* 重启：旧的后台服务一退，等新的起来（令牌换了），整页刷新成新版本的后台 */
function upWaitBack() {
  if (UP.back) return;
  const t0 = Date.now();
  UP.back = setInterval(async () => {
    try {
      const r = await fetch('/index.html', { cache: 'no-store' }), html = await r.text(), m = /CW_TOKEN = "([^"]+)"/.exec(html);
      if (r.ok && m && m[1] !== window.CW_TOKEN) { clearInterval(UP.back); location.reload(); }
    } catch {}
    if (Date.now() - t0 > 90000) {
      clearInterval(UP.back); UP.back = 0;
      const u = $('#upd-sec .ust'); if (u) u.textContent = '重启未完成，请从桌面重新打开 OpenType';
    }
  }, 800);
}

async function upDo(act) {
  try {
    if (act === 'upd-page') return void await api('update-page');
    const name = { 'upd-check': 'update-check', 'upd-start': 'update-start', 'upd-cancel': 'update-cancel', 'upd-apply': 'update-apply' }[act];
    if (name) upSet(await api(name));
  } catch (e) {
    const u = $('#upd-sec .ua') || $('#upd-sec');
    u?.insertAdjacentHTML('beforeend', `<p class="uerr" role="alert">${esc(e.message)}</p>`);
  }
}
$('#insp').addEventListener('click', e => { const b = e.target.closest('[data-act^="upd-"]'); if (b && !b.disabled) { e.stopPropagation(); upDo(b.dataset.act); } }, true);

/* 侧栏图标：到设置、滚到「更新」、亮一下 */
$('#upd').addEventListener('click', () => {
  go('settings');
  requestAnimationFrame(() => {
    const sec = $('#upd-sec'); if (!sec) return;
    sec.scrollIntoView({ block: 'end', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  });
  const s = upState();
  if (EDIT && s && !s.checking && !UP_BUSY.includes(s.state) && Date.now() / 1000 - (s.checked || 0) > 600) upDo('upd-check');   // 十分钟没查过：顺手查一下
});

/* data.js 重读了（core.js 的 renderTop 调）：没在问客户端时，用里面的版本状态 */
window.UPD = {
  html: upHtml,
  fromData() { if (!UP.poll && !UP.back) { UP.s = DATA.settings.update || null; upSide(); upPaint(); upAnimate(); upPoll(); } },
};
UPD.fromData();

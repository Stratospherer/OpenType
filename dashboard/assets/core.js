/* 后台：数据、换页面（侧栏）、「说过的话」的筛选和按先后排的列表、键盘、每 3 秒重读 data.js；首页在 home.js，时间轴在 timeline.js */
const $ = s => document.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const pad = n => String(n).padStart(2, '0');
const fmt = n => Math.round(n).toLocaleString('zh-CN');
const clock = ts => { const d = new Date(ts * 1000); return pad(d.getHours()) + ':' + pad(d.getMinutes()); };
const dayKey = d => d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
const median = a => { const b = a.slice().sort((x, y) => x - y); return b.length ? b[Math.floor(b.length / 2)] : 0; };
/* 常用应用的叫法（比 exe 里写的更顺口）；不在表里的用客户端从 exe 读出来的名字（data.appinfo），再不行用 exe 名 */
const APP = { 'claude.exe': 'Claude', 'devin.exe': 'Devin', 'wxwork.exe': '企业微信', 'weixin.exe': '微信', 'wechat.exe': '微信', 'qq.exe': 'QQ',
  'dingtalk.exe': '钉钉', 'feishu.exe': '飞书', 'lark.exe': '飞书', 'windowsterminal.exe': '终端', 'msedge.exe': 'Edge', 'chrome.exe': 'Chrome',
  'code.exe': 'VS Code', 'cursor.exe': 'Cursor', 'winword.exe': 'Word', 'notepad.exe': '记事本', 'obsidian.exe': 'Obsidian', 'notion.exe': 'Notion',
  'explorer.exe': '资源管理器', 'searchhost.exe': 'Windows 搜索',
  'wechat.app': '微信', '企业微信.app': '企业微信', 'wecom.app': '企业微信', 'qq.app': 'QQ', 'dingtalk.app': '钉钉', '钉钉.app': '钉钉', 'feishu.app': '飞书', '飞书.app': '飞书', 'lark.app': '飞书',
  'google chrome.app': 'Chrome', 'microsoft edge.app': 'Edge', 'safari.app': 'Safari', 'visual studio code.app': 'VS Code', 'cursor.app': 'Cursor', 'claude.app': 'Claude',
  'chatgpt.app': 'ChatGPT', 'doubao.app': '豆包', 'microsoft word.app': 'Word', 'notes.app': '备忘录', 'textedit.app': '文本编辑', 'terminal.app': '终端', 'finder.app': '访达', 'obsidian.app': 'Obsidian', 'notion.app': 'Notion' };
const info = p => (DATA.appinfo || {})[(p || '').toLowerCase()] || {};
const appName = p => APP[(p || '').toLowerCase()] || info(p).name || (p || '其它').replace(/\.(exe|app)$/i, '');
/* 应用图标：exe 里读出来的；没有、或图片丢了（light.js 里统一换），就画首字 */
const appIcon = (p, cls = '') => {
  const ic = info(p).icon, ch = esc([...appName(p)][0] || '?');
  return ic ? `<img class="aico ${cls}" src="${esc(ic)}" alt="" data-ch="${ch}">` : `<i class="aico ph ${cls}" aria-hidden="true">${ch}</i>`;
};
const ASR = { qwen_asr: 'Qwen3-ASR', sensevoice: 'SenseVoice', fun_asr_nano: 'Fun-ASR-Nano', paraformer: 'Paraformer' };
const isEdit = r => !r.raw || r.role === '改写';     // 选中文字后改的：预设改写不存原文；以前说指令改写的记录 role 是「改写」
const changed = r => r.polished && r.raw && r.raw !== r.out;
const BASE = location.protocol === 'file:' ? '../' : '/rec/';   // 录音路径以运行目录为根（本机服务上在 /rec/ 下）
const EDIT = !!window.CW_TOKEN;                       // 从托盘打开（本机服务）才能改；直接双击打开的只能看
const ED = { word: null, rule: null, preset: null, cap: null, list: null, msg: null };   // 右栏里正在改的东西
const editing = () => ED.word !== null || ED.rule !== null || ED.preset !== null || !!ED.cap
  || (typeof KB !== 'undefined' && (KB.typed != null || KB.st?.ph === 'busy'))      // API Key 那一栏粘了还没存、正在测（keybox.js）
  || !!document.activeElement?.closest?.('#insp input, #insp textarea');
const NARROW = 660;                                   // 「说过的话」这页窄于它：右栏改成盖在上面的一层（和 fit.css 的 @container page 同一条线）
const narrow = () => $('#page').clientWidth <= NARROW;
const railed = () => matchMedia('(max-width: 640px)').matches;   // 侧栏只剩图标（和 fit.css 同一条线）

let DATA = window.CW_DATA || { recent: [], days: {}, hours: Array(24).fill(0), apps: [], hotwords: [], rules: [], settings: { presets: [], shortcuts: [] }, tokens: {}, appinfo: {} };
const S = { q: '', mode: 'all', sel: null, view: 'overview', page: 'home' };   // sel = 选中那句的 ts；view = 右栏在画什么

/* ---------- 筛选：按说话先后，最早的在上、最新的在下 ---------- */
const MODES = [['all', '全部', () => true], ['ai', '整理过', r => changed(r) && !isEdit(r)], ['edit', '改写', r => isEdit(r)], ['audio', '有录音', r => !!r.audio]];
function rows(mode = S.mode) {
  const test = MODES.find(m => m[0] === mode)[2], q = S.q.toLowerCase();
  return DATA.recent.filter(r => test(r) && (!q || (r.out || '').toLowerCase().includes(q) || (r.raw || '').toLowerCase().includes(q)));
}
const byTs = ts => DATA.recent.find(r => r.ts === ts);

/* ---------- 统计、侧栏（状态、数字） ---------- */
function totals() {
  let n = 0, s = 0, c = 0;
  for (const [a, b, cc] of Object.values(DATA.days)) { n += a; s += b; c += cc; }
  return { n, s, c, cpm: s ? n / (s / 60) : 0, saved: Math.max(0, n / (DATA.settings.typing_cpm || 50) * 60 - s) };
}
function renderTop() {
  const St = DATA.settings, asr = ASR[St.asr] || '本地识别';
  $('#status').dataset.tip = `${asr} 在这台电脑上就绪，按 ${tapKey()} 说话`;
  $('#status').innerHTML = `<i></i><span class="st">${asr} 就绪</span>`;
  $('#n-words').textContent = DATA.hotwords.length;
  $('#n-presets').textContent = (St.presets || []).length;
  if ($('#sv')?.hidden !== false) $('#n-boxes').textContent = (St.polish_profiles || []).length || '';   // 整理风格开着时由 styles.js 管
  window.UPD?.fromData();                             // 侧栏左下角的检查更新（update.js）
}

/* ---------- 换页面：首页 / 说过的话 / 热词 / 整理风格 / 改写预设 / 设置 ---------- */
const PAGES = ['home', 'talk', 'dict', 'styles', 'presets', 'settings'];
function go(page) {
  if (!PAGES.includes(page)) page = 'home';
  const from = S.page;
  if (from === 'styles' && page !== 'styles') window.SV?.close();
  S.page = page;
  document.body.dataset.page = page;
  document.body.classList.toggle('pg', ['dict', 'presets', 'settings'].includes(page));   // 这三页画在右栏里，右栏铺满
  document.body.classList.remove('open');
  document.body.classList.add('paging');              // 换页时右栏直接到位：窄的时候它是盖在列表上的一层，不然从热词 / 设置回来会看到它滑出去
  requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.remove('paging')));
  document.querySelectorAll('.nav[data-page]').forEach(b => { const on = b.dataset.page === page; b.classList.toggle('on', on); on ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current'); });
  let out;
  if (page === 'home') { renderHome(); $('#home').scrollTop = 0; }
  else if (page === 'talk') {
    show(S.sel ? 'line' : 'overview', false);
    if (from !== 'talk') { renderList(true); if (S.sel) $('#list .row.sel')?.scrollIntoView({ block: 'center' }); }
  }
  else if (page === 'styles') out = window.SV?.open();
  else { show(page, false); $('#insp').scrollTop = 0; }
  refreshLights();
  return out;
}
document.querySelectorAll('.nav[data-page]').forEach(b => b.addEventListener('click', () => go(b.dataset.page)));

/* ---------- 筛选条 + 列表 ---------- */
function renderFilters() {   // 数字跟着搜索走：显示的是「点了这个能看到几句」
  $('#filters').innerHTML = MODES.map(([k, l]) => `<button class="chip${S.mode === k ? ' on' : ''}" data-mode="${k}">${l}<em>${rows(k).length}</em></button>`).join('')
    + `<span class="live" id="live" data-tip="说完一句，几秒内这里就会出现"><i></i>实时</span>`;
}
const hl = s => { const t = esc(s); if (!S.q) return t; const q = esc(S.q).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); return t.replace(new RegExp(q, 'gi'), m => `<mark>${m}</mark>`); };
function dayTitle(k) {
  const t = new Date(), y = new Date(); y.setDate(y.getDate() - 1);
  if (k === dayKey(t)) return '今天'; if (k === dayKey(y)) return '昨天';
  const d = new Date(k + 'T00:00'); return `${d.getMonth() + 1} 月 ${d.getDate()} 日 · 周${'日一二三四五六'[d.getDay()]}`;
}
/* toEnd：滚到最新（打开、搜索、换筛选）；否则停在原处——人在最底下就跟着新的一句往下走 */
function renderList(toEnd) {
  const rs = rows(), list = $('#list'), fromEnd = list.scrollHeight - list.scrollTop - list.clientHeight, atEnd = toEnd || fromEnd < 40;
  if (!rs.length) { list.innerHTML = `<div class="none">${DATA.recent.length ? '没有找到，换个词试试' : '还没有记录。点进任意输入框，按一下' + tapKey() + ' 说句话'}</div>`; renderTimeline(); return; }
  let html = '', last = '';     // 一天一个 <section>：日期标题只在自己那天里吸顶，下一天的会把它顶走
  for (const r of rs) {
    const k = dayKey(new Date(r.ts * 1000));
    if (k !== last) { const d = DATA.days[k]; html += `${last ? '</section>' : ''}<section class="dg"><div class="day" data-day="${k}"><b>${dayTitle(k)}</b><span>${d ? `${d[2]} 次 · ${fmt(d[0])} 字` : ''}</span></div>`; last = k; }
    html += `<div class="row${r.ts === S.sel ? ' sel' : ''}" role="option" aria-selected="${r.ts === S.sel}" data-ts="${r.ts}">
      <span class="t">${clock(r.ts)}</span><span class="txt">${isEdit(r) ? '<span class="tag">改写　</span>' : ''}${hl(r.out)}</span>
      <span class="m">${appIcon(r.app)}<span class="an">${esc(appName(r.app))}</span></span></div>`;
  }
  html += '</section>';
  if (!S.q && S.mode === 'all' && last !== dayKey(new Date()))     // 今天还没说话：最底下写一句，免得以为最后那句是今天的
    html += `<section class="dg"><div class="day today" data-day="${dayKey(new Date())}"><b>今天</b><span>还没说话 · 按 ${tapKey()} 开始</span></div></section>`;
  list.innerHTML = html;
  list.scrollTop = atEnd ? list.scrollHeight : list.scrollHeight - list.clientHeight - fromEnd;
  renderTimeline();
}
function renderLeft(toEnd) { renderFilters(); renderList(toEnd); }

function show(view, open = view !== 'overview') {   // 右栏画什么：一句话 / 概览（说过的话那页），或者热词 / 预设 / 设置（那三页）
  if (view !== S.view) window.onLeaveView?.();       // 换栏：正在改的（还在等按键的）都放下
  S.view = view;
  document.body.classList.toggle('open', open && S.page === 'talk');   // 窄的时候右栏是盖在列表上的一层，open 才滑出来
  if (view === 'overview') { S.sel = null; document.querySelectorAll('#list .row.sel').forEach(r => { r.classList.remove('sel'); r.setAttribute('aria-selected', 'false'); }); }
  renderInsp();
}
function select(ts, scroll) {
  S.sel = ts;
  document.querySelectorAll('#list .row').forEach(r => { const on = +r.dataset.ts === ts; r.classList.toggle('sel', on); r.setAttribute('aria-selected', on); if (on && scroll) r.scrollIntoView({ block: 'nearest' }); });
  show('line');
}
$('#list').addEventListener('click', e => { const r = e.target.closest('.row'); if (r) select(+r.dataset.ts); });
$('#filters').addEventListener('click', e => { const c = e.target.closest('.chip'); if (c) { S.mode = c.dataset.mode; renderLeft(true); } });
$('#q').addEventListener('input', e => { S.q = e.target.value.trim(); renderLeft(true); });
$('#x').addEventListener('click', () => document.body.classList.remove('open'));

/* ---------- 键盘：Ctrl K 或 / 去搜说过的话；在「说过的话」里 ↑↓ 换一句（↓ 更新、↑ 更早），Esc 退出；时间轴上 ←→ 翻 ---------- */
addEventListener('keydown', e => {
  const typing = !!e.target.closest?.('input, textarea, select, [contenteditable]');   // 在搜索框或右栏的输入框里打字
  if ((e.key === 'k' && (e.ctrlKey || e.metaKey)) || (e.key === '/' && !typing)) { e.preventDefault(); if (S.page !== 'talk') go('talk'); $('#q').focus(); $('#q').select(); return; }
  if (e.key === 'Escape') {
    if (typing && e.target === $('#q') && S.q) { $('#q').value = ''; S.q = ''; renderLeft(true); }
    else if (typing) e.target.blur();
    else if (S.page !== 'talk') return;
    else if (narrow() && document.body.classList.contains('open')) document.body.classList.remove('open');
    else if (S.view !== 'overview') show('overview');
    return;
  }
  if (S.page !== 'talk' || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') || (typing && e.target !== $('#q'))) return;   // 搜索框里 ↑↓ 也换一句
  const rs = rows(); if (!rs.length) return;
  e.preventDefault();
  const i = rs.findIndex(r => r.ts === S.sel), j = i < 0 ? rs.length - 1 : Math.max(0, Math.min(rs.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)));
  select(rs[j].ts, true);
});

/* ---------- 实时：每 3 秒重读 data.js（file:// 不能 fetch，靠重新插 <script>） ---------- */
function refresh(fresh) {
  renderTop(); renderLeft(!fresh); renderHome();
  if ((!fresh || S.view !== 'line') && !(fresh && editing())) renderInsp(fresh);   // 正在看一句（可能在放录音）、正在改东西，就不重画右栏；
  // data.js 更新了（fresh）就悄悄重画，不再放一遍浮上来的动画（不然像整页刷新了一下）
  refreshLights();
}
function poll() {
  const s = document.createElement('script');
  s.src = 'data.js?t=' + Date.now();
  s.onload = s.onerror = () => {
    s.remove();
    if (window.CW_DATA && window.CW_DATA.generated !== DATA.generated) { DATA = window.CW_DATA; refresh(true); $('#live')?.classList.add('ping'); }
  };
  document.head.append(s);
}

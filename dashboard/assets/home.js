/* 首页：今天几号 · 四个数 · 近 30 天每天说了多少 · 快捷键 / 现在用的 / 热词 · 最近说的（至少 5 句，窗口拉高就多放几句）。
   只在首页开着时画（图要量宽度）；每 3 秒重读 data.js 后跟着重画 */
const CH_DAYS = 30;
const RECENT_MIN = 5, RECENT_MAX = 40;     // 最近说的：至少 5 句；窗口拉高了就多放，正好填到窗口底下，最多 40 句
let recentN = RECENT_MIN;

function renderHome() {
  if (S.page !== 'home') return;
  const now = new Date();
  $('#h-title').innerHTML = `${now.getMonth() + 1} 月 ${now.getDate()} 日<span>周${'日一二三四五六'[now.getDay()]}</span>`;
  homeStats(); chart(); homeCards(); homeRecent(); fitRecent();
}

function homeStats() {
  const T = totals(), cpm = DATA.settings.typing_cpm || 50, now = Date.now() / 1000;
  const lat = median(DATA.recent.filter(r => r.raw && r.dur > 0 && now - r.ts < 7 * 86400).map(r => (r.asr_t || 0) + (r.llm_t || 0)));
  const card = (l, v, u, tip) => `<div class="hs-c glass"${tip ? ` data-tip="${esc(tip)}"` : ''}><span>${l}</span><b>${v}<small>${u}</small></b></div>`;
  $('#hs').innerHTML = card('一共说了', fmt(T.n), '字', `${T.c} 次`) + card('说话速度', Math.round(T.cpm), '字/分')
    + card('比打字省下', fmt(T.saved / 60), '分钟', `按每分钟打 ${cpm} 字算`)
    + card('松开到出字', lat ? lat.toFixed(1) : '—', '秒', '最近 7 天的中位数：识别 + 整理');
}

/* 一天一根柱子，上下对称；高度按字数的 0.7 次方（字少的那几天也看得见），具体数字悬停看 */
function chart() {
  const plot = $('#ch-plot'), W = plot.clientWidth, H = plot.clientHeight;
  if (!W || !H) return;
  const t0 = new Date(); t0.setHours(0, 0, 0, 0);
  const days = Array.from({ length: CH_DAYS }, (_, i) => {
    const d = new Date(t0); d.setDate(d.getDate() - (CH_DAYS - 1 - i));
    const v = DATA.days[dayKey(d)] || [0, 0, 0];
    return { d, n: v[0], c: v[2] };
  });
  const mx = Math.max(1, ...days.map(x => x.n)), step = W / CH_DAYS, bw = Math.max(3, Math.min(12, step * .42)), mid = H / 2;
  const md = d => `${d.getMonth() + 1}/${d.getDate()}`;
  const bar = (x, i) => {
    const cx = step * (i + .5);
    if (!x.n) return `<circle class="b" cx="${cx.toFixed(1)}" cy="${mid}" r="1.6"/>`;
    const h = Math.max(bw, Math.pow(x.n / mx, .7) * (H - 4));
    return `<rect class="b" x="${(cx - bw / 2).toFixed(1)}" y="${(mid - h / 2).toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="${(bw / 2).toFixed(1)}"/>`;
  };
  plot.querySelector('.ch-dim').innerHTML = days.map((x, i) => {
    const tip = `${i === CH_DAYS - 1 ? '今天' : `${x.d.getMonth() + 1} 月 ${x.d.getDate()} 日`} · ${x.n ? `${fmt(x.n)} 字 · ${x.c} 次` : '没说话'}`;
    return `<g${i === CH_DAYS - 1 ? ' class="now"' : ''} data-tip="${tip}"><rect class="hit" x="${(step * i).toFixed(1)}" y="0" width="${step.toFixed(1)}" height="${H}"/>${bar(x, i)}</g>`;
  }).join('');
  plot.querySelector('.ch-lit').innerHTML = `<defs>${iridescent('ch-g', W)}</defs><g fill="url(#ch-g)">${days.map((x, i) => x.n ? bar(x, i) : '').join('')}</g>`;
  // 横轴：一周一个日期，最后是「今天」；挤不下就少写几个
  const every = step * 7 < 44 ? 14 : 7, ticks = [];
  for (let i = CH_DAYS - 1; i >= 0; i -= every) ticks.unshift(i);
  $('#ch-x').innerHTML = ticks.map(i => `<span${i === CH_DAYS - 1 ? ' class="now"' : ''} style="left:${(step * (i + .5)).toFixed(1)}px">${i === CH_DAYS - 1 ? '今天' : md(days[i].d)}</span>`).join('');
  const sum = days.reduce((s, x) => s + x.n, 0), on = days.filter(x => x.n).length;
  $('#ch-sum').textContent = sum ? `${fmt(sum)} 字 · 说了 ${on} 天` : '还没说话';
}
new ResizeObserver(() => chart()).observe($('#ch-plot'));

function homeCards() {
  const s = DATA.settings, K = (s.shortcuts && s.shortcuts.length ? s.shortcuts : [{ key: /Mac/.test(navigator.platform) ? 'alt_r' : 'ctrl_r', hold: false }]).slice(0, 2);
  const keys = K.map(k => `<div class="hk"><span class="kk"><kbd>${esc(keyName(k.key))}</kbd></span><span>${k.hold ? '按住说，松开停' : '单击开始 / 结束'}</span></div>`).join('')
    + `<div class="hk"><span class="kk"><kbd>${esc(keyName(s.cancel_key || 'esc'))}</kbd></span><span>放弃这次</span></div>`
    + `<div class="hk"><span class="kk"><kbd>←</kbd><kbd>→</kbd></span><span>说话时换预设</span></div>`;
  const B = s.polish_profiles || [], nb = B.reduce((k, b) => k + (b.apps || []).length, 0);
  const nokey = !s.llm && s.key && !s.key.set;
  const cur = `<dl class="hkv"><dt>整理风格</dt><dd${nokey ? ' data-tip="在「设置」里填上大模型的 API Key 就开了"' : ''}>${s.llm ? esc(styleName(s.polish_style || '')) : nokey ? '没填 Key，没开整理' : '没开整理'}</dd>
    <dt>按软件分</dt><dd${B.length ? ` data-tip="箱子里一共放了 ${nb} 个软件"` : ''}>${B.length ? `${B.length} 个箱子` : '还没分'}</dd>
    ${s.dictate_preset === undefined ? '' /* 旧版客户端导出的数据里没有这项 */ : `<dt>说话预设</dt><dd data-tip="没放进箱子的软件，说话时默认按它改；说话时按 ← → 换">${esc(s.dictate_preset || '不改')}</dd>`}</dl>`;
  const ws = DATA.hotwords.map(parseWord).filter(x => x.w);
  const words = `<b class="hn">${ws.length}<small>个词 · ${DATA.rules.length} 条替换规则</small></b>`
    + (ws.length ? `<p class="hw">${ws.slice(0, 14).map(x => esc(x.w)).join('<i>·</i>')}</p>` : '<p class="hw">还没有热词</p>');
  $('#hc').innerHTML = [['settings', '快捷键', keys], ['styles', '现在用的', cur], ['dict', '热词', words]]
    .map(([p, l, b]) => `<button class="hc-c glass" data-go="${p}"><span class="hl">${l}</span><div class="hb">${b}</div></button>`).join('');
}

function homeRecent() {
  const when = ts => { const d = new Date(ts * 1000), t = dayTitle(dayKey(d)); return t === '今天' ? clock(ts) : t === '昨天' ? '昨天' : `${d.getMonth() + 1}/${d.getDate()}`; };
  const all = DATA.recent.length, n = Math.min(recentN, all);
  $('#hr').innerHTML = DATA.recent.slice(all - n).reverse().map(r => `<div class="row" role="button" tabindex="0" data-ts="${r.ts}">
      <span class="t">${when(r.ts)}</span><span class="txt">${isEdit(r) ? '<span class="tag">改写　</span>' : ''}${esc(r.out)}</span>
      <span class="m">${appIcon(r.app)}<span class="an">${esc(appName(r.app))}</span></span></div>`).join('')
    || `<div class="none">还没有记录。点进任意输入框，按一下 <kbd>${esc(tapKey())}</kbd> 说句话</div>`;
}
/* 窗口拉高 / 拉矮：最近说的那块正好填到窗口底下（空出来的地方放得下几句就多放几句；放不下就少放，最少 5 句） */
function fitRecent() {
  if (S.page !== 'home') return;
  const home = $('#home'), row = $('#hr .row');
  if (!row || !home.clientHeight) return;
  const end = home.lastElementChild.getBoundingClientRect().bottom - home.getBoundingClientRect().top + home.scrollTop;   // 内容画到哪（scrollHeight 最小就是窗口高，量不出空着多少）
  const free = home.clientHeight - end - 2, h = row.offsetHeight || 32;
  const n = Math.max(RECENT_MIN, Math.min(RECENT_MAX, DATA.recent.length, recentN + Math.floor(free / h)));
  if (n !== recentN) { recentN = n; homeRecent(); }
}
new ResizeObserver(() => fitRecent()).observe($('#home'));

$('#home').addEventListener('click', e => {
  const g = e.target.closest('[data-go]'); if (g) return go(g.dataset.go);
  const r = e.target.closest('.row'); if (r) { go('talk'); select(+r.dataset.ts, true); }
});
$('#home').addEventListener('keydown', e => {
  if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('.row')) { e.preventDefault(); e.target.click(); }
});

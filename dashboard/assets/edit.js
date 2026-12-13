/* 右栏里直接改：热词、替换规则、改写预设、快捷键、打字速度、录音条数。只有从托盘打开（本机服务，带令牌）才有 */
async function api(action, body = {}) {
  let res, out;
  try {
    res = await fetch('/api/' + action, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CW-Token': window.CW_TOKEN }, body: JSON.stringify(body) });
    out = await res.json();
  } catch { throw new Error('连不上语音输入：它可能退出了，从托盘重新打开后台试试'); }
  if (!res.ok) throw new Error(out.error || '没改成');
  if (out.hotwords) DATA.hotwords = out.hotwords;
  if (out.rules) DATA.rules = out.rules;
  if (out.hot_removed) DATA.hot_removed = out.hot_removed;
  if (out.settings) DATA.settings = out.settings;
  return out;
}
function say(msg, ok, where) {                          // 写在改的那块旁边（热词 / 规则 / 预设 / 快捷键 / 其它）；右栏重画了也留着，存好了的 1.6 秒后消失
  const x = ED.msg = { msg, ok, where };
  showMsg();
  if (ok) setTimeout(() => { if (ED.msg === x) { ED.msg = null; showMsg(); } }, 1600);
}
function redraw(focus) {
  ED.msg = null; renderInsp(true); renderTop();
  const el = focus && $('#insp ' + focus); if (el) { el.focus(); el.scrollIntoView({ block: 'nearest' }); }
}
const field = n => $(`#insp [name="${n}"]`)?.value ?? '';
async function run(where, fn, done) {
  try { await fn(); done && done(); }
  catch (e) {
    if (where !== 'word' && where !== 'rule') redraw();   // 词 / 规则的框不重画：刚填的字留着，改一下再存
    say(e.message, false, where);
  }
}

/* 换栏 / Esc：正在改的放下；还在等按键的，告诉客户端别等了 */
window.onLeaveView = () => {
  if (ED.cap) api('capture-cancel').catch(() => {});
  Object.assign(ED, { word: null, rule: null, preset: null, cap: null, list: null, reset: false, msg: null });
  KB.st = null; KB.typed = null;
};

/* 换键：客户端拦下你按的下一个键（不交给软件、不开始录音），一次最多等 10 秒。
   按的键不能用（打字要用、已经用着）：就在那一行下面说为什么，接着等你按下一个 */
let capN = 0;
async function capture(slot) {
  if (ED.cap) return;
  const me = ++capN, s = DATA.settings, K = (s.shortcuts || []).map(k => ({ key: k.key, hold: k.hold }));
  let cancel = s.cancel_key || 'esc', key;
  ED.cap = { slot, why: '' }; redraw();
  for (;;) {
    let got;
    try { got = await api('capture', { slot: slot === 'cancel' ? 'cancel' : 'start' }); }
    catch (e) { if (me === capN && ED.cap) { ED.cap = null; redraw(); say(e.message, false, 'keys'); } return; }
    if (me !== capN || !ED.cap) return;                  // 中途取消了（点了取消、换了页）
    if (!got.key) { ED.cap = null; return redraw(); }    // 10 秒没按：放下
    const why = got.ok ? taken(slot, got.key, K, cancel) : badKey(got);
    if (why === '') { ED.cap = null; return redraw(); }  // 按的就是原来那个键
    if (!why) { key = got.key; break; }
    ED.cap.why = why; redraw();
  }
  if (slot === 'cancel') cancel = key;
  else if (slot === 'add') K.push({ key, hold: key === 'x1' || key === 'x2' });
  else K[slot].key = key;
  ED.cap = null;
  await run('keys', () => api('keys', { shortcuts: K, cancel_key: cancel }), () => { redraw(); say(`${slot === 'add' ? '加上了' : '换成了'} ${keyName(key)}`, true, 'keys'); });
}
const badKey = got => { const n = keyName(got.key), w = got.why || '这个键不能用'; return w.startsWith('这个键') ? n + ' ' + w.slice(3) : `${n} 不行。${w}`; };
function taken(slot, key, K, cancel) {                   // 已经用着的键要换一个；'' = 按的就是它自己，null = 能用
  const n = keyName(key);
  if (slot === 'cancel') return key === cancel ? '' : K.some(k => k.key === key) ? `${n} 已经是开始 / 结束键了，换一个` : null;
  if (typeof slot === 'number' && K[slot].key === key) return '';
  if (key === cancel) return `${n} 已经是放弃键了，换一个`;
  return K.some((k, j) => j !== slot && k.key === key) ? `${n} 已经在用了，换一个` : null;
}

$('#insp').addEventListener('click', e => {
  if (!EDIT) return;
  const w = e.target.closest('[data-word]'), r = e.target.closest('[data-rule]'), p = e.target.closest('[data-preset]');
  if (w) { ED.word = w.dataset.word; return redraw('[name="word"]'); }
  if (r) { ED.rule = r.dataset.rule; return redraw('[name="pattern"]'); }
  if (p) { ED.list = (DATA.settings.presets || []).map(x => ({ ...x })); ED.preset = +p.dataset.preset; return redraw('[name="name"]'); }
  const b = e.target.closest('[data-act]'); if (!b) return;
  const act = b.dataset.act;
  if (act === 'cancel') { window.onLeaveView(); return redraw(); }
  // 热词
  if (act === 'word-new') { ED.word = ''; return redraw('[name="word"]'); }
  if (act === 'word-save') return run('word', () => api('word', { word: field('word'), aliases: field('aliases').split(/[,，、|]/).map(x => x.trim()).filter(Boolean), old: ED.word || '' }),
    () => { const n = field('word').trim(); ED.word = null; redraw(); say(`记住了「${n}」`, true, 'word'); });
  if (act === 'word-del') return run('word', () => api('word-del', { word: ED.word }), () => { const n = ED.word; ED.word = null; redraw(); say(`删掉了「${n}」`, true, 'word'); });
  if (act === 'hot-restore') return run('restore', () => api('hot-restore', { id: b.dataset.id }), () => { redraw(); say('恢复了', true, 'restore'); });
  // 规则
  if (act === 'rule-new') { ED.rule = ''; return redraw('[name="pattern"]'); }
  if (act === 'rule-save') return run('rule', () => api('rule', { pattern: field('pattern'), repl: field('repl'), old: ED.rule || '' }), () => { ED.rule = null; redraw(); say('规则存好了', true, 'rule'); });
  if (act === 'rule-del') return run('rule', () => api('rule-del', { pattern: ED.rule }), () => { ED.rule = null; redraw(); say('删掉了这条规则', true, 'rule'); });
  // 预设：改的是 ED.list 这份，存的时候整排发过去
  if (act === 'preset-new') {
    ED.list = (DATA.settings.presets || []).map(x => ({ ...x }));
    ED.list.push({ name: '', ask: '', desc: '', own_desc: '' }); ED.preset = ED.list.length - 1;
    return redraw('[name="name"]');
  }
  if (ED.preset !== null && act.startsWith('preset-')) {
    const L = ED.list, i = ED.preset, cur = L[i];
    cur.name = field('name').trim(); cur.own_desc = field('desc').trim();
    if (cur.ask !== null) cur.ask = field('ask').trim();
    if (act !== 'preset-del' && cur.ask !== null && !cur.ask) return say('写一句要它怎么改', false, 'preset');   // 先查，再挪
    if (act === 'preset-up' || act === 'preset-down') { const j = i + (act === 'preset-up' ? -1 : 1); [L[i], L[j]] = [L[j], L[i]]; ED.preset = j; }
    if (act === 'preset-del') L.splice(i, 1);
    const body = L.map(x => ({ name: x.name, ask: x.ask, desc: x.own_desc || '' }));
    return run('preset', () => api('presets', { presets: body }), () => {
      if (act === 'preset-save' || act === 'preset-del') { ED.preset = null; ED.list = null; }
      else ED.list = (DATA.settings.presets || []).map(x => ({ ...x }));
      redraw(); say(act === 'preset-del' ? '删掉了' : '存好了', true, 'preset');
    });
  }
  // 快捷键
  if (act === 'cap') return capture(b.dataset.slot === 'add' || b.dataset.slot === 'cancel' ? b.dataset.slot : +b.dataset.slot);
  if (act === 'cap-cancel') { api('capture-cancel').catch(() => {}); ED.cap = null; return redraw(); }
  if (act === 'key-mode' || act === 'key-del') {
    const s = DATA.settings, K = (s.shortcuts || []).map(k => ({ key: k.key, hold: k.hold })), i = +b.dataset.i;
    if (act === 'key-mode') { if (K[i].hold === (b.dataset.hold === '1')) return; K[i].hold = b.dataset.hold === '1'; } else K.splice(i, 1);
    return run('keys', () => api('keys', { shortcuts: K, cancel_key: s.cancel_key || 'esc' }), () => { redraw(); say('改好了', true, 'keys'); });
  }
  // 整理风格：点一个现成的就存
  if (act === 'style') {
    const [n, v] = STYLES[+b.dataset.i];
    return run('style', () => api('prefs', { polish_style: v }), () => { redraw(); say(`换成「${n}」了`, true, 'style'); });
  }
  if (act === 'reset') {
    if (!ED.reset) { ED.reset = true; redraw(); setTimeout(() => { if (ED.reset) { ED.reset = false; if (S.view === 'settings') redraw(); } }, 3000); return; }
    ED.reset = false;
    return run('prefs', () => api('reset'), () => { redraw(); say('回到默认了', true, 'prefs'); });
  }
});

/* 打开时先拿一份现在的设置（data.js 可能是上一次导出的，比如客户端刚重启） */
if (EDIT) api('state').then(() => { if (!editing()) { renderTop(); renderInsp(true); } }).catch(() => {});

/* API Key 那一栏（keybox.js）：粘贴 → 认是哪家、测连通 → 连通了才存；状态变了就重画右栏 */
if (EDIT) KB.wire($('#insp'), () => DATA.settings.key || {}, () => { if (S.view === 'settings') redraw(); }, api);

/* 打字速度、录音条数、自己写的整理风格：改完（回车或点别处）就存 */
$('#insp').addEventListener('change', e => {
  const t = e.target.closest('[data-pref]'); if (!t || !EDIT) return;
  const where = { polish_style: 'style', typing_cpm: 'cpm', audio_keep: 'keep' }[t.dataset.pref] || 'prefs';
  run(where, () => api('prefs', { [t.dataset.pref]: t.value }), () => { redraw(); say('存好了', true, where); });
});

/* 输入框里：回车 = 保存（多行的要求框用 Ctrl+回车），Esc = 不改了 */
$('#insp').addEventListener('keydown', e => {
  if (!EDIT) return;
  const form = e.target.closest('.ed');
  if (e.key === 'Enter' && form && (e.target.tagName === 'INPUT' || e.ctrlKey)) { e.preventDefault(); form.querySelector('.btn.pri')?.click(); }
  else if (e.key === 'Escape' && form) { e.preventDefault(); e.stopPropagation(); window.onLeaveView(); redraw(); }
  else if ((e.key === 'Enter' || e.key === ' ') && e.target.matches('[data-word], [data-rule], [data-preset]')) { e.preventDefault(); e.target.click(); }
});

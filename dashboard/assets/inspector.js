/* 右栏：点了什么就看什么——一句话 / 概览 / 热词 / 改写预设 / 设置 */
let seg = 'final';          // 一句话里看「整理后 / 对比 / 原话」，换一句时保留
function renderInsp(quiet) {                         // quiet：改东西时重画，不再放一遍浮上来的动画
  const box = $('#insp'), r = S.view === 'line' && byTs(S.sel);
  box.innerHTML = r ? line(r) : ({ dict, presets, settings }[S.view] || overview)();
  box.dataset.view = r ? 'line' : S.view;
  box.classList.remove('drawn');                     // quiet 也要拿掉：留着的话新换上的每一块都会再浮上来一遍，看着像整页刷新了
  if (!quiet) { void box.offsetWidth; box.classList.add('drawn'); }
  showMsg();
  const d = box.querySelector('.diff');              // 对比：先画出来，再让朱砂线一道道划过去
  if (d) requestAnimationFrame(() => requestAnimationFrame(() => d.classList.add('go')));
  refreshLights();
}

/* 改完的提示（存好了 / 哪里不对）：写在 ED.msg 里，右栏重画了也接着显示（edit.js 的 say） */
function showMsg() {
  document.querySelectorAll('#insp .emsg').forEach(m => { m.textContent = ''; });
  const x = ED.msg, m = x && ($(`#insp .emsg[data-for="${x.where}"]`) || $('#insp .emsg'));
  if (m) { m.textContent = x.msg; m.classList.toggle('ok', !!x.ok); }
}

function line(r) {
  const edit = isEdit(r), preset = edit && !r.raw, d = new Date(r.ts * 1000);
  const said = !edit && r.role && r.role !== '默认' ? r.role : '';     // 说话时按 ← → 选了改写预设：按它改的
  const tabs = preset ? [] : edit ? [['final', '改写后'], ['raw', '你说的指令']] : changed(r) ? [['final', '整理后'], ['diff', '对比'], ['raw', '原话']] : [];
  const s = tabs.some(t => t[0] === seg) ? seg : 'final', a = r.asr_t || 0, b = r.llm_t || 0, t = a + b;
  const body = s === 'raw' ? `<div class="big-t">${esc(r.raw)}</div>`
    : s === 'diff' ? `<div class="big-t diff">${diffHtml(r.raw, r.out)}</div>`
    : `<div class="big-t">${esc(r.out)}</div>`;
  const note = preset ? `<p class="note">选中文字后用「${esc(r.role || '预设')}」改的，选中的原文没有存下来。</p>`
    : edit ? '<p class="note">选中文字后说了一句要求，按要求改的。</p>'
    : !changed(r) && r.polished ? '<p class="note">DeepSeek 看过，觉得不用改。</p>'
    : !r.polished ? '<p class="note">没有交给 DeepSeek，识别出来就直接上屏。</p>' : '';
  return `<div class="ih"><h3>${d.getMonth() + 1} 月 ${d.getDate()} 日 ${clock(r.ts)}</h3><span class="who">${appIcon(r.app)}${esc(appName(r.app))}</span></div>
    ${tabs.length ? `<div class="seg" role="tablist">${tabs.map(([k, l]) => `<button role="tab" aria-selected="${s === k}" class="${s === k ? 'on' : ''}" data-seg="${k}">${l}</button>`).join('')}</div>` : '<div style="height:18px"></div>'}
    ${body}${note}
    <div class="acts"><button class="btn pri" data-act="copy">复制</button>${r.audio ? '<button class="btn" data-act="play">听录音</button>' : ''}</div>
    <div class="lab">${t ? `这一句花了 ${t.toFixed(1)} 秒` : '用时'}</div>
    ${t ? `<div class="timebar"><i style="width:${a / t * 100}%"></i><i class="b" style="width:${b / t * 100}%"></i></div>` : ''}
    <dl class="kv">
      ${preset ? '' : `<dt><i></i>识别 · ${ASR[DATA.settings.asr] || '本机'}</dt><dd>${a.toFixed(2)} 秒</dd>`}
      ${b ? `<dt><i class="b"></i>${edit ? '改写' : said ? esc(said) : '整理'}${r.model ? ' · ' + esc(r.model) : ''}</dt><dd>${b.toFixed(2)} 秒</dd>` : ''}
      ${r.dur ? `<dt>说话时长</dt><dd>${r.dur.toFixed(1)} 秒</dd>` : ''}<dt>字数</dt><dd>${r.n || [...(r.out || '')].length} 字</dd>
      ${r.tok_in ? `<dt>token</dt><dd>${r.tok_in} 进 · ${r.tok_out} 出</dd>` : ''}
      ${r.style ? `<dt>整理风格</dt><dd>${esc(r.style)}</dd>` : ''}${said ? `<dt>改写预设</dt><dd>${esc(said)}（说话时按 ← → 选的）</dd>` : ''}
    </dl>`;
}

function overview() {
  const T = totals(), now = new Date(), today = DATA.days[dayKey(now)] || [0, 0, 0];
  const mon = new Date(now); mon.setDate(mon.getDate() - (mon.getDay() + 6) % 7); mon.setHours(0, 0, 0, 0);
  const week = Object.entries(DATA.days).reduce((s, [k, v]) => s + (new Date(k + 'T00:00') >= mon ? v[0] : 0), 0);
  // 同一个应用的不同进程（企业微信和它的 FlutterPlugins.exe）合成一行；图标用字数最多的那个进程的
  const merged = new Map();
  for (const [p, n, c] of DATA.apps) {
    const k = appName(p), m = merged.get(k) || { p, n: 0, c: 0, top: 0 };
    if (n > m.top) { m.p = p; m.top = n; }
    m.n += n; m.c += c; merged.set(k, m);
  }
  const apps = [...merged.values()].sort((a, b) => b.n - a.n).slice(0, 6), mx = Math.max(1, ...apps.map(a => a.n)), tk = DATA.tokens || {};
  const last = DATA.recent[DATA.recent.length - 1], ld = last && new Date(last.ts * 1000);
  const fixes = last && changed(last) && !isEdit(last) ? diffOps(last.raw, last.out).filter((o, i, a) => o[0] !== '=' && (i === 0 || a[i - 1][0] === '=')).length : 0;
  return `<div class="ih"><h3>概览</h3><span>点左边任意一句看细节</span></div>
    ${last ? `<button class="last" data-last="${last.ts}"><span class="lm">最近一句 · ${dayTitle(dayKey(ld))} ${clock(last.ts)} · ${appIcon(last.app)}${esc(appName(last.app))}</span>
      <span class="lt">${esc(last.out)}</span>${fixes ? `<span class="lc">DeepSeek 改了 ${fixes} 处 · 看对比 →</span>` : ''}</button>` : ''}
    <div class="ov"><div><b>${fmt(today[0])}</b><span>今天 · 字</span></div><div><b>${fmt(week)}</b><span>本周 · 字</span></div><div><b>${fmt(T.c)}</b><span>一共 · 次</span></div></div>
    <div class="lab">文字去了哪里</div>
    <div class="apps">${apps.map(a => `<div class="app-r" data-tip="${a.c} 次"><span class="ap">${appIcon(a.p)}<span>${esc(appName(a.p))}</span></span><div class="meter"><i style="width:${a.n / mx * 100}%"></i></div><em>${fmt(a.n)}</em></div>`).join('') || '<p class="note">还没有数据</p>'}</div>
    <div class="lab">DeepSeek 帮你整理</div>
    <dl class="kv"><dt>整理过</dt><dd>${fmt(DATA.polished || 0)} 句</dd><dt>删掉的口头禅、重复</dt><dd>${fmt(DATA.cleaned || 0)} 字</dd>
      <dt>token</dt><dd>${fmt((tk.in || 0) + (tk.out || 0))}</dd>${tk.in ? `<dt>命中缓存</dt><dd>${Math.round(tk.cache / tk.in * 100)}%（更便宜）</dd>` : ''}</dl>`;
}

const KEY = { ctrl: '左 Ctrl', ctrl_l: '左 Ctrl', ctrl_r: '右 Ctrl', alt_r: '右 Alt', alt_gr: '右 Alt', caps_lock: 'CapsLock', scroll_lock: 'ScrollLock',
  pause: 'Pause', insert: 'Insert', menu: '菜单键', esc: 'Esc', x1: '鼠标后退键', x2: '鼠标前进键',
  shift: 'Shift', shift_l: '左 Shift', shift_r: '右 Shift', alt: 'Alt', alt_l: '左 Alt', cmd: 'Win', cmd_l: 'Win', cmd_r: 'Win', space: '空格', enter: '回车',
  tab: 'Tab', backspace: '退格', delete: 'Delete', up: '↑', down: '↓', left: '←', right: '→', num_lock: 'NumLock', print_screen: 'PrtSc' };   // 后面这些不能当快捷键，换键时按了要说出是哪个

if (/Mac/.test(navigator.platform)) Object.assign(KEY, { alt_r: '右 Option', alt_gr: '右 Option', alt: 'Option', alt_l: '左 Option', ctrl_l: '左 Control', ctrl_r: '右 Control', ctrl: 'Control', cmd: '左 ⌘', cmd_l: '左 ⌘', cmd_r: '右 ⌘', fn: 'fn', backspace: '删除' });   // Mac 键盘上的叫法
const keyName = k => KEY[k] || String(k || '').toUpperCase();
const tapKey = () => keyName(((DATA.settings.shortcuts || []).find(s => !s.hold) || (DATA.settings.shortcuts || [])[0] || { key: /Mac/.test(navigator.platform) ? 'alt_r' : 'ctrl_r' }).key);
const parseWord = l => { const [w, ...al] = l.split('|').map(x => x.trim()); return { w, al: al.filter(Boolean) }; };

function dict() {
  const ws = DATA.hotwords.map(parseWord).filter(x => x.w);
  const size = (w, i) => Math.round(Math.max(13, Math.min(24, 27 - [...w].length * .9)) * (.9 + (i * 37 % 10) / 50));
  const wl = cls => `<div class="wl ${cls}">${ws.map((x, i) => `<span style="--fs:${size(x.w, i)}px"${cls === 'dim' ? ` data-tip="${esc(x.al.length ? `听到「${x.al.join('」「')}」也认成它` : '原样记着')}"${EDIT ? ` data-word="${esc(x.w)}" role="button" tabindex="0"${ED.word === x.w ? ' class="on"' : ''}` : ''}` : ''}>${esc(x.w)}</span>`).join('')}</div>`;
  const rules = DATA.rules.map(l => { const i = l.indexOf(' = '); return [l.slice(0, i).trim(), l.slice(i + 3).trim()]; });
  const cur = ED.word !== null ? ws.find(x => x.w === ED.word) || { w: '', al: [] } : null;   // '' = 加一个新词
  const wordForm = !EDIT ? '' : cur ? `<div class="ed" data-form="word">
      <label>词<input name="word" value="${esc(cur.w)}" maxlength="40" placeholder="比如 Claude" autocomplete="off"></label>
      <label>常被听成<input name="aliases" value="${esc(cur.al.join('，'))}" maxlength="300" placeholder="克劳德，克劳得（用逗号隔开，可不填）" autocomplete="off"></label>
      <div class="row-b"><button class="btn pri" data-act="word-save">保存</button>${cur.w ? '<button class="btn" data-act="word-del">删掉</button>' : ''}<button class="btn" data-act="cancel">取消</button><span class="emsg" data-for="word" role="status"></span></div></div>`
    : `<div class="acts"><button class="btn" data-act="word-new">＋ 加一个词</button><span class="emsg" data-for="word" role="status"></span></div>`;
  const rcur = ED.rule !== null ? (rules.find(([a]) => a === ED.rule) || ['', '']) : null;
  const ruleForm = !EDIT ? '' : rcur ? `<div class="ed" data-form="rule">
      <label>要换掉的<input name="pattern" value="${esc(rcur[0])}" maxlength="120" placeholder="毫安时（可以写正则）" autocomplete="off"></label>
      <label>换成<input name="repl" value="${esc(rcur[1])}" maxlength="120" placeholder="mAh" autocomplete="off"></label>
      <div class="row-b"><button class="btn pri" data-act="rule-save">保存</button>${rcur[0] ? '<button class="btn" data-act="rule-del">删掉</button>' : ''}<button class="btn" data-act="cancel">取消</button><span class="emsg" data-for="rule" role="status"></span></div></div>`
    : `<div class="acts"><button class="btn" data-act="rule-new">＋ 加一条规则</button><span class="emsg" data-for="rule" role="status"></span></div>`;
  return `<div class="ih"><h3>热词</h3><span>${ws.length} 个</span></div>
    <p class="note">听到像它们的，就认成它们。${EDIT ? '点一个词改它，或者加一个新的。' : '把光移过去，悬停一个词，看看它被听错过的样子。'}</p>
    <div class="lab">记住的词</div>
    ${ws.length ? `<div class="words lightable${EDIT ? ' pick' : ''}">${wl('dim')}${wl('lit')}<div class="lens"></div></div>` : '<p class="note">还没有热词</p>'}
    ${wordForm}
    <div class="lab">替换规则 · ${rules.length} 条</div>
    <div class="rules${EDIT ? ' pick' : ''}">${(EDIT ? rules : rules.slice(0, 12)).map(([a, b]) => `<div${EDIT ? ` data-rule="${esc(a)}" role="button" tabindex="0"${ED.rule === a ? ' class="on"' : ''}` : ''}><code title="${esc(a)}">${esc(a)}</code><span>→</span><code>${b ? esc(b) : '（删掉）'}</code></div>`).join('') || '<p class="note">还没有规则</p>'}</div>
    ${ruleForm}
    ${cleaned()}
    <p class="note">${EDIT ? '改完马上生效，存在 hot.txt / hot-rule.txt 里。认错的字改对后全选，选「纠错」预设也会加进来。'
      : '直接改运行目录里的 hot.txt，保存后几秒就生效。认错的字改对后全选，选「纠错」预设也会加进来。从托盘「后台」打开，这里就能直接改。'}</p>`;
}

/* 自动清理掉的热词（客户端 hotclean.py 每天查一遍自动学到的词，学歪了的删掉）：点「恢复」放回去，以后不再删 */
function cleaned() {
  const R = DATA.hot_removed || [];
  if (!R.length) return '';
  const day = ts => { const d = new Date(ts * 1000); return `${d.getMonth() + 1} 月 ${d.getDate()} 日删的`; };
  return `<div class="lab">自动清理掉的 · ${R.length}${slotMsg('restore')}</div>
    <div class="gone">${R.map(r => `<div class="gn" data-tip="${day(r.ts)}"><span class="gw">${r.alias ? `${esc(r.word)}<i>←</i><s>${esc(r.alias)}</s>` : `<s>${esc(r.word)}</s>`}</span>
      <span class="gy">${esc(r.why || '')}</span>${EDIT ? `<button class="btn sm" data-act="hot-restore" data-id="${esc(r.id)}">恢复</button>` : ''}</div>`).join('')}</div>`;
}

function presets() {
  const P = DATA.settings.presets || [], k = tapKey();
  const list = ED.list || P;
  const item = (p, i) => {
    if (!EDIT || ED.preset !== i) return `<div class="pr${EDIT ? ' pick' : ''}" data-i="${i + 1}"${EDIT ? ` data-preset="${i}" role="button" tabindex="0"` : ''}><kbd>${i + 1}</kbd><b>${esc(p.name)}</b><span>${esc(p.ask === null ? '找出改过的词，记进热词' : p.desc)}</span></div>`;
    return `<div class="ed" data-form="preset"><div class="ed-h"><kbd>${i + 1}</kbd><span>按住 <kbd>${esc(k)}</kbd> 再按 ${i + 1}，也是它</span></div>
      <label>名字<input name="name" value="${esc(p.name)}" maxlength="6" placeholder="最多 6 个字" autocomplete="off"></label>
      ${p.ask === null ? '<p class="note">「纠错」不改字：选中你改好的句子用它，会找出当初认错的词，记进热词。</p>'
        : `<label>要它怎么改<textarea name="ask" maxlength="300" rows="3" placeholder="就像你平时会说的那句话，比如：改成正式、礼貌的书面表达">${esc(p.ask || '')}</textarea></label>`}
      <label>说明（显示在胶囊里，可不填）<input name="desc" value="${esc(p.own_desc ?? '')}" maxlength="24" autocomplete="off"></label>
      <div class="row-b"><button class="btn pri" data-act="preset-save">保存</button>
        <button class="btn ico" data-act="preset-up" aria-label="往前挪"${i ? '' : ' disabled'}>↑</button><button class="btn ico" data-act="preset-down" aria-label="往后挪"${i < list.length - 1 ? '' : ' disabled'}>↓</button>
        <button class="btn" data-act="preset-del">删掉</button><button class="btn" data-act="cancel">取消</button><span class="emsg" data-for="preset" role="status"></span></div></div>`;
  };
  return `<div class="ih"><h3>改写预设</h3><span>${P.length} 个</span></div>
    <div class="pearls">${[{ name: '不挑' }, ...P].map((p, i) => `<div class="pearl glass${i ? '' : ' none'}" data-i="${i}"><b>${esc(p.name)}</b></div>`).join('')}</div>
    <p class="note">选中文字，单击 <kbd>${esc(k)}</kbd>，胶囊上方会浮出这排珠子。<span class="nw"><kbd>←</kbd> <kbd>→</kbd> 挑一颗</span>，再按 <kbd>${esc(k)}</kbd>，不用开口。不挑就是普通听写，说的话换掉选中的字。</p>
    <div class="lab">也可以直接按</div>
    <div class="plist">${list.map(item).join('') || '<p class="note">没有预设</p>'}</div>
    ${EDIT && ED.preset === null ? `<div class="acts">${list.length < 9 ? '<button class="btn" data-act="preset-new">＋ 加一个预设</button>' : ''}<span class="emsg" data-for="preset" role="status"></span></div>` : ''}
    <p class="note">选中文字后按住 <kbd>${esc(k)}</kbd> 再按数字，不用说话。${EDIT ? '点一个预设改它；改完马上生效。' : '预设写在 config_client.py 的 edit_presets 里。从托盘「后台」打开，这里就能直接改。'}</p>`;
}

/* 设置：一行一项，不写说明；要解释的放在悬停提示里 */
function settings() {
  const s = DATA.settings;
  const keep = s.audio_keep < 0 ? '不保存' : s.audio_keep ? `保留最近 ${s.audio_keep} 条` : '全部保留';
  const K = s.shortcuts && s.shortcuts.length ? s.shortcuts : [{ key: /Mac/.test(navigator.platform) ? 'alt_r' : 'ctrl_r', hold: false }];
  const head = `<div class="ih"><h3>设置</h3><span>${s.version ? '识别引擎 CapsWriter-Offline ' + esc(s.version) : ''}</span></div>${looks()}`;
  const pick = '<div class="keyrow" data-tip="录音时按 ← → 选预设"><span class="kl">选预设</span><span><kbd>←</kbd> <kbd>→</kbd></span></div>';
  if (!EDIT) {
    const sc = K.map(k => `<dt>${k.hold ? '按住说话' : '开始 / 结束'}</dt><dd><kbd>${esc(keyName(k.key))}</kbd> ${k.hold ? '按住' : '单击'}</dd>`).join('');
    return `${head}
    <div class="lab">快捷键</div>
    <dl class="kv left set">${sc}<dt>放弃这次</dt><dd><kbd>${esc(keyName(s.cancel_key || 'esc'))}</kbd></dd><dt>选预设</dt><dd data-tip="录音时按"><kbd>←</kbd> <kbd>→</kbd></dd></dl>
    ${aiRows(s, `<span data-tip="${CPM_TIP}">${s.typing_cpm || 50} 字/分钟</span>`, keep)}
    ${s.llm ? `<div class="lab">整理风格</div><dl class="kv left set"><dt>默认风格</dt><dd>${esc(styleName(s.polish_style || ''))}</dd></dl>${boxRow(s)}` : ''}
    <p class="note">从托盘「后台」打开，这里就能直接改。</p>
    ${window.UPD ? UPD.html() : ''}`;
  }
  // 换键：等你按新键的那一行亮着；按的键不能用，就在那一行下面说为什么，接着等（edit.js 的 capture）
  const cap = ED.cap, wait = slot => !!cap && cap.slot === slot;
  const chip = (slot, key) => wait(slot) ? `<span class="cap on${cap.why ? ' bad' : ''}" role="status">按下新键…</span>` : `<kbd>${esc(keyName(key))}</kbd>`;
  const box = (slot, row) => wait(slot) ? `<div class="kwait">${row}${cap.why ? `<p class="kerr" role="alert">${esc(cap.why)}</p>` : ''}</div>` : row;
  const stop = '<button class="btn sm" data-act="cap-cancel">取消</button>';
  const rows = K.map((k, i) => box(i, `<div class="keyrow"><span class="kl">${k.hold ? '按住说话' : '开始 / 结束'}</span>${chip(i, k.key)}
      ${wait(i) ? `<span></span>${stop}` : `<span class="mode" role="group" aria-label="怎么按"><button data-act="key-mode" data-i="${i}" data-hold="0" class="${k.hold ? '' : 'on'}" data-tip="按一下开始，再按一下结束">单击</button><button data-act="key-mode" data-i="${i}" data-hold="1" class="${k.hold ? 'on' : ''}" data-tip="按着说，松开结束">按住</button></span>
        <button class="btn sm" data-act="cap" data-slot="${i}">换键</button>${K.length > 1 ? `<button class="btn sm ico" data-act="key-del" data-i="${i}" aria-label="不用这个键" data-tip="不用这个键">×</button>` : ''}`}</div>`)).join('');
  const add = wait('add') ? box('add', `<div class="keyrow"><span class="kl">开始 / 结束</span>${chip('add')}<span></span>${stop}</div>`)
    : K.length < 3 ? '<div class="keyrow"><span></span><button class="lnk" data-act="cap" data-slot="add" data-tip="再设一个开始 / 结束键，比如鼠标侧键，两个都能用">＋ 添加</button></div>' : '';
  return `${head}
    <div class="lab">快捷键${slotMsg('keys')}</div>
    ${rows}${add}
    ${box('cancel', `<div class="keyrow"><span class="kl">放弃这次</span>${chip('cancel', s.cancel_key || 'esc')}<span></span>${wait('cancel') ? stop : '<button class="btn sm" data-act="cap" data-slot="cancel">换键</button>'}</div>`)}
    ${pick}
    ${aiRows(s, `<input class="num" type="number" min="5" max="300" data-pref="typing_cpm" value="${s.typing_cpm || 50}" aria-label="打字速度" data-tip="${CPM_TIP}"> 字/分钟${slotMsg('cpm')}`,
      s.audio_keep < 0 ? keep : `保留最近 <input class="num" type="number" min="0" max="1000" data-pref="audio_keep" value="${s.audio_keep}" aria-label="录音留几条" data-tip="填 0 全部保留"> 条${slotMsg('keep')}`, keyRow(s))}
    ${s.llm ? styleRows(s.polish_style || '') : ''}
    <div class="acts"><button class="btn" data-act="reset" data-tip="快捷键、预设、整理风格、打字速度和录音条数回到默认；热词和箱子不动">${ED.reset ? '再点一下：回到默认' : '回到默认设置'}</button>${slotMsg('prefs')}</div>
    ${window.UPD ? UPD.html() : ''}`;
}
const CPM_TIP = '首页「比打字省下」按这个算';
const slotMsg = where => `<span class="emsg" data-for="${where}" role="status"></span>`;   // 存好了 / 哪里不对，写在这（edit.js 的 say）

/* 外观：三块，点哪块换成哪种（light.js 的 setLook；存在这台电脑的浏览器里，不经过客户端，只能看的后台也能换）。
   每块上面是一张小样，颜色写死，不跟着现在的外观变 */
const LOOK_CARDS = [['dark', '深色'], ['light', '浅色'], ['mono', '黑白']];
function looks() {
  const now = look();
  return `<div class="lab">外观</div><div class="looks" role="radiogroup" aria-label="外观">${LOOK_CARDS.map(([k, n]) =>
    `<button class="lk${k === now ? ' on' : ''}" role="radio" aria-checked="${k === now}" data-set-look="${k}">
      <span class="lk-p lk-${k}" aria-hidden="true"><i class="s"></i><i class="a"></i><i class="b"></i><i class="c"></i></span>
      <span class="lk-t"><b>${n}</b></span></button>`).join('')}</div>`;
}

/* 整理风格：说的话整理成什么样。四个现成的（第三项是悬停提示），也能自己写；空 = 保留口语和散句（原来的样子）。
   第一个「结构清晰」是默认的，文字和 config_client.py 的 polish_style 一字不差 */
const STYLES = [
  ['结构清晰', '整理成有条理的文字，语气和用词跟着用户的原话：删掉口头禅、结巴、重复、改口前的话和说了又不要的话，多余的「然后」「就是」「比如说」都删；修正同音错字；其余不换说法、不压缩。用户说了第一第二、首先其次，或列举了几种、几类、几个要求或步骤（两样也算），就分点：总起句单独一行，每点一行，把「第一」换成「1.」编号，能概括的写成「小标题：内容」；只说一件事就写一段；话长按话题分段，段间空一行；不加粗。', '说法跟着原话，列举的一行一点，话长了分段'],
  ['保留口语', '', '只删口头禅、补标点'],
  ['完整句子', '把零散的口语短句整理成完整、连贯的句子：意思重复的合并，去掉句尾「吧」「啊」「呢」这类语气词，必要时调整语序；语气保持自然，不要变成公文。', '零散的短句整理成完整的句子'],
  ['书面规范', '整理成规范的书面语，可以直接发给同事或写进文档：口语说法换成书面说法（比如「好糊」→「很模糊」），句子完整、用词准确。', '整理成能直接发出去的书面语'],
];
const styleName = v => (STYLES.find(x => x[1] === v) || ['自己写的'])[0];
function styleRows(v) {
  const on = STYLES.find(x => x[1] === v);
  return `<div class="lab">整理风格${slotMsg('style')}</div>
    <div class="keyrow"><span class="kl" data-tip="没放进箱子的软件都用它；不影响改写预设">默认风格</span><span class="mode" role="group" aria-label="整理风格">${STYLES.map(([n, , tip], i) =>
      `<button data-act="style" data-i="${i}" class="${on && on[0] === n ? 'on' : ''}" data-tip="${tip}">${n}</button>`).join('')}${on ? '' : '<button class="on" disabled>自己写的</button>'}</span></div>
    <div class="ed style"><textarea data-pref="polish_style" maxlength="200" rows="3" aria-label="整理风格"
      placeholder="也可以自己写，比如：整理成完整、通顺的句子">${esc(v)}</textarea></div>
    ${boxRow(DATA.settings)}`;
}
/* 按软件分：在「整理风格」里把软件拖进箱子（styles.js），这里只说分了几个、点了过去 */
function boxRow(s) {
  const B = s.polish_profiles || [], n = B.reduce((k, b) => k + (b.apps || []).length, 0);
  return `<div class="keyrow"><span class="kl" data-tip="不同的软件用不同的整理风格">按软件分</span><span class="kn"${B.length ? '' : ' data-tip="所有软件都用上面这个"'}>${B.length ? `${B.length} 个箱子 · ${n} 个软件` : '还没分'}</span></div>`;
}

function aiRows(s, cpm, keep, key = '') {
  const off = s.key && !s.key.set ? (EDIT ? '没开：先填下面的 Key' : '没开：没填大模型的 API Key') : '没开';
  return `<div class="lab">识别与整理</div>
    <dl class="kv left set"><dt>识别</dt><dd><span data-tip="在这台电脑上识别">${ASR[s.asr] || s.asr || '—'}</span></dd><dt>整理</dt><dd>${s.llm ? (s.llm_name ? `<span data-tip="接口回复里说的模型名">${esc(s.llm_name)}</span>` : esc(s.key?.vendor || '开着')) : off}</dd>
      <dt>打字速度</dt><dd>${cpm}</dd></dl>${key}
    <div class="lab">录音与隐私</div>
    <dl class="kv left set"><dt>录音</dt><dd>${keep}</dd><dt>上传</dt><dd><span data-tip="${s.llm ? '只有识别出的文字会发给 DeepSeek 整理，录音不出这台电脑' : '全在这台电脑上'}">${s.llm ? '只传文字' : '不上传'}</span></dd></dl>`;
}

/* API Key：一行输入栏，里面是打了码的 Key；粘贴新的点「保存」，客户端认出是哪家、连通了才存；连不上给「重试」「排查」（keybox.js）。
   别家的模型不在这里一家家适配：「用别家的模型」复制一段话，让用户发给自己电脑上的 AI 助手去配 */
function keyRow(s) {
  const k = s.key || {};
  KB.where = s.home || '';
  return KB.row(k);
}

/* 右栏里的按钮 */
$('#insp').addEventListener('click', e => {
  const l = e.target.closest('[data-last]');
  if (l) { const r = byTs(+l.dataset.last); if (r) { seg = changed(r) && !isEdit(r) ? 'diff' : 'final'; select(r.ts, true); } return; }
  const t = e.target.closest('[data-seg], [data-act]'); if (!t) return;
  if (t.dataset.seg) { seg = t.dataset.seg; renderInsp(); return; }
  const r = byTs(S.sel); if (!r) return;
  if (t.dataset.act === 'copy') { navigator.clipboard?.writeText(r.out).catch(() => {}); t.textContent = '已复制'; setTimeout(() => t.textContent = '复制', 1200); }
  if (t.dataset.act === 'play') {
    const old = $('#insp audio'); if (old) { old.remove(); t.textContent = '听录音'; return; }
    const a = document.createElement('audio'); a.controls = true; a.src = BASE + r.audio.split('/').map(encodeURIComponent).join('/');
    a.setAttribute('aria-label', '录音回放'); t.closest('.acts').after(a); t.textContent = '收起录音'; a.play().catch(() => {});
  }
});
/* 预设：清单和珠子互相点亮 */
$('#insp').addEventListener('pointerover', e => {
  const h = e.target.closest('.pr[data-i], .pearl[data-i]'), i = h ? h.dataset.i : null;
  document.querySelectorAll('#insp [data-i]').forEach(el => el.classList.toggle('hot', el.dataset.i === i));
});

/* 字符级 diff（LCS）：[['=', 'ab'], ['-', 'c'], ['+', 'd']] */
const diffHtml = (a, b) => diffOps(a, b).map(([o, t]) => o === '=' ? esc(t) : o === '-' ? `<del>${esc(t)}</del>` : `<ins>${esc(t)}</ins>`).join('');
function diffOps(a, b) {
  a = [...(a || '')]; b = [...(b || '')];
  if (a.length * b.length > 250000) return [['-', a.join('')], ['+', b.join('')]];
  const n = a.length, m = b.length, dp = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
  const out = [], push = (op, ch) => { const l = out[out.length - 1]; l && l[0] === op ? l[1] += ch : out.push([op, ch]); };
  let i = 0, j = 0;
  while (i < n && j < m) { if (a[i] === b[j]) { push('=', a[i]); i++; j++; } else if (dp[i + 1][j] >= dp[i][j + 1]) push('-', a[i++]); else push('+', b[j++]); }
  while (i < n) push('-', a[i++]); while (j < m) push('+', b[j++]);
  return out;
}

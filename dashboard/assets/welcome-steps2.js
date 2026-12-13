/* 引导的后四步：改写 / 纠错 / 语气 / 完成（写法见 welcome-steps.js 开头） */
const EDIT_OLD = '那个，明天会议改到三点哈';
const pearls = () => `<div class="pearls">${CFG.presets.slice(0, 5).map((p, i) => `<span class="pearl" style="--i:${i}">${esc(p)}</span>`).join('')}</div>`;
const demoPick = () => Math.max(0, CFG.presets.slice(0, 5).indexOf('正式'));

STEPS.push({
  id: 'edit', label: '改写', practice: true,
  stage: () => `<div class="col st-edit"><div class="line"><i class="ear"></i><span class="sent"><span class="old">${esc(EDIT_OLD)}</span><span class="new">会议改到明天下午三点。</span></span></div>${pearls()}</div>`,
  body: () => head('改写：选中，再选一个预设',
    `选中字，${CFG.hold ? '按住' : '单击'} ${kb(CFG.key)}，${kb('←')} ${kb('→')} 选预设，再${CFG.hold ? '松开' : '单击'}就照它改。<br>不选预设就是普通说话：说的话直接换掉选中的字。`)
    + tryBox('', '重新选中', cue('不用开口', `选「${esc(CFG.presets[demoPick()] || '正式')}」试试`, `${kb('→')} 选预设`)),
  idle: () => !CFG.llm ? `改写要先填大模型的 API Key（${NOKEY}），这步可以先跳过`
    : `字已经选好了：${goHow()}，按 ${kb('→')} 选预设`,
  enter() { $('#t').value = EDIT_OLD; reselect(); },
  async demo(w) {
    const s = $('#card .sent'), ps = $('#card .pearls'), all = [...document.querySelectorAll('#card .pearl')], i = demoPick();
    await w(600); s.classList.add('sel'); await w(900);
    ps.classList.add('up'); await w(700);
    for (let j = 0; j <= i; j++) { all.forEach((p, n) => p.classList.toggle('pick', n === j)); await w(420); }
    await w(500); ps.classList.remove('up');
    s.classList.add('swap', 'shine'); await w(2400);
    s.classList.remove('sel', 'swap', 'shine'); all.forEach(p => p.classList.remove('pick')); await w(700);
  },
  async live(e) {
    const s = $('#card .sent'), ps = $('#card .pearls'), ear = $('#card .ear');
    if (e.kind === 'start') {
      const t = $('#t'), sel = document.activeElement === t ? t.value.slice(t.selectionStart, t.selectionEnd) : '';
      ST.before = t.value; ST.preset = '';
      if (sel.trim()) $('#card .old').textContent = clip(sel, 16);
      s.classList.add('sel'); ear.classList.add('on');
      stat('listen', `按 ${kb('←')} ${kb('→')} 选预设，不用开口`);
    }
    if (e.kind === 'tick') ear.style.setProperty('--lv', e.level);
    if (e.kind === 'selection') stat('listen', `读到选中的 ${e.n} 个字：按 ${kb('←')} ${kb('→')} 选预设`);
    if (e.kind === 'circles') {
      ps.innerHTML = e.names.slice(0, 5).map((p, i) => `<span class="pearl" style="--i:${i}">${esc(p)}</span>`).join('');
      void ps.offsetWidth; ps.classList.add('up');          // 先排一次版，圆圈才是弹出来的
    }
    if (e.kind === 'pick') {
      ps.querySelectorAll('.pearl').forEach((p, n) => p.classList.toggle('pick', n === e.i));
      const name = e.i >= 0 && ps.children[e.i] ? ps.children[e.i].textContent : '';
      stat('listen', name ? `选了「${esc(name)}」，${endHow()} ${kb(CFG.key)} 就照它改` : `都不选：就是普通说话，说的话会换掉选中的字`);
    }
    if (e.kind === 'preset') { ST.preset = e.name; ear.classList.remove('on'); stat('busy', `${esc(e.name)}中…`); }
    if (e.kind === 'stop') { ear.classList.remove('on'); ps.classList.remove('up'); stat('busy', '没选预设：当成说话，在认字…'); }
    if (e.kind === 'cancel' && !ST.preset) { s.classList.remove('sel'); ps.classList.remove('up'); ear.classList.remove('on'); stat('warn', '这次放弃了，再试一次？'); resume(); }
    if (e.kind === 'note') {                     // 胶囊上的提示：改写失败 / 结果进了剪贴板 / 纠错记下了词 / 没听清
      ear.classList.remove('on'); ps.classList.remove('up');
      if (/已记住|已经记过/.test(e.text)) stat('done', esc(e.text));
      else if (!ST.preset) stat('warn', `没选预设：录音时按 ${kb('→')} 选一个，不用开口`);
      else stat('warn', /复制/.test(e.text) ? `${esc(e.text)}（这个框应该能直接改，再试一次）` : esc(e.text));
      resume();
    }
    if (e.kind === 'result') {
      ear.classList.remove('on'); ps.classList.remove('up');
      const now = await settle(), got = added(ST.before || '', now);
      if (e.edit && got.trim()) {
        $('#card .new').textContent = clip(got, 22); s.classList.add('swap', 'shine');
        win(`照「${esc(ST.preset || '预设')}」改好了`);
      } else if (e.edit) win('改好了（结果在别的窗口里）');
      else { s.classList.remove('sel'); keepSentence(now, '没选预设，说的话换掉了选中的字（已放回原句）。按 → 选预设，不用开口'); }
    }
  },
});
/* 改写 / 纠错这两步没选预设就开口了：说的话已经换掉了选中的字 —— 记下来给你看，再把原句放回去、选好，方便再试 */
function keepSentence(now, msg) {
  const t = $('#t'); ST.said = now;
  if (t && ST.before != null) { t.value = ST.before; reselect(); }
  stat('warn', esc(msg)); resume();
}

/* 纠错：假装刚才把 DeepSeek 认成了 Deep Sick（页面告诉客户端这句「识别原文」，只在内存里）→ 你改对、全选、选「纠错」 */
const FIX_RAW = '我用 Deep Sick 整理文字', FIX_OLD = 'Deep Sick', FIX_NEW = 'DeepSeek';
const fixPresses = () => (CFG.fixAt >= 0 ? CFG.fixAt + 1 : 1);
const fixHow = () => `${CFG.hold ? '按住' : '单击'} ${kb(CFG.key)}，${fixPresses() > 1 ? `按 ${fixPresses()} 下 ` : ''}${kb('→')} 选「纠错」，再${CFG.hold ? '松开' : '单击'}`;

STEPS.push({
  id: 'fix', label: '纠错', practice: true,
  stage: () => `<div class="col st-fix"><div class="line"><i class="ear"></i><span class="sent">我用 <span class="wrong">${FIX_OLD}</span><span class="right">${FIX_NEW}</span> 整理文字</span></div>
    ${pearls()}<div class="book"><span class="n">+1</span></div></div>`,
  body: () => head('纠错：认错的字，改一次就记住',
    `改对认错的字，全选这句，${fixHow()}。它会对比当初听到的，把这个词记进热词。<br>`
    + `在浏览器、Claude 这类读得到输入框的软件里，改完直接发出去它也会自己记；这一步是手动的办法，哪个软件都能用。`)
    + tryBox('', '全选', cue('不用开口', `把 ${FIX_OLD} 改成 ${FIX_NEW}`, `再选「纠错」`)),
  idle: () => !CFG.llm ? `纠错要先填大模型的 API Key（${NOKEY}），这步可以先跳过`
    : CFG.fixAt < 0 ? '预设里没有「纠错」了：可以在后台「改写预设」里加回来'
    : `改对、全选，再${CFG.hold ? '按住' : '单击'} ${kb(CFG.key)} 选「纠错」`,
  enter() {
    const t = $('#t'); t.value = FIX_RAW;
    api('practice', { raw: FIX_RAW }).catch(() => {});
    const at = FIX_RAW.indexOf(FIX_OLD); t.focus({ preventScroll: true }); t.setSelectionRange(at, at + FIX_OLD.length);   // 认错的词已经选好：直接打字就换掉
  },
  async demo(w) {
    const s = $('#card .sent'), ps = $('#card .pearls'), all = [...document.querySelectorAll('#card .pearl')], bk = $('#card .book'), n = $('#card .book .n');
    await w(700); s.classList.add('fix'); await w(1000);
    s.classList.add('sel'); await w(700);
    ps.classList.add('up'); await w(600);
    for (let j = 0; j < fixPresses(); j++) { all.forEach((p, k) => p.classList.toggle('pick', k === j)); await w(420); }
    await w(400); ps.classList.remove('up'); s.classList.remove('sel');
    await flyTo($('#card .right'), bk); bk.classList.add('bump'); n.classList.add('on'); await w(1800);
    s.classList.remove('fix'); all.forEach(p => p.classList.remove('pick')); bk.classList.remove('bump'); n.classList.remove('on'); await w(600);
  },
  async live(e) {
    const s = $('#card .sent'), ps = $('#card .pearls'), ear = $('#card .ear'), bk = $('#card .book'), n = $('#card .book .n');
    if (e.kind === 'start') {
      const t = $('#t'), sel = document.activeElement === t ? t.value.slice(t.selectionStart, t.selectionEnd) : '';
      ST.preset = ''; ST.fixed = false; ST.before = t.value;
      s.classList.add('fix', 'sel'); ear.classList.add('on');
      stat('listen', !sel.trim() ? '没选中字：先全选这句（' + (/Mac/.test(navigator.platform) ? '⌘A' : 'Ctrl A') + '），再按键'
        : sel.includes(FIX_OLD) ? `「${FIX_OLD}」还没改：改成 ${FIX_NEW} 再试也行，先看看会怎样` : `按 ${fixPresses()} 下 ${kb('→')} 选「纠错」，再${endHow()} ${kb(CFG.key)}`);
    }
    if (e.kind === 'tick') ear.style.setProperty('--lv', e.level);
    if (e.kind === 'circles') {
      ps.innerHTML = e.names.slice(0, 5).map((p, i) => `<span class="pearl" style="--i:${i}">${esc(p)}</span>`).join('');
      void ps.offsetWidth; ps.classList.add('up');
    }
    if (e.kind === 'pick') {
      ps.querySelectorAll('.pearl').forEach((p, k) => p.classList.toggle('pick', k === e.i));
      const name = e.i >= 0 && ps.children[e.i] ? ps.children[e.i].textContent : '';
      stat('listen', name === '纠错' ? `选好了，${endHow()} ${kb(CFG.key)}` : name ? `这是「${esc(name)}」，再按 ${kb('→')} 换到「纠错」` : `按 ${kb('→')} 选「纠错」`);
    }
    if (e.kind === 'preset') { ST.preset = e.name; ear.classList.remove('on'); ps.classList.remove('up'); stat('busy', e.name === '纠错' ? '在找你改了哪个词…' : `${esc(e.name)}中…`); }
    if (e.kind === 'stop') { ear.classList.remove('on'); ps.classList.remove('up'); }
    if (e.kind === 'cancel' && !ST.preset) { s.classList.remove('sel'); ear.classList.remove('on'); ps.classList.remove('up'); stat('warn', '这次放弃了，再试一次？'); resume(); }
    if (e.kind === 'fixed') {
      ST.fixed = true; s.classList.remove('sel');
      if (e.status === 'saved') {
        $('#card .right').textContent = clip(e.words.join('、'), 14);
        flyTo($('#card .right'), bk).then(() => { bk.classList.add('bump'); n.textContent = e.new ? '+1' : '✓'; n.classList.add('on'); });
        win(e.new ? `记住了「${esc(e.words.join('、'))}」，下次就认对了（后台「热词」里能删）` : `「${esc(e.words.join('、'))}」之前就记过了`);
      } else {
        stat('warn', { nothing: `没看出改了哪个词：把「${FIX_OLD}」改成 ${FIX_NEW} 再试`, no_source: '没找到这句话当初的识别记录：重新打开这步再试' }[e.status] || '纠错出错了，再试一次');
        resume();
      }
    }
    if (e.kind === 'note' && !ST.fixed && (!ST.preset || ST.preset === '纠错')) {   // 没开大模型 / 没读到选中的字 / 没选圆圈又没说话
      stat('warn', ST.preset ? esc(e.text) : '这步不用开口：按 → 选「纠错」再结束'); resume();
    }
    if (e.kind === 'result') {                   // 选成了别的预设，或者没选就开口了：选中的句子被换掉了，放回去
      ear.classList.remove('on'); s.classList.remove('sel');
      keepSentence(await settle(), ST.preset ? `选成了「${ST.preset}」（已放回原句）：这步要选「纠错」`
        : '没选预设，说的话换掉了选中的字（已放回原句）。按 → 选「纠错」，不用开口');
    }
  },
});

/* 语气：引导里放两个做好的箱子（聊天 / 工作）和四个假软件。把软件拖进箱子（按一下也行），再说一句话：
   下面框里是没放进箱子的软件里打出的样子（默认风格），两个箱子底下是同一句话按各自的语气整理出来的（api('tone')，不上屏、不记历史）
   箱子和软件都只在这个页面里；摆在哪记在 TONE 里，stage() 照它画（开始录音时整块重画也不会丢） */
const TONE_SAID = '这个方案不行，赶紧改';
const TONE_BOXES = [   // 风格是试出来的（_scratch/welcome_v3/tone_try.py）：写得太温和，两个箱子整理出来几乎一样
  { name: '聊天', hint: '轻松，带语气词', style: '跟朋友聊天：口语、轻松，句尾带个「哈」「啦」「呀」这类语气词，不加句号', eg: '这个方案不行呀，赶紧改啦' },
  { name: '工作', hint: '礼貌、委婉', style: '发给同事或客户：礼貌、委婉，用「您」「麻烦」「请」（说的是一群人就用「大家」），把命令改成商量的口气，不加原话里没有的内容',
    eg: '这个方案可能不太行，麻烦您尽快改一下。' },
];
const FAKE_APPS = [['chat', '聊聊'], ['mail', '邮箱'], ['doc', '文档'], ['ai', 'AI 助手']];
const svg = d => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const TILE = {
  chat: svg('<path d="M5 6.5h14a1.5 1.5 0 0 1 1.5 1.5v7a1.5 1.5 0 0 1-1.5 1.5h-7l-4 3v-3H5A1.5 1.5 0 0 1 3.5 15V8A1.5 1.5 0 0 1 5 6.5Z"/>'),
  mail: svg('<rect x="3.5" y="6" width="17" height="12.5" rx="2"/><path d="m4.5 7.5 7.5 6 7.5-6"/>'),
  doc: svg('<path d="M7 3.5h7l4 4v13H7Z"/><path d="M9.5 11.5h6M9.5 14.5h6M9.5 17.5h4"/>'),
  ai: svg('<path d="M12 4.5 13.6 9l4.4 1.6-4.4 1.6L12 16.7l-1.6-4.5L6 10.6 10.4 9Z"/><path d="M18 15.5l.7 1.8 1.8.7-1.8.7-.7 1.8-.7-1.8-1.8-.7 1.8-.7Z"/>'),
};
const TONE = { at: {}, outs: null, wait: false, fresh: false, eg: false, dragAt: 0 };   // at：软件 → 第几个箱子（没放进去就没有这一项）
const toneIn = i => FAKE_APPS.filter(([k]) => TONE.at[k] === i);
const toneReady = () => TONE_BOXES.every((_, i) => toneIn(i).length);
const appBtn = ([k, n]) => `<button class="app" type="button" data-k="${k}" aria-label="软件「${esc(n)}」${TONE.at[k] >= 0 ? `，在「${esc(TONE_BOXES[TONE.at[k]].name)}」箱子里` : ''}：拖进箱子，或者按一下换箱子"><span class="ic">${TILE[k]}</span><small>${esc(n)}</small></button>`;

STEPS.push({
  id: 'tone', label: '语气', practice: true,
  stage: () => `<div class="st-tone"><div class="apps">${FAKE_APPS.filter(([k]) => !(TONE.at[k] >= 0)).map(appBtn).join('')}</div>
    <div class="bxs">${TONE_BOXES.map((b, i) => `<div class="bx${TONE.wait ? ' wait' : ''}${TONE.fresh ? ' fresh' : ''}" data-i="${i}">
      <div class="bx-in">${toneIn(i).map(appBtn).join('')}</div><div class="bx-nm"><b>${esc(b.name)}</b><small>${esc(b.hint)}</small></div>
      <p class="out" aria-live="polite">${TONE.outs ? esc(TONE.outs[i]) : ''}</p></div>`).join('')}</div></div>`,
  body: () => head('语气：每个软件一种',
    `同一句话，发给朋友和发给同事，语气不一样。上面两个箱子是做好的：把软件拖进去，再说一句话，看两个箱子各打出什么。`)
    + tryBox('说完，这里是没放进箱子的软件里打出的样子', '', cue('试着说', `「${TONE_SAID}」`, '说别的也行')),
  idle: () => !toneReady() ? '把上面的软件拖进箱子（按一下也行），两个箱子都放一个'
    : !CFG.llm ? `上面是示例：要用你说的话试，得先填大模型的 API Key（${NOKEY}）`
    : `点一下框里，${goHow()}，说一句话`,
  enter() {
    TONE.at = {}; TONE.outs = null; TONE.wait = TONE.fresh = TONE.eg = false; restage();
    const inner = $('#card .inner');
    inner.addEventListener('pointerdown', toneDown);
    inner.addEventListener('click', toneClick);
    $('#t').focus({ preventScroll: true });
  },
  async demo(w) {                                // 还没动过：一颗半透明的图标飘进第一个箱子，提示能拖
    if (FAKE_APPS.some(([k]) => TONE.at[k] >= 0) || TONE.outs) { await w(60000); return; }
    await w(1100);
    await ghost($('#card .apps .app'), $('#card .bx[data-i="0"] .bx-in'));
    await w(2600);
  },
  async live(e) {
    const t = $('#t');
    if (e.kind === 'start') {
      if (document.activeElement !== t) t.focus({ preventScroll: true });   // 刚点过软件：焦点拉回框里，字才粘得进来
      ST.before = t.value;
      stat('listen', `在听…说完${endHow()} ${kb(CFG.key)}`);
    }
    if (e.kind === 'stop') stat('busy', CFG.llm ? '在认字、整理…' : '在认字…');
    if (e.kind === 'cancel') { stat('warn', e.by === 'user' ? '这次放弃了，再试一次？' : `太短了，没录上：说完一句再${endHow()}`); resume(); }
    if (e.kind === 'note' && /没听清|失败/.test(e.text)) { stat('warn', esc(e.text)); resume(); }
    if (e.kind !== 'result') return;
    const got = added(ST.before || '', await settle()).trim();
    if (!got) { stat('warn', '没打进下面的框里：点一下框，再说一次'); return resume(); }
    if (!CFG.llm) return stat('warn', `要看两种语气，得先填大模型的 API Key（${NOKEY}）`);
    TONE.wait = true; TONE.outs = null; TONE.eg = false; restage();
    stat('busy', '在按两个箱子的语气各整理一遍…');
    let outs;
    try {
      outs = (await api('tone', { text: got, styles: TONE_BOXES.map(b => b.style) })).outs;
    } catch (err) {
      TONE.wait = false; if (STEPS[cur]?.id === 'tone') { restage(); stat('warn', esc(err.message || '整理失败，再试一次')); }
      return;
    }
    TONE.wait = false; TONE.outs = outs;
    if (STEPS[cur]?.id !== 'tone') return;
    TONE.fresh = true; restage(); TONE.fresh = false;
    win('同一句话，两种语气。真的箱子在后台「整理风格」里建');
  },
});

/* 拖：按下记住位置，挪过 4 像素才算拖（不然是「按一下」，交给 click 换箱子）；松手在哪个箱子上就放进哪个，拖回上面那排就拿出来 */
let toneDrag = null;
const toneBoxAt = (x, y) => [...document.querySelectorAll('#card .st-tone .bx')].find(b => { const r = b.getBoundingClientRect(); return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom; });
function toneDown(e) {
  const b = e.target.closest('.st-tone .app');
  if (!b || e.button !== 0) return;
  e.preventDefault();                            // 不抢焦点：说话时字要粘进下面的框
  stopDemo();
  toneDrag = { b, k: b.dataset.k, x: e.clientX, y: e.clientY, moved: false };
  try { b.setPointerCapture(e.pointerId); } catch {}     // 拖出按钮也收得到 move / up
  b.addEventListener('pointermove', toneMove);
  b.addEventListener('pointerup', toneUp);
  b.addEventListener('pointercancel', toneUp);
}
function toneMove(e) {
  const d = toneDrag; if (!d) return;
  const dx = e.clientX - d.x, dy = e.clientY - d.y;
  if (!d.moved && Math.hypot(dx, dy) < 4) return;
  d.moved = true; d.b.classList.add('drag');
  d.b.style.transform = `translate(${dx}px, ${dy}px) rotate(${Math.max(-8, Math.min(8, dx * .05)).toFixed(1)}deg) scale(1.08)`;
  const over = toneBoxAt(e.clientX, e.clientY);
  document.querySelectorAll('#card .st-tone .bx').forEach(x => x.classList.toggle('over', x === over));
}
function toneUp(e) {
  const d = toneDrag; toneDrag = null;
  if (!d || !d.moved) return;
  TONE.dragAt = performance.now();               // 松手后浏览器还会补一个 click：别当成「按一下」
  const over = toneBoxAt(e.clientX, e.clientY), row = $('#card .st-tone .apps')?.getBoundingClientRect();
  const inRow = row && e.clientY <= row.bottom + 6;
  const to = over ? +over.dataset.i : inRow ? -1 : (TONE.at[d.k] ?? -1);   // 松在别处：回原来的地方
  tonePlace(d.k, to, d.b.getBoundingClientRect());
}
function toneClick(e) {                          // 按一下（鼠标或键盘）：不在箱子里 → 第一个箱子 → 第二个 → 拿出来
  const b = e.target.closest('.st-tone .app');
  if (!b || performance.now() - TONE.dragAt < 350) return;
  stopDemo();
  const now = TONE.at[b.dataset.k] ?? -1, to = now + 1 >= TONE_BOXES.length ? -1 : now + 1;
  tonePlace(b.dataset.k, to, b.getBoundingClientRect(), e.detail === 0);
}
function tonePlace(k, to, from, keyboard = false) {
  if (to >= 0) TONE.at[k] = to; else delete TONE.at[k];
  if (!CFG.llm && toneReady() && !TONE.outs) { TONE.outs = TONE_BOXES.map(b => b.eg); TONE.eg = TONE.fresh = true; }   // 没 Key：给看示例
  restage(); TONE.fresh = false;
  const b = $(`#card .st-tone .app[data-k="${k}"]`);
  if (b && from && !CALM) {                      // 从松手的地方弹到新位置
    const r = b.getBoundingClientRect();
    b.animate([{ transform: `translate(${from.left - r.left}px, ${from.top - r.top}px) scale(${(from.width / r.width).toFixed(3)})` }, { transform: 'none' }],
      { duration: 420, easing: 'cubic-bezier(.34, 1.4, .64, 1)' });
  }
  const bx = to >= 0 && $(`#card .st-tone .bx[data-i="${to}"]`);
  if (bx) { bx.classList.add('has'); setTimeout(() => bx.classList.remove('has'), 520); }
  if (keyboard && b) b.focus({ preventScroll: true });
  if (TONE.eg && toneReady() && !DONE.has('tone')) win('上面是示例。填了大模型的 API Key，就是你说的话按两个箱子各整理一遍');
  else if (!ST.won) idle();
}
function ghost(from, into) {                     // 演示用：一颗半透明的图标沿弧线飘进箱子（真的那颗不动）
  const st = $('#card .st-tone');
  if (CALM || !from || !into || !st) return nap(0);
  const s = st.getBoundingClientRect(), a = from.getBoundingClientRect(), b = into.getBoundingClientRect();
  const g = from.cloneNode(true);
  g.className = 'app ghost'; g.removeAttribute('aria-label'); g.setAttribute('aria-hidden', 'true'); g.tabIndex = -1;
  Object.assign(g.style, { left: a.left - s.left + 'px', top: a.top - s.top + 'px', width: a.width + 'px' });
  st.append(g);
  const dx = b.left + b.width / 2 - (a.left + a.width / 2), dy = b.top + b.height / 2 - (a.top + a.height / 2);
  const an = g.animate([{ transform: 'none', opacity: 0 }, { transform: 'scale(1.06)', opacity: .75, offset: .15 },
    { transform: `translate(${dx * .5}px, ${dy * .5 - 28}px) rotate(8deg)`, opacity: .75, offset: .55 }, { transform: `translate(${dx}px, ${dy}px) scale(.86)`, opacity: 0 }],
    { duration: 1400, easing: 'ease-in-out' });
  return an.finished.then(() => g.remove(), () => g.remove());
}

STEPS.push({
  id: 'done', label: '完成',
  stage: () => `<div class="st-done">${mascot('big enter')}
    <div class="win glass"><header>${mascot()}OpenType · 后台</header><p></p><p></p><p></p>
      <svg viewBox="0 0 200 26" preserveAspectRatio="none" aria-hidden="true"><path d="${wave()}" fill="none" stroke="currentColor" stroke-width="1.6" vector-effect="non-scaling-stroke"/></svg></div>
    <div class="bar"><i></i><i></i>${mascot('tray')}<small>${new Date().toTimeString().slice(0, 5)}</small></div><i class="ptr"></i></div>`,
  body: () => head('都会了',
    `以后点一下右下角托盘里的这个图标，就能打开后台：说过的话、热词、整理风格、预设、快捷键都在那，能直接改。右键菜单里的「新手引导」能再看一遍这里。`)
    + `<ul class="recap" data-in style="--i:3">${STEPS.filter(s => s.practice).map(s => `<li class="${DONE.has(s.id) ? 'ok' : ''}"><i></i>${esc(s.label)}</li>`).join('')}</ul>
    ${wkey(true)}<button class="dash" id="dash" type="button" data-in style="--i:5">打开后台看看</button>`,
  enter() {
    $('#dash').addEventListener('click', () => api('open-dash').then(() => { $('#dash').textContent = '后台打开了'; }, () => { $('#dash').textContent = '没打开：点托盘图标试试'; }));
    setTimeout(glint, 350);
  },
  async demo(w) {
    const st = $('#card .st-done'), p = $('#card .ptr'), t = $('#card .bar .mascot'), win = $('#card .win');
    await w(300);                                // 等字体、版面排好再量托盘图标在哪
    const a = st.getBoundingClientRect(), b = t.getBoundingClientRect();
    p.style.transition = 'none'; p.style.transform = `translate(${a.width * .55}px, ${a.height * .35}px)`; p.classList.add('on'); await w(700);
    p.style.transition = ''; p.style.transform = `translate(${b.left - a.left + b.width * .45}px, ${b.top - a.top + b.height * .4}px)`; await w(900);
    t.classList.add('lit'); p.animate([{ scale: 1 }, { scale: .82 }, { scale: 1 }], 220); await w(200);
    win.classList.add('on'); await w(2600);
    win.classList.remove('on'); t.classList.remove('lit'); await w(900);
  },
});
/* 最后一步填 API Key：和后台「设置」里那一栏一样（keybox.js）：粘贴 → 认是哪家、测连通 → 连通了才存；连不上给「重试」「排查」 */
const wkey = (anim = false) => `<div class="wkey"${anim ? ' data-in style="--i:4"' : ''}>
    <p class="wk-h">${CFG.llm ? `整理用的是 ${esc(CFG.model || CFG.key?.vendor || '大模型')}，想换就粘贴新的 Key` : '最后一步：填上大模型的 API Key，说的话才会被整理，改写、纠错、语气也才能用'}</p>
    ${KB.row(CFG.key || {})}</div>`;
function wave() {                                // 后台里那条声纹：随手画一段起伏
  let d = 'M0 13';
  for (let x = 4; x <= 200; x += 4) d += ` L${x} ${(13 + Math.sin(x * .19) * Math.sin(x * .043) * 10).toFixed(1)}`;
  return d;
}

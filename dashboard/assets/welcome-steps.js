/* 引导的前四步：你好 / 说话 / 放弃 / 换预设（后四步在 welcome-steps2.js）
   每一步：stage() 上半的小舞台，body() 下半的字和「试一试」，demo(w) 没在录音时循环演示，live(e) 你真的按了键时跟着动
   practice：这一步要你真的做一次，做到了 win() */
const STEPS = [];
const kb = k => `<kbd>${esc(k)}</kbd>`;
const startHow = () => CFG.hold ? `按住 ${kb(CFG.key)} 说话，说完松开` : `单击 ${kb(CFG.key)} 开始，说完再单击`;
const endHow = () => CFG.hold ? '松开' : '再单击';
const goHow = () => CFG.hold ? `按住 ${kb(CFG.key)} 说` : `单击 ${kb(CFG.key)} 开始`;
const head = (title, lead) => `<h2 data-in style="--i:1">${title}</h2><p class="lead" data-in style="--i:2">${lead}</p>`;
/* 「试一试」上面那行：要说的话（或「不用开口」）写在这里，醒目；框里只放淡淡的一句提示 */
const cue = (label, text, hint = '') => `<div class="cue"><span class="cl">${label}</span><span class="ct">${text}</span>${hint ? `<span class="ch">${hint}</span>` : ''}</div>`;
const tryBox = (ph, resel = '', top = '') => `<div class="try" data-in style="--i:3">${top}<div class="box"><textarea id="t" spellcheck="false" placeholder="${esc(ph)}"></textarea>${resel ? `<button class="resel" id="resel" type="button">${esc(resel)}</button>` : ''}</div>
  <div class="stat" id="stat" role="status"></div></div>`;
const SAY_LINE = '嗯，那个，明天下午三点开会', ESC_LINE = '今天的会改到……';
const NOKEY = '最后一步就能填';   // 没填 Key 的那几步：去哪填（完成那一步有填 Key 的那一栏，见 welcome-steps2.js）
const CN = ['零', '一', '两', '三', '四', '五', '六', '七', '八', '九', '十'];
const cn = n => CN[n] || String(n);
const GLYPHS = ['你好', '开会', '记得', '谢谢', '好的', '明天见', '收到', '嗯…', 'OK', '早'];
function glyphs(stage, n = 3) {                  // 图标旁边飘出几个刚「说」出来的字
  if (!stage || CALM) return;
  for (let i = 0; i < n; i++) setTimeout(() => {
    const g = document.createElement('span'); g.className = 'glyph'; g.textContent = GLYPHS[Math.random() * GLYPHS.length | 0];
    const a = Math.random() * Math.PI * 2, r = 120 + Math.random() * 60;
    g.style.setProperty('--gx', `calc(-50% + ${Math.cos(a) * r}px)`); g.style.setProperty('--gy', `calc(-50% + ${Math.sin(a) * r * .55}px)`);
    stage.append(g); setTimeout(() => g.remove(), 2300);
  }, i * 260);
}

STEPS.push({
  id: 'hi', label: '你好',
  stage: () => `<div class="row st-hi">${mascot('enter')}</div>`,
  body: () => head('你好，我是 OpenType',
    `在任何能打字的地方，说话就能出字。识别在这台电脑上做${CFG.llm ? '，大模型再帮你删掉口头禅、补好标点，说了几件事还会分点列好' : ''}。<br>`
    + (n => p => `接下来${cn(n)}步，${p === n ? '每步都让你真的试一次' : `其中${cn(p)}步要你真的试一次`}，两分钟就好。`)(STEPS.length - 2)(STEPS.filter(s => s.practice).length))
    + '<div class="chip" id="chip" data-in style="--i:3"><i></i><span></span></div>',
  enter() { chip(); $('#card .mascot').addEventListener('click', () => { glyphs($('#card .stage'), 4); }); },
  demo: async w => { await w(1800); glyphs($('#card .stage')); await w(2600); },
  live(e) {
    const m = $('#card .mascot'); if (!m) return;
    if (e.kind === 'start') m.classList.add('ear');
    if (e.kind === 'tick') m.style.setProperty('--lv', e.level);
    if (['stop', 'cancel'].includes(e.kind)) m.classList.remove('ear');
    if (e.kind === 'result') glyphs($('#card .stage'), 5);
    if (e.kind === 'link') chip();
  },
});
function chip() {                                // 识别引擎好了没有
  const c = $('#chip'); if (!c) return;
  const ready = LIVE.on && LIVE.engine;
  c.classList.toggle('ready', !!ready);
  c.querySelector('span').textContent = LIVE.on === false ? '没连上 OpenType：从托盘菜单「新手引导」重新打开'
    : ready ? '识别引擎好了，随时可以说' : '识别引擎还在准备，第一次要等一会儿…';
}

STEPS.push({
  id: 'say', label: '说话', practice: true,
  stage: () => `<div class="row">${keycap(CFG.key)}${capsule()}${mini()}</div>`,
  body: () => head(CFG.hold ? '说话：按住说，松开就出字' : '说话：单击开始，再单击结束',
    `${startHow()}。屏幕下方会出现一颗胶囊，认出来的字投在它上面；说完整句一次打在光标那里。平时怎么说就怎么说${CFG.llm ? '，口头禅会被删掉，标点也会补上' : ''}。`)
    + tryBox('说完，字会出现在这里', '', cue('试着说', `「${SAY_LINE}」`, CFG.llm ? '「嗯」「那个」会被删掉' : '')),
  idle: () => CFG.hold ? `点一下框里，按住 ${kb(CFG.key)} 说上面那句，说完松开` : `点一下框里，单击 ${kb(CFG.key)}，说上面那句，再单击`,
  async demo(w) {
    const k = $('#card .kc'), c = $('#card .wcap'), m = $('#card .mini');
    await w(700);
    await press(k); k.classList.add('hot'); if (CFG.hold) k.classList.add('down');
    cstate(c, 'talk'); await w(500);
    project(c, '嗯，那个，'); await w(900);
    project(c, '明天下午三点开会'); await w(1100);
    k.classList.remove('hot', 'down'); if (!CFG.hold) await press(k);
    cstate(c, 'busy'); unproject(c); await w(900);
    cstate(c, 'won'); paste(m, '明天下午三点开会。'); await w(2200);
    cstate(c); wipe(m); await w(500);
  },
  async live(e) {
    const k = $('#card .kc'), c = $('#card .wcap'), m = $('#card .mini');
    if (e.kind === 'start') {
      press(k); k.classList.add('hot'); if (CFG.hold) k.classList.add('down');
      cstate(c, 'live'); listening(c); ST.before = $('#t').value;
      stat('listen', `在听…认出来的字投在屏幕下方的胶囊上，说完${endHow()} ${kb(CFG.key)}`);
    }
    if (e.kind === 'tick') clevel(c, e.level);
    if (e.kind === 'stop') { k.classList.remove('hot', 'down'); cstate(c, 'busy'); unproject(c); stat('busy', CFG.llm ? '在认字、整理…' : '在认字…'); }
    if (e.kind === 'cancel') {
      cstate(c); unproject(c); k.classList.remove('hot', 'down');
      stat('warn', e.by === 'user' ? '这次放弃了（下一步就讲它）。再试一次？' : `太短了，没录上：说完一句再${endHow()}`); resume();
    }
    if (e.kind === 'note' && /没听清/.test(e.text)) { cstate(c); unproject(c); stat('warn', '没听清：离麦克风近一点，再说一次'); resume(); }
    if (e.kind === 'result') {
      cstate(c, 'won');
      const got = added(ST.before || '', await settle());
      if (got.trim()) paste(m, clip(got, 18));
      win(got.trim() ? `打出来了，${e.n || [...got.trim()].length} 个字` : '打出来了（在另一个窗口里）');
    }
  },
});

STEPS.push({
  id: 'esc', label: '放弃', practice: true,
  stage: () => `<div class="row">${keycap(CFG.key, 'sm')}${capsule('<span class="tag">什么都没打出来</span>')}${keycap(CFG.cancel, 'esc')}</div>`,
  body: () => head(`说错了？按 ${esc(CFG.cancel)}`,
    `说到一半按 ${kb(CFG.cancel)}，这一句就丢掉，一个字都不会打出来。${CFG.llm ? '在认字、整理的时候按也来得及。' : ''}`)
    + tryBox('放弃了，这里就什么都不会出现', '', cue('试着说', `「${ESC_LINE}」`, `说到一半按 ${kb(CFG.cancel)}`)),
  idle: () => `${CFG.hold ? '按住' : '单击'} ${kb(CFG.key)}，说上面那句，说到一半按 ${kb(CFG.cancel)}`,
  async demo(w) {
    const [k, x] = document.querySelectorAll('#card .kc'), c = $('#card .wcap'), t = $('#card .tag');
    await w(700);
    await press(k); k.classList.add('hot'); cstate(c, 'talk'); await w(500);
    project(c, '今天的会'); await w(800); project(c, '改到……'); await w(900);
    k.classList.remove('hot'); await press(x, 160); x.classList.add('hot');
    unproject(c, true); cstate(c, 'pop'); await w(450);
    t.classList.add('on'); await w(1700);
    x.classList.remove('hot'); t.classList.remove('on'); unproject(c); cstate(c); await w(600);
  },
  live(e) {
    const [k, x] = document.querySelectorAll('#card .kc'), c = $('#card .wcap'), t = $('#card .tag');
    if (e.kind === 'start') {
      press(k); k.classList.add('hot'); cstate(c, 'live'); listening(c);
      stat('listen', `在听…现在按 ${kb(CFG.cancel)} 放弃`);
    }
    if (e.kind === 'tick') clevel(c, e.level);
    if (e.kind === 'stop') { k.classList.remove('hot'); cstate(c, 'busy'); unproject(c); stat('busy', `已经在认字了，现在按 ${kb(CFG.cancel)} 也来得及`); }
    const gaveUp = e.kind === 'cancel' && e.by === 'user' || e.kind === 'note' && /取消|放弃/.test(e.text) || e.kind === 'result' && !e.n;
    if (gaveUp) {
      k.classList.remove('hot'); press(x, 160); unproject(c, true); cstate(c, 'pop'); t.classList.add('on');
      win('放弃了，什么都没打出来');
    } else if (e.kind === 'cancel') { cstate(c); unproject(c); k.classList.remove('hot'); stat('warn', `太短了，没录上：说一两句再按 ${kb(CFG.cancel)}`); resume(); }
    else if (e.kind === 'result') { cstate(c); unproject(c); stat('warn', `这句打出来了：下次说到一半就按 ${kb(CFG.cancel)}`); resume(); }
  },
});

/* 换预设：说话的时候按 ← →，胶囊里的声波变成预设名字，说完按它改好再上屏
   说话时选的预设会被记住（不在箱子里的软件下次还用它）：离开这一步时放回练之前的（SAY0），免得以后每句都变成「正式」 */
const SAYP_LINE = '这个方案不行，赶紧改', SAYP_OUT = '这个方案还需要再完善，请尽快修改。';
const sayNames = () => CFG.presets.filter((_, i) => i !== CFG.fixAt);            // 说话时能换的：不含「纠错」
const sayTarget = () => (sayNames().includes('正式') ? '正式' : sayNames()[0] || '');
const SAYP = { changed: false };
function restoreSay(keepalive = false) {
  if (!SAYP.changed) return;
  SAYP.changed = false;
  api('prefs', { dictate_preset: CFG.say0 || '' }, { keepalive }).catch(() => {});
}

STEPS.push({
  id: 'sayp', label: '换预设', practice: true,
  stage: () => `<div class="col st-sayp"><div class="pair">${capsule()}<div class="keys">${keycap('←', 'sm')}${keycap('→', 'sm')}</div></div>${mini('wide')}</div>`,
  body: () => head(`说的同时改：按 ${esc('←')} ${esc('→')}`,
    `说话的时候按 ${kb('←')} ${kb('→')}，胶囊里的声波会变成预设的名字：「正式」「翻译」「精简」，或者你自己写的。说完就按它改好再打出来。<br>选了的下次还用，转到「不改」就回到平常的整理。`)
    + tryBox('说完，改好的字会出现在这里', '', cue('试着说', `「${SAYP_LINE}」`, `说的时候按 ${kb('→')} 换成「${esc(sayTarget())}」`)),
  idle: () => !CFG.llm ? `换预设要先填大模型的 API Key（${NOKEY}），这步可以先跳过`
    : `点一下框里，${goHow()}，说上面那句，说的时候按 ${kb('→')}`,
  async demo(w) {
    const c = $('#card .wcap'), r = document.querySelectorAll('#card .keys .kc')[1], m = $('#card .mini');
    const names = sayNames(), n = names.indexOf(sayTarget()) + 1;
    await w(600); cstate(c, 'talk'); await w(300);
    project(c, '这个方案'); await w(700); project(c, '不行，赶紧改'); await w(700);
    for (let j = 0; j < n; j++) { await press(r); tagIt(c, names[j]); await w(560); }
    await w(500); cstate(c, 'busy'); unproject(c); await w(1000);
    tagIt(c, ''); cstate(c, 'won'); paste(m, SAYP_OUT); await w(2600);
    cstate(c); wipe(m); await w(500);
  },
  async live(e) {
    const c = $('#card .wcap'), [l, r] = document.querySelectorAll('#card .keys .kc'), m = $('#card .mini');
    if (e.kind === 'start') {
      cstate(c, 'live'); listening(c); tagIt(c, ''); ST.before = $('#t').value; ST.say = null;
      stat('listen', `在听…说的时候按 ${kb('→')}，换成「${esc(sayTarget())}」`);
    }
    if (e.kind === 'tick') clevel(c, e.level);
    if (e.kind === 'say') {
      const names = sayNames(), was = names.indexOf(ST.say ?? CFG.say0), now = names.indexOf(e.name);
      press(now === was - 1 || (was === -1 && now === names.length - 1) ? l : r);    // 往回转的是 ←
      ST.say = e.name === '不改' ? '' : e.name; SAYP.changed = true; tagIt(c, e.name);
      stat('listen', ST.say ? `这句会按「${esc(ST.say)}」改，说完${endHow()} ${kb(CFG.key)}` : `转到「不改」了：说完就是平常的整理`);
    }
    if (e.kind === 'stop') { cstate(c, 'busy'); unproject(c); stat('busy', ST.say ? `在按「${esc(ST.say)}」改…` : '在认字、整理…'); }
    if (e.kind === 'cancel') { cstate(c); unproject(c); tagIt(c, ''); stat('warn', e.by === 'user' ? '这次放弃了，再试一次？' : `太短了，没录上：说完一句再${endHow()}`); resume(); }
    if (e.kind === 'note' && /失败|没听清/.test(e.text)) { cstate(c); unproject(c); tagIt(c, ''); stat('warn', esc(e.text)); resume(); }
    if (e.kind === 'result') {
      const got = added(ST.before || '', await settle()), used = sayNames().includes(e.role) ? e.role : '';
      tagIt(c, '');
      if (used && ST.say) {
        cstate(c, 'won'); if (got.trim()) paste(m, clip(got, 26));
        win(`照「${esc(used)}」改好了（这里练的，离开这步就放回原来的）`);
      } else {
        cstate(c);
        stat('warn', used ? `这句按上次选的「${esc(used)}」改了：说的时候按 ${kb('→')} 换一个试试`
          : `这句没换预设：说的时候按 ${kb('→')}，声波变成「${esc(sayTarget())}」再说完`);
        resume();
      }
    }
  },
  leave: () => restoreSay(true),
});

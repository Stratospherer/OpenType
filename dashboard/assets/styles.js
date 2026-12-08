/* 整理风格 · 按软件分：箱子 + 软件图标堆 + 拖放 + 搜软件 + 改箱子。侧栏「整理风格」这一页（core.js 的 go 开 / 关）。
   箱子整排存进 settings.json（api 'profiles'），默认风格就是设置里那个 polish_style。客户端说完一句，看它打进哪个软件、
   那个软件在哪个箱子里，就按那个箱子的风格整理（llm_handler.style_for）。
   只有从托盘打开（本机服务，EDIT）才有图标堆、才能拖；直接双击打开的只能看箱子 */
(() => {
  const sv = $('#sv'), pileEl = $('#sv-pile'), DRAG = $('#sv-drag'), SHEET = $('#sv-sheet'), FIND = $('#sv-q'), GRID = $('#sv-grid'), BIN = $('#sv-bin');
  const R = Pile.R, hash = Pile.hash, STILL = Q.has('still');
  const BOX_STYLES = [...STYLES, ['分点列出', '说了几件事就分点列出，每点一句；保留技术词、英文和原话']];
  const sname = v => v ? (BOX_STYLES.find(x => x[1] === v) || ['自己写的'])[0] : '保留口语';
  const KEEP = '保留口语和散句，只删口头禅、补标点';
  const MAX_TRAY = 60, MAX_BOXES = 12;
  const APPS = new Map();                 // exe → {exe, name, icon, where, alias, n, el, box, heap}
  let BOXES = [], built = false, loading = null, D = null, SH = null, saveT = 0, trayT = 0;
  /* 托盘里放着哪些（exe 名，按放进去的顺序），存在 settings.json。null = 还没挑过：第一次打开时客户端挑十个左右（常拿来打字的、最近在用的），
     之后只跟着你变——拖进托盘、从箱子里拿出来就加上，拖进箱子、丢进垃圾桶就拿掉，不会每次打开都不一样 */
  let TRAY = Array.isArray(DATA.settings.tray_apps) ? DATA.settings.tray_apps.slice() : null;
  const inTray = a => !!TRAY && TRAY.includes(a.exe);
  function setTray(a, on) {
    if (!TRAY || inTray(a) === on) return;
    if (on) { if (TRAY.length >= MAX_TRAY) return tell(`托盘里最多放 ${MAX_TRAY} 个：先丢掉几个`, true); TRAY.push(a.exe); }
    else TRAY.splice(TRAY.indexOf(a.exe), 1);
    saveTray();
  }

  /* ---------- 软件 ---------- */
  function mk(x) {
    const a = { exe: x.exe, name: APP[x.exe] || x.name || x.exe.replace(/\.(exe|app)$/i, ''), icon: x.icon || '', where: x.where || 'gone',
      alias: x.alias || '', n: x.n || 0, box: null };
    const b = document.createElement('button');
    b.type = 'button'; b.className = 'sw'; b.dataset.exe = a.exe;
    b.setAttribute('aria-label', `${a.name}：拖进箱子，或按数字键放进第几个箱子`);
    b.innerHTML = (a.icon ? `<img src="${esc(a.icon)}" alt="" draggable="false">` : `<i class="sw-ph">${esc([...a.name][0] || '?')}</i>`)
      + `<span class="sw-lb">${esc(a.name)}${a.where === 'menu' ? '<i>开始菜单</i>' : ''}</span>`;
    b.querySelector('img')?.addEventListener('error', e => e.target.replaceWith(Object.assign(document.createElement('i'), { className: 'sw-ph', textContent: [...a.name][0] || '?' })));
    a.el = b; APPS.set(a.exe, a);
    return a;
  }
  const known = exe => APPS.get(exe) || mk({ exe, name: info(exe).name, icon: info(exe).icon });

  /* ---------- 箱子 ---------- */
  const NEW = Object.assign(document.createElement('button'), { type: 'button', className: 'c-new',
    innerHTML: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>新建箱子<small>比如「给 AI 提需求」「聊天」「正式文档」</small>' });
  function shell(bx) {
    const el = document.createElement('div');
    el.className = 'crate'; el.tabIndex = 0; el.setAttribute('role', 'button');
    el.innerHTML = '<div class="c-bk"></div><div class="c-in"></div><div class="c-fr glass"><div class="c-nm"><b></b><em></em><kbd></kbd></div><p class="c-st"></p></div>';
    bx.el = el; el.bx = bx;
  }
  function slots(bx, n) {                 // n 个图标在箱子里的位置（相对 .c-in 左上角）
    const w = bx.el.querySelector('.c-in').clientWidth, S = 46, gap = n > 1 ? Math.min(52, (w - S) / (n - 1)) : 0, x0 = (w - S - gap * (n - 1)) / 2;
    return Array.from({ length: n }, (_, k) => [x0 + k * gap, 12 + hash(bx.name + k) % 7 - 3]);
  }
  function layout(bx, skip) {
    const inn = bx.el.querySelector('.c-in'), ss = slots(bx, bx.apps.length);
    bx.apps.forEach((a, k) => {
      if (a === skip) return;
      if (a.el.parentNode !== inn) inn.append(a.el);
      a.el.style.transform = '';
      a.el.style.setProperty('--t', `translate(${ss[k][0].toFixed(1)}px,${ss[k][1].toFixed(1)}px) rotate(${hash(a.exe) % 19 - 9}deg)`);
    });
  }
  function paint(bx) {
    const i = BOXES.indexOf(bx);
    bx.el.querySelector('.c-nm b').textContent = bx.name;
    bx.el.querySelector('.c-nm em').textContent = bx.apps.length || '';
    bx.el.querySelector('.c-nm kbd').textContent = i < 9 ? i + 1 : '';
    bx.el.querySelector('.c-st').textContent = bx.style || KEEP;
    bx.el.setAttribute('aria-label', `箱子「${bx.name}」，${bx.apps.map(a => a.name).join('、') || '空的'}${EDIT ? '。回车改它' : ''}`);
    layout(bx);
  }
  function fitNew() {                     // 「新建箱子」挤到下一行时变成一条细的虚线条
    NEW.classList.remove('c-slim');
    NEW.classList.toggle('c-slim', !!BOXES.length && NEW.offsetTop > BOXES[0].el.offsetTop + 4);
  }
  function renderBoxes() {
    const host = $('#crates');
    BOXES.forEach(bx => { if (!bx.el) shell(bx); host.append(bx.el); });
    if (EDIT && BOXES.length < MAX_BOXES) host.append(NEW); else NEW.remove();
    NEW.classList.toggle('c-first', !BOXES.length);          // 还一个箱子都没有：多一行例子
    fitNew(); BOXES.forEach(paint); count(); refreshLights();
  }
  new ResizeObserver(() => { if (!sv.hidden) { fitNew(); BOXES.forEach(bx => layout(bx)); } }).observe($('#crates'));
  function count() {
    $('#n-boxes').textContent = (built ? BOXES.length : (DATA.settings.polish_profiles || []).length) || '';
    $('#sv-dflt-name').textContent = sname(DATA.settings.polish_style || '');
  }
  function fromSettings() {               // 箱子按存着的样子摆（打开时、存失败时）
    for (const a of APPS.values()) a.box = null;
    BOXES.forEach(bx => bx.el?.remove());
    BOXES = (DATA.settings.polish_profiles || []).map(p => ({ name: p.name, style: p.style || '', apps: [] }));
    BOXES.forEach((bx, i) => (DATA.settings.polish_profiles[i].apps || []).forEach(exe => { const a = known(exe); Pile.remove(exe); a.box = bx; bx.apps.push(a); }));
    renderBoxes();
  }
  function save() {                       // 整排存；拖得快就合成一次
    clearTimeout(saveT);
    saveT = setTimeout(async () => {
      try { await api('profiles', { profiles: BOXES.map(b => ({ name: b.name, style: b.style, apps: b.apps.map(a => a.exe) })) }); count(); }
      catch (e) { tell(e.message, true); fromSettings(); heapAll(); }
    }, 220);
  }
  /* 放进箱子：从 (x0, y0)（拖动层里的左上角）沿一道弧线飞过去，落进去箱子沉一下 */
  function putIn(a, bx, x0, y0, tilt = 0) {
    a.box = bx; bx.apps.push(a);
    setTray(a, false);                                       // 进了箱子就不在托盘里
    if (a.el.parentNode !== DRAG) DRAG.append(a.el);
    layout(bx, a);
    const ir = bx.el.querySelector('.c-in').getBoundingClientRect(), [sx, sy] = slots(bx, bx.apps.length).at(-1);
    const x1 = ir.left + sx - 4, y1 = ir.top + sy - 4, rot = hash(a.exe) % 19 - 9;      // 拖着时 54px，箱子里 46px：中心对齐
    a.el.classList.add('sw-fly');
    const done = () => {
      a.el.classList.remove('sw-fly'); layout(bx); paint(bx);
      bx.el.classList.remove('c-got'); void bx.el.offsetWidth; bx.el.classList.add('c-got');
      clearTimeout(bx.gotT); bx.gotT = setTimeout(() => bx.el.classList.remove('c-got'), 1500);
      tell(`<b>${esc(a.name)}</b> 放进了「${esc(bx.name)}」：以后在${esc(a.name)}里说话，按这个箱子的风格整理`);
      find(false); save();
    };
    if (STILL) return done();
    a.el.animate([{ transform: `translate(${x0}px,${y0}px) rotate(${tilt}rad)` },
      { transform: `translate(${(x0 + x1) / 2}px,${Math.min(y0, y1) - 46}px) rotate(${rot / 2}deg) scale(1.04)`, offset: .45 },
      { transform: `translate(${x1}px,${y1}px) rotate(${rot}deg) scale(${46 / 54})` }],
    { duration: 440, easing: 'cubic-bezier(.3,.6,.3,1)' }).onfinish = done;
  }
  /* 从箱子 / 图标堆里拿起来：挪到拖动层，位置不变；返回左上角。at = 从搜到的格子里拿时，格子里那个图标的位置 */
  function pluck(a, at) {
    const r = at || a.el.getBoundingClientRect(), x = r.left + r.width / 2 - R, y = r.top + r.height / 2 - R;
    if (a.box) { const bx = a.box; bx.apps.splice(bx.apps.indexOf(a), 1); a.box = null; paint(bx); } else Pile.remove(a.exe);
    DRAG.append(a.el); a.el.style.removeProperty('--t');
    a.el.style.transform = `translate(${x}px,${y}px)`;
    return [x, y];
  }
  function toPile(a, x, y, vx = 0) {     // 拖动层里的左上角 → 掉进托盘（回到默认风格），记进托盘那一排
    const [lx, ly] = Pile.local(x + R, y + R);
    setTray(a, true);
    Pile.add(a.exe, a.el, Math.max(R, Math.min(Pile.W - R, lx)), Math.min(ly, Pile.H - R), vx * .4, 0);
  }
  /* 丢进垃圾桶：飞进桶里，桶咽一下。从托盘里拿掉；搜还能搜到，拖回托盘或拖进箱子就又用上了 */
  function trash(a, x, y, from) {
    setTray(a, false);
    if (from) save();                                       // 从箱子里拿出来丢的：箱子也要存
    tell(`丢掉了 <b>${esc(a.name)}</b>：不再堆在这里。搜「${esc(a.name)}」还能找到`);
    const br = BIN.getBoundingClientRect(), tx = br.left + br.width / 2 - R, ty = br.top + br.height * .4 - R;
    const done = () => {
      if (a.el.parentNode === DRAG) a.el.remove();
      a.el.style.transform = '';
      BIN.classList.remove('gulp'); void BIN.offsetWidth; BIN.classList.add('gulp');
      find(false); caption();
    };
    if (STILL) return done();
    a.el.animate([{ transform: `translate(${x}px,${y}px)`, opacity: 1 }, { transform: `translate(${tx}px,${ty}px) scale(.25) rotate(25deg)`, opacity: .3 }],
      { duration: 300, easing: 'cubic-bezier(.5,0,.75,0)' }).onfinish = done;
  }
  function saveTray() {                   // 整排存；连着拖几个就合成一次
    clearTimeout(trayT); caption();
    trayT = setTimeout(async () => {
      try { await api('tray', { apps: TRAY }); }
      catch (e) { tell(e.message, true); }
    }, 220);
  }
  function spawn(a) {                     // 从中间上方掉下来；那里还有没落下去的，就从它上面再高一点的地方掉
    const x = Pile.W / 2 + (hash(a.exe) % 120 - 60), near = Pile.bodies.filter(b => Math.abs(b.x - x) < 2 * R).map(b => b.y);
    return [x, Math.min(-30, Math.min(...near, Infinity) - 2 * R - 6), (hash(a.exe) % 5 - 2) * .5, 2];
  }
  /* 托盘里那一排掉进来（还没在的才掉）；别的只在搜的时候出来 */
  function heapAll() {
    for (const exe of TRAY || []) {
      const a = known(exe);
      if (!a.box && !Pile.body(exe) && a.el.parentNode !== DRAG) Pile.drop(exe, a.el, () => spawn(a));
    }
    if (STILL) Pile.settle(16 * Pile.queue.length + 700);
    caption();
  }
  function caption() {
    const n = Pile.bodies.length + Pile.queue.length;
    $('#sv-cap').textContent = loading && !TRAY ? '第一次打开：在挑这台电脑上常用的软件…'
      : n ? `托盘里 ${n} 个 · 别的软件搜一下就出来，拖下来就放进托盘` : '托盘空了：搜一个软件，拖下来就放进来';
  }

  /* ---------- 拖 ---------- */
  document.addEventListener('pointerdown', e => {
    const cell = e.target.closest('#sv-grid .sv-cell'), el = cell || e.target.closest('#sv .sw, #sv-drag .sw');
    if (!el || e.button || !EDIT || !APPS.get(el.dataset.exe)) return;
    e.preventDefault();
    D = { a: APPS.get(el.dataset.exe), sx: e.clientX, sy: e.clientY, moved: false, cell };
  });
  addEventListener('pointermove', e => {
    if (!D) return;
    if (!D.moved) { if (Math.hypot(e.clientX - D.sx, e.clientY - D.sy) < 5) return; lift(e); }
    D.tx = e.clientX - D.ox; D.ty = e.clientY - D.oy;
    hover(e.clientX, e.clientY);
  });
  addEventListener('pointerup', e => end(e));
  addEventListener('pointercancel', e => end(e));
  function lift(e) {
    D.from = D.a.box; D.moved = true;
    const b = Pile.body(D.a.exe); D.home = b ? [b.x, b.y] : null;      // 从搜到的格子里拿的：哪也没放，就回原来的地方
    const [x, y] = pluck(D.a, D.cell?.querySelector('img, .sw-ph')?.getBoundingClientRect());
    D.ox = e.clientX - x; D.oy = e.clientY - y; D.x = D.tx = x; D.y = D.ty = y; D.vx = 0; D.tilt = 0;
    document.body.classList.add('sv-dragging'); closeSheet(); find(false);
    requestAnimationFrame(follow);
  }
  function follow() {
    if (!D || !D.moved) return;
    const nx = D.x + (D.tx - D.x) * .38, ny = D.y + (D.ty - D.y) * .38;
    D.vx = nx - D.x; D.x = nx; D.y = ny;
    D.tilt += (Math.max(-.35, Math.min(.35, D.vx * .03)) - D.tilt) * .2;
    D.a.el.style.transform = `translate(${D.x.toFixed(1)}px,${D.y.toFixed(1)}px) rotate(${D.tilt.toFixed(3)}rad)`;
    requestAnimationFrame(follow);
  }
  const inRect = (r, x, y, m = 0) => x > r.left - m && x < r.right + m && y > r.top - m && y < r.bottom + m;
  function hover(x, y) {
    const bin = inRect(BIN.getBoundingClientRect(), x, y, 14), tray = inRect($('#sv-tray').getBoundingClientRect(), x, y);
    const bx = bin ? null : BOXES.find(b => inRect(b.el.getBoundingClientRect(), x, y, 12)) || null;
    if (bx !== D.over) { BOXES.forEach(b => b.el.classList.toggle('c-over', b === bx)); D.over = bx; }
    if (bin !== !!D.bin) { BIN.classList.toggle('over', bin); D.bin = bin; }
    if (bin) tell(`松手丢掉 <b>${esc(D.a.name)}</b>：不再堆在这里，搜还能搜到`);
    else if (bx) tell(`松手把 <b>${esc(D.a.name)}</b> 放进「${esc(bx.name)}」`);
    else tell(D.from && tray ? '松手拿出来：用默认风格' : D.cell && !inTray(D.a) && tray ? `松手把 <b>${esc(D.a.name)}</b> 放进托盘` : '');
  }
  function end(e) {
    if (!D) return;
    const d = D; D = null;
    if (!d.moved) {
      if (d.cell) { d.cell.focus({ preventScroll: true }); return tell(hint(d.a)); }
      if (d.a.box) openSheet(d.a.box);
      else { d.a.el.focus({ preventScroll: true }); tell(hint(d.a)); }
      return;
    }
    document.body.classList.remove('sv-dragging'); BOXES.forEach(b => b.el.classList.remove('c-over')); BIN.classList.remove('over');
    if (d.bin) return trash(d.a, d.x, d.y, d.from);
    if (d.over) return putIn(d.a, d.over, d.x, d.y, d.tilt);
    const tray = inRect($('#sv-tray').getBoundingClientRect(), e.clientX, e.clientY);
    if (d.from && !tray) return putIn(d.a, d.from, d.x, d.y, d.tilt);   // 扔在别处：回原来的箱子
    if (d.cell && !d.from && !tray) {                                    // 从搜到的格子里拿的、哪也没放：回到原来的样子
      if (d.home) Pile.add(d.a.exe, d.a.el, ...d.home); else d.a.el.remove();
      return find(false);
    }
    const added = !inTray(d.a);
    toPile(d.a, d.x, d.y, d.vx);
    tell(d.from ? `<b>${esc(d.a.name)}</b> 拿出来了：用默认风格` : added ? `<b>${esc(d.a.name)}</b> 放进托盘了` : '');
    find(false);
    if (d.from) save();
  }
  /* ---------- 搜软件：搜到的排成网格（图标堆先收起来），一格一个，多了往下滚。在箱子里的也列出来、箱子亮一圈；丢掉过的排在后面 ---------- */
  const WHERE = { used: '用过', open: '开着', menu: '装了没开' }, RANK = { used: 0, open: 1, menu: 2 };
  const note = a => a.box ? `在「${a.box.name}」` : inTray(a) ? '在托盘里' : a.where === 'used' && a.n ? `说过 ${a.n} 句` : WHERE[a.where] || '';
  const hint = a => a.box ? `<b>${esc(a.name)}</b> 在「${esc(a.box.name)}」里：拖到别的箱子就换过去，拖回下面就拿出来`
    : `<b>${esc(a.name)}</b>：拖进箱子${BOXES.length ? `，或按 1~${Math.min(9, BOXES.length)}` : ''}${inTray(a) ? '；不要它就拖进垃圾桶' : '，或拖到下面放进托盘'}`;
  const bob = a => { const h = hash(a.exe); return `--bd:${(2.8 + h % 17 / 10).toFixed(1)}s;--bdl:-${(h % 29 / 10).toFixed(1)}s;--br:${((h >> 5) % 7 - 3) * .5}deg`; };
  const face = a => a.icon ? `<img src="${esc(a.icon)}" alt="" draggable="false">` : `<span class="sw-ph">${esc([...a.name][0] || '?')}</span>`;
  function find(speak = true) {
    const q = FIND.value.trim().toLowerCase();
    const words = a => a.alias.split(' ').filter(Boolean);
    const hit = a => !!q && (a.name.toLowerCase().includes(q) || a.exe.includes(q) || words(a).some(w => w.startsWith(q) || (q.length > 1 && w.includes(q))));
    const score = a => (a.name.toLowerCase().startsWith(q) || words(a).some(w => w.startsWith(q)) ? 0 : 10) + (inTray(a) || a.box ? 0 : 3) + (RANK[a.where] ?? 2);   // 托盘、箱子里的排前面
    const hits = q ? [...APPS.values()].filter(hit).sort((x, y) => score(x) - score(y) || y.n - x.n || x.name.localeCompare(y.name, 'zh')) : [];
    $('#sv-tray').classList.toggle('sv-searching', !!q);
    BOXES.forEach(bx => bx.el.classList.toggle('c-hit', bx.apps.some(a => hits.includes(a))));
    grid(q, hits);
    caption();
    if (speak) tell(hits.length === 1 ? hint(hits[0]) : '');
  }
  function grid(q, hits) {
    const keep = document.activeElement?.closest?.('#sv-grid .sv-cell')?.dataset.exe, top = GRID.scrollTop, n = Math.min(9, BOXES.length);
    GRID.hidden = !q;
    if (!q) { GRID.innerHTML = ''; return; }
    GRID.innerHTML = hits.length
      ? `<p class="sv-gh">找到 ${hits.length} 个 · 拖进上面的箱子${n ? `，或选中后按 1~${n}` : ''}</p>`
        + hits.map(a => `<button type="button" class="sv-cell${a.box ? ' in' : ''}${D?.moved && D.a === a ? ' lifted' : ''}" data-exe="${esc(a.exe)}" style="${bob(a)}"
            aria-label="${esc(`${a.name}，${note(a)}`)}">${face(a)}<b>${esc(a.name)}</b><small>${esc(note(a))}</small></button>`).join('')
      : `<p class="sv-none">没找到「${esc(q)}」<br>这台电脑上可能没装它</p>`;
    GRID.scrollTop = top;
    if (keep) GRID.querySelector(`[data-exe="${CSS.escape(keep)}"]`)?.focus({ preventScroll: true });
  }
  GRID.addEventListener('error', e => {             // 图标图片丢了：画首字
    if (e.target.tagName !== 'IMG') return;
    e.target.replaceWith(Object.assign(document.createElement('span'), { className: 'sw-ph', textContent: [...(e.target.closest('.sv-cell')?.querySelector('b')?.textContent || '?')][0] }));
  }, true);
  FIND.addEventListener('input', () => find());
  FIND.addEventListener('keydown', e => {
    if (e.key === 'Enter') (GRID.querySelector('.sv-cell:not(.in)') || GRID.querySelector('.sv-cell'))?.focus();
  });
  let tellT = 0;
  function tell(html, bad = false) {
    const el = $('#sv-say'); clearTimeout(tellT);
    el.classList.toggle('bad', bad);
    if (!html) return el.classList.remove('on');
    el.innerHTML = html; el.classList.add('on'); tellT = setTimeout(() => el.classList.remove('on'), bad ? 8000 : 5200);
  }

  /* ---------- 改箱子：名字、风格（现成的几个 + 自己写）、里面的软件、删掉；默认风格也用这块 ---------- */
  function openSheet(bx) {
    if (!EDIT) return;
    const d = !!bx.isDefault; SH = bx;
    SHEET.innerHTML = `<h3>${d ? '默认风格' : '改这个箱子'}</h3>
      ${d ? '<p class="sv-hint">没放进任何箱子的软件，都按这个整理。和「设置」里的整理风格是同一个。</p>' : `<label for="sv-sn">名字</label><input id="sv-sn" value="${esc(bx.name)}" maxlength="12" autocomplete="off">`}
      <label for="sv-ss">整理风格</label>
      <div class="sv-chips">${BOX_STYLES.map(([n, v]) => `<button type="button" data-v="${esc(v)}"${bx.style === v ? ' class="on"' : ''}>${n}</button>`).join('')}</div>
      <textarea id="sv-ss" maxlength="200" placeholder="也可以自己写，比如「保留英文术语，几件事就分点列出」">${esc(bx.style)}</textarea>
      ${d ? '' : `<label>里面的软件</label><div class="sv-mini">${bx.apps.map(a => `<span>${a.icon ? `<img src="${esc(a.icon)}" alt="">` : `<i>${esc([...a.name][0] || '?')}</i>`}${esc(a.name)}<button type="button" data-out="${esc(a.exe)}" aria-label="把${esc(a.name)}拿出来">×</button></span>`).join('') || '<p>还是空的：把下面的软件拖到这个箱子上</p>'}</div>`}
      <div class="sv-foot">${d ? '' : '<button type="button" class="sv-del">删掉箱子</button>'}<span class="err" role="status"></span><button type="button" class="sv-ok">完成</button></div>`;
    SHEET.hidden = false;
    const r = (d ? $('#sv-dflt') : bx.el).getBoundingClientRect(), h = SHEET.offsetHeight, w = SHEET.offsetWidth;
    let x = r.left + r.width / 2 - w / 2, y = r.bottom + 10;               // 先放下面，放不下放上面，再不行放旁边
    if (y + h > innerHeight - 10) y = r.top - h - 10;
    if (y < 10) { y = Math.max(10, Math.min(innerHeight - h - 10, r.top)); x = r.right + w + 22 < innerWidth ? r.right + 12 : r.left - w - 12; }
    SHEET.style.left = Math.max(10, Math.min(innerWidth - w - 10, x)) + 'px'; SHEET.style.top = y + 'px';
    refreshLights();
  }
  async function closeSheet(keep = false) {
    if (!SH) return;
    const bx = SH, err = m => { SHEET.querySelector('.err').textContent = m; };
    if (keep) {
      const style = SHEET.querySelector('#sv-ss').value.trim().replace(/\s+/g, ' ');
      if (bx.isDefault) {
        try { await api('prefs', { polish_style: style }); } catch (e) { return err(e.message); }
        count(); tell(`默认风格换成「${esc(sname(style))}」了：没放进箱子的软件都按它整理`);
      } else {
        const name = SHEET.querySelector('#sv-sn').value.trim();
        if (!name) return err('起个名字');
        if (BOXES.some(b => b !== bx && b.name === name)) return err(`已经有一个「${name}」了`);
        bx.name = name; bx.style = style; paint(bx); save();
      }
    }
    SHEET.hidden = true; SH = null;
  }
  SHEET.addEventListener('click', e => {
    const t = e.target;
    if (t.dataset.v !== undefined) { $('#sv-ss').value = t.dataset.v; SHEET.querySelectorAll('.sv-chips button').forEach(b => b.classList.toggle('on', b === t)); }
    else if (t.dataset.out) { const a = APPS.get(t.dataset.out), bx = SH; const [x, y] = pluck(a); toPile(a, x, y); save(); openSheet(bx); }
    else if (t.classList.contains('sv-ok')) closeSheet(true);
    else if (t.classList.contains('sv-del')) {
      const bx = SH; closeSheet();
      for (const a of [...bx.apps]) { const [x, y] = pluck(a); toPile(a, x, y + 20, (hash(a.exe) % 7 - 3) * 2); }
      BOXES.splice(BOXES.indexOf(bx), 1); bx.el.remove(); renderBoxes(); save(); find(false);
      tell(`删掉了「${esc(bx.name)}」：里面的软件回到默认风格`);
    }
  });
  SHEET.addEventListener('input', e => {
    if (e.target.id === 'sv-ss') SHEET.querySelectorAll('.sv-chips button').forEach(b => b.classList.toggle('on', b.dataset.v === e.target.value.trim()));
  });
  SHEET.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.id === 'sv-sn') { e.preventDefault(); closeSheet(true); } });
  document.addEventListener('pointerdown', e => { if (SH && !e.target.closest('#sv-sheet, .crate, #sv-dflt')) closeSheet(); });
  $('#crates').addEventListener('click', e => {
    if (e.target.closest('.sw') || !EDIT) return;
    if (e.target.closest('.c-new')) {
      let name = '新箱子', i = 2; while (BOXES.some(b => b.name === name)) name = `新箱子 ${i++}`;
      const bx = { name, style: '', apps: [] }; BOXES.push(bx); renderBoxes(); save();
      bx.el.classList.add('c-pop'); openSheet(bx); $('#sv-sn').select(); $('#sv-sn').focus(); return;
    }
    const el = e.target.closest('.crate'); if (el?.bx) openSheet(el.bx);
  });
  $('#crates').addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.bx) openSheet(e.target.bx); });
  $('#sv-dflt').addEventListener('click', () => openSheet({ isDefault: true, style: DATA.settings.polish_style || '', apps: [] }));
  /* ---------- 打开、关上 ---------- */
  async function loadApps() {           // 每次打开都问一次：新装的、刚打开的软件也进来
    if (!EDIT || loading) return loading;
    loading = api('apps').then(out => {
      if (Array.isArray(out.tray)) { TRAY = out.tray.slice(); DATA.settings.tray_apps = out.tray; }   // 第一次：客户端这时挑好了托盘里放哪些
      for (const x of out.apps || []) {
        const a = APPS.get(x.exe);
        if (!a) { mk(x); continue; }
        if (x.where !== 'gone' && (a.where === 'gone' || a.where === 'menu')) a.where = x.where;
        a.alias = x.alias || a.alias; a.n = x.n || a.n;
        if (x.icon && !a.icon) {             // 箱子里先用首字占着的（后台的数据里没有它），现在有图标了
          a.icon = x.icon;
          const im = Object.assign(document.createElement('img'), { src: x.icon, alt: '', draggable: false });
          a.el.querySelector('.sw-ph')?.replaceWith(im);
        }
        if (!APP[a.exe] && x.name && a.name !== x.name) { a.name = x.name; a.el.querySelector('.sw-lb').firstChild.textContent = x.name; }
      }
    }).catch(e => tell(e.message, true)).finally(() => { loading = null; heapAll(); if (FIND.value) find(false); });
    caption();
    return loading;
  }
  function open() {
    if (!sv.hidden) return;
    window.onLeaveView?.(); document.body.classList.remove('open');
    sv.hidden = false; document.body.classList.add('sv-on');
    if (!built) { built = true; Pile.init(pileEl); fromSettings(); }
    Pile.measure(); fitNew(); BOXES.forEach(bx => layout(bx)); count(); caption(); refreshLights();
    if (!EDIT) { pileEl.innerHTML = '<p class="sv-ro">从托盘「后台」打开，才能把软件拖进箱子</p>'; FIND.disabled = true; return; }
    return loadApps();
  }
  function close() {
    if (sv.hidden) return;
    closeSheet(); D = null; document.body.classList.remove('sv-dragging');
    sv.hidden = true; document.body.classList.remove('sv-on');
    refreshLights();
  }
  $('#insp').addEventListener('click', e => { if (e.target.closest('[data-act="boxes"]')) go('styles'); });   // 设置里「按软件分」

  /* 键盘（整理风格开着时先到这里）：/ 找软件，Esc 一层层退；图标或搜到的格子上：按数字放进第几个箱子，退格 / Delete 从箱子里拿出来，不在箱子里的就丢掉 */
  addEventListener('keydown', e => {
    if (sv.hidden) return;
    const el = document.activeElement, typing = !!el?.closest?.('input, textarea');
    if ((e.key === '/' && !typing) || (e.key === 'k' && (e.ctrlKey || e.metaKey))) { e.preventDefault(); e.stopPropagation(); FIND.focus(); FIND.select(); return; }
    if (e.key === 'Escape') {
      e.stopPropagation();
      if (SH) closeSheet(); else if (FIND.value) { FIND.value = ''; find(); } else if (typing) el.blur();
      return;
    }
    const cell = !!el?.classList?.contains('sv-cell');
    if (!EDIT || !(cell || el?.classList?.contains('sw'))) return;
    const a = APPS.get(el.dataset.exe), n = +e.key, at = cell ? el.querySelector('img, .sw-ph')?.getBoundingClientRect() : undefined;
    if (!a) return;
    const del = e.key === 'Backspace' || e.key === 'Delete';
    if (n >= 1 && n <= BOXES.length && BOXES[n - 1] !== a.box) { e.stopPropagation(); const [x, y] = pluck(a, at); putIn(a, BOXES[n - 1], x, y); if (!cell) a.el.focus({ preventScroll: true }); }
    else if (del && a.box) { e.stopPropagation(); const [x, y] = pluck(a, at); toPile(a, x, y); tell(`<b>${esc(a.name)}</b> 拿出来了：用默认风格`); save(); find(false); if (!cell) a.el.focus({ preventScroll: true }); }
    else if (del && inTray(a)) { e.preventDefault(); e.stopPropagation(); const [x, y] = pluck(a, at); trash(a, x, y, null); }
  }, true);

  window.SV = { open, close, find, get boxes() { return BOXES; }, get tray() { return TRAY; }, apps: APPS };
  count();

  /* 截图 / 调试：?page=styles 一打开就是整理风格；&sq=搜软件 &drag=exe&over=第几个箱子（1 起）或 &bin（拿到垃圾桶上）&edit=第几个|dflt */
  if ((Q.get('page') || Q.get('view')) === 'styles') Promise.resolve(go('styles')).then(() => {
    if (Q.get('sq')) { FIND.value = Q.get('sq'); find(); }
    const a = Q.get('drag') && APPS.get(Q.get('drag')), bx = BOXES[(+Q.get('over') || 1) - 1];
    if (a && Q.has('bin')) {
      pluck(a); document.body.classList.add('sv-dragging'); BIN.classList.add('over');
      setTimeout(() => {                  // 等箱子那排排好（「新建箱子」挤到下一行会变矮），再量垃圾桶在哪
        const br = BIN.getBoundingClientRect();
        a.el.style.transform = `translate(${br.left + br.width / 2 - R - 14}px,${br.top - 44}px) rotate(-.2rad)`;
      }, 300);
      tell(`松手丢掉 <b>${esc(a.name)}</b>：不再堆在这里，搜还能搜到`);
    } else if (a && bx) {
      pluck(a);
      const ir = bx.el.querySelector('.c-in').getBoundingClientRect(), x = ir.left + ir.width * .62 - R, y = ir.top - 36;
      a.el.style.transform = `translate(${x}px,${y}px) rotate(-.14rad)`;
      bx.el.classList.add('c-over'); document.body.classList.add('sv-dragging');
      tell(`松手把 <b>${esc(a.name)}</b> 放进「${esc(bx.name)}」`);
    }
    if (Q.get('edit')) openSheet(Q.get('edit') === 'dflt' ? { isDefault: true, style: DATA.settings.polish_style || '', apps: [] } : BOXES[+Q.get('edit') - 1]);
    refreshLights(); apply();
  });
})();

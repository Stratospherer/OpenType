/* 每一步上半那段动画用到的小零件：循环演示、按键、胶囊和投在上面的字、整句粘贴、飞进热词本
   没在录音时循环演示「该怎么做」；你一按键，演示就停下，改成跟着你真的在做的动（welcome-steps.js 里每步的 live） */
const STOP = Symbol('stop'), nap = ms => new Promise(r => setTimeout(r, ms));
let demoRun = 0;
function demo(fn) {                        // 循环跑 fn(w)；w(ms) 等一会儿，演示被停了 / 换了一步，下一次 w 就退出
  if (!fn) return;
  const id = ++demoRun;
  const w = ms => new Promise((res, rej) => setTimeout(() => (id === demoRun ? res() : rej(STOP)), ms));
  (async () => { try { for (;;) await fn(w); } catch (e) { if (e !== STOP) console.error(e); } })();
}
const stopDemo = () => { demoRun++; };

const mascot = (cls = '') => `<div class="mascot ${cls}"><i class="m-dot"></i><i class="m-bar"></i></div>`;
const keycap = (label, cls = '') => `<div class="kc ${cls}">${esc(label)}</div>`;
/* 胶囊：和屏幕下方那颗一样，很短，只有录音红点和声波；认出来的字投在它上面（.proj），不进胶囊
   状态写在 data-st：talk 演示在说 / live 跟着真音量 / busy 处理中 / won 好了 / pop 放弃了碎掉；换了预设时声波收成一条线变成名字（.tagged） */
const AMP = [.45, .7, .95, .6, 1, .75, .9, .55, .4];      // 九根条各自能跳多高
const capsule = (inner = '') => `<div class="wcap"><div class="proj"><span class="pt"></span></div>
  <div class="pill"><i class="c-dot"></i><span class="c-wave">${AMP.map((a, k) => `<i style="--a:${a};--k:${k}"></i>`).join('')}</span><span class="c-tag"></span></div>${inner}</div>`;
const mini = (cls = '') => `<div class="mini ${cls}"><span class="t"></span><i class="caret"></i></div>`;

function press(k, ms = 140) {              // 按一下：沉下去、冒一圈光
  if (!k) return nap(0);
  k.classList.add('down');
  const r = document.createElement('i'); r.className = 'rip'; k.append(r); setTimeout(() => r.remove(), 650);
  return nap(ms).then(() => k.classList.remove('down'));
}
const cstate = (c, s = '') => { if (c) c.dataset.st = s; };
const clevel = (c, x) => c && c.style.setProperty('--lv', (+x || 0).toFixed(3));
function project(c, text) {                // 认出一段，就接在投出来的字后面（一个个字淡入，像屏幕下方那颗胶囊）
  const p = c && c.querySelector('.proj'); if (!p) return;
  const t = p.querySelector('.pt'), at = t.childElementCount;
  p.classList.remove('wait', 'gone'); p.classList.add('on');
  [...text].forEach((ch, i) => { const s = document.createElement('span'); s.textContent = ch; s.style.setProperty('--d', (i * 38) + 'ms'); t.append(s); });
  return at;
}
function listening(c, on = true) {         // 真在说话：字投在屏幕下方的胶囊上，这里只亮三个点表示在听
  const p = c && c.querySelector('.proj'); if (!p) return;
  p.querySelector('.pt').textContent = ''; p.classList.remove('gone');
  p.classList.toggle('on', on); p.classList.toggle('wait', on);
}
function unproject(c, shatter = false) {   // 说完了（字去整理、上屏）/ 放弃了（字碎掉飘走）
  const p = c && c.querySelector('.proj'); if (!p) return;
  p.classList.remove('wait');
  if (shatter) { p.classList.add('gone'); return; }
  p.classList.remove('on'); setTimeout(() => { if (!p.classList.contains('on')) p.querySelector('.pt').textContent = ''; }, 400);
}
function tagIt(c, name) {                  // 声波收成一条线，变成预设的名字；name 空 = 散回声波
  if (!c) return;
  const t = c.querySelector('.c-tag');
  if (name) { t.textContent = name; t.classList.remove('bump'); void t.offsetWidth; t.classList.add('bump'); }
  c.classList.toggle('tagged', !!name);
}
function paste(m, text) {                  // 演示用的小输入框：整句一次落进来（是粘贴，不是一个字一个字打）
  if (!m) return;
  const t = m.querySelector('.t'); t.textContent = text;
  m.classList.remove('pasted'); void m.offsetWidth; m.classList.add('typed', 'pasted');
}
function wipe(m) { if (!m) return; m.querySelector('.t').textContent = ''; m.classList.remove('typed', 'pasted'); }

function flyTo(el, target) {               // 一个词沿一道弧飞进热词本
  if (!el || !target) return nap(0);
  const a = el.getBoundingClientRect(), b = target.getBoundingClientRect();
  const f = document.createElement('span'); f.className = 'fly'; f.textContent = el.textContent;
  f.style.left = a.left + 'px'; f.style.top = a.top + 'px'; document.body.append(f);
  const dx = b.left + b.width / 2 - (a.left + a.width / 2), dy = b.top + b.height / 2 - (a.top + a.height / 2);
  const an = f.animate([
    { transform: 'none', opacity: 1 },
    { transform: `translate(${dx * .45}px, ${dy * .45 - 46}px) scale(.85) rotate(-6deg)`, opacity: 1, offset: .5 },
    { transform: `translate(${dx}px, ${dy}px) scale(.2) rotate(8deg)`, opacity: .3 }],
    { duration: CALM ? 1 : 760, easing: 'cubic-bezier(.45, .05, .55, .95)' });
  return an.finished.then(() => f.remove(), () => f.remove());
}

function added(a, b) {                     // b 比 a 多出来（或换掉）的那段：去掉两头一样的
  let i = 0; while (i < a.length && i < b.length && a[i] === b[i]) i++;
  let j = 0; while (j < a.length - i && j < b.length - i && a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  return b.slice(i, b.length - j);
}
const clip = (s, n = 30) => { const c = [...String(s).trim()]; return c.length > n ? c.slice(0, n).join('') + '…' : c.join(''); };

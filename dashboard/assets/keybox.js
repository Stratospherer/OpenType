/* 后台「设置」和新手引导最后一步共用：填 API Key 的那一栏（粘贴 → 客户端认出是哪家、真的连一次 → 连通了才存）、
   连不上时「排查」、「用别家的模型」：生成一段短短的话复制好，弹窗让用户发给自己电脑上的 AI 助手
   页面各自画那一栏（KB.row），点了什么交给 KB.go / KB.fix / KB.other；api 用各自页面的 */
const KB = {
  mac: /Mac/.test(navigator.platform),
  st: null,          // 这一栏现在的状态：{ ph: 'busy' | 'ok' | 'fail', text, fail, last: { act, key } }
  typed: null,       // 粘进来还没存的 Key（重画时留着）
};
KB.btn = k => (KB.typed == null || KB.typed === (k.mask || '')) && k.set ? '测试' : '保存';
KB.row = k => {                           // 输入栏 + 按钮 + 下面一行：连通了 / 为什么连不上 +「重试」「排查」；平时是「用别家的模型」
  const v = KB.typed ?? k.mask ?? '', st = KB.st;
  const line = st?.ph === 'fail' ? `<span class="kst bad" role="alert">${esc(st.text)}</span><button class="btn sm" type="button" data-kb="retry">重试</button><button class="btn sm" type="button" data-kb="fix">排查</button>`
    : st ? `<span class="kst ${st.ph}" role="status">${esc(st.text)}</span>`
    : `<span><button class="lnk" type="button" data-kb="other" data-tip="Kimi、智谱、OpenAI、本机 Ollama……：复制一段话，发给你电脑上的 AI 助手，让它帮你配">${k.builtin === false ? '再换一家' : '用别家的模型'}</button></span>`;
  return `<div class="keyrow kb-in"><span class="kl" data-tip="${esc('存在 ' + (k.file || '.env') + (k.env ? ' 的 ' + k.env : ''))}">API Key</span>
    <input class="kin${KB.typed != null && KB.typed !== (k.mask || '') ? ' hide' : ''}" name="apikey" type="text" value="${esc(v)}" data-mask="${esc(k.mask || '')}"
      placeholder="粘贴 API Key：DeepSeek、豆包、元宝都行" autocomplete="off" spellcheck="false" aria-label="API Key">
    <button class="btn sm" type="button" data-kb="go">${KB.btn(k)}</button></div>
    <div class="keyrow kb-st"><span></span>${line}</div>`;
};

/* 输入栏里：点进去全选（粘贴就换掉），改了就藏起来、按钮变「保存」；空着点别处 = 不换了 */
KB.wire = (root, getK, redraw, apiFn) => {
  root.addEventListener('focusin', e => { if (e.target.matches('.kin') && e.target.value === e.target.dataset.mask) e.target.select(); });
  root.addEventListener('input', e => {
    const t = e.target; if (!t.matches('.kin')) return;
    KB.typed = t.value; t.classList.toggle('hide', !!t.value && t.value !== t.dataset.mask);   // 不用 type=password：浏览器会弹「保存密码」
    const b = t.closest('.keyrow').querySelector('[data-kb="go"]'); if (b) b.textContent = KB.btn(getK());
  });
  root.addEventListener('focusout', e => {
    const t = e.target; if (!t.matches('.kin') || t.value.trim()) return;
    t.value = t.dataset.mask; t.classList.remove('hide'); KB.typed = null;
    const b = t.closest('.keyrow').querySelector('[data-kb="go"]'); if (b) b.textContent = KB.btn(getK());
  });
  root.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches('.kin')) { e.preventDefault(); root.querySelector('[data-kb="go"]')?.click(); } });
  root.addEventListener('click', e => {
    const b = e.target.closest('[data-kb]'); if (!b) return;
    const k = getK(), act = b.dataset.kb;
    if (act === 'go') {
      const v = (root.querySelector('.kin')?.value || '').trim();
      if (k.set && (!v || v === k.mask)) return KB.run({ act: 'test' }, redraw, apiFn);
      if (!v) { KB.st = { ph: 'fail', text: '先把 Key 粘进来' }; return redraw(); }
      return KB.run({ act: 'save', key: v }, redraw, apiFn);
    }
    if (act === 'retry' && KB.st?.last) return KB.run(KB.st.last, redraw, apiFn);
    if (act === 'fix' && KB.st?.fail) return KB.dialog('排查', KB.fixPrompt(KB.st.fail, KB.st.last?.act === 'test'));
    if (act === 'other') return KB.dialog('换家', KB.otherPrompt());
  });
};
KB.run = async (last, redraw, apiFn) => {
  KB.st = { ph: 'busy', text: last.act === 'test' ? '在测连通…' : '在认是哪家的 Key、测连通…', last }; redraw();
  try {
    const out = last.act === 'test' ? await apiFn('key-test') : await apiFn('key', { key: last.key });
    if (out.fail) { KB.st = { ph: 'fail', text: out.fail.error, fail: out.fail, last }; return redraw(); }
    const r = out.ok; KB.typed = null;
    if (out.settings) KB.onSettings?.(out.settings);        // 新手引导要知道 Key 存好了（后台的 api() 自己会更新 DATA）
    KB.st = { ph: 'ok', text: `连通了：${r.name}${r.reported ? ' · ' + r.reported : ''} · ${r.secs} 秒`, last };
  } catch (err) { const text = err.message || '没连上'; KB.st = { ph: 'fail', text, fail: { error: text }, last }; }
  redraw();
};

/* 给本地 AI 助手的话：只写在哪、出了什么事，AI 自己知道怎么改 */
KB.home = () => KB.where || '';
KB.rel = (...p) => p.join(KB.home().includes('\\') ? '\\' : '/');      // 安装位置下面的相对路径，分隔符跟着这台电脑
KB.os = () => KB.mac ? 'Mac' : 'Windows';
KB.restart = () => KB.mac ? '右键点菜单栏的 OpenType 图标 →「退出」，再打开' : '右键托盘的 OpenType 图标 →「退出」，再双击桌面的 OpenType';
KB.fixPrompt = (f, saved) => [
  `OpenType（语音输入，${KB.os()} 版）${f.name ? '连不上大模型' : '填大模型的 API Key 时出错'}，帮我排查。`,
  f.name ? `连的是：${f.name} ${f.url || ''}，模型 ${f.model}。报错：${f.error}` : `报错：${f.error}`,
  `文件在 ${KB.home()}：settings.json 里的 llm_api（没有这项就用 ${KB.rel('LLM', 'default.py')}）、.env${f.env ? ' 里的 ' + f.env : ''}${saved ? '' : '（这个 Key 还没存，要用就让我自己填进去）'}、日志 ${KB.rel('logs', 'client_latest.log')}。`
    + (f.name ? '' : '要换成别家的模型：llm_api 写成 {"provider": "openai", "api_url": "OpenAI 兼容地址", "model": "模型名", "key_env": "放 Key 的变量名"}。'),
  `Key 别让我发给你，也别打印。改 settings.json 前先让我退出 OpenType（${KB.restart()}），改完再打开。`,
].join('\n');
KB.otherPrompt = () => [
  `OpenType（语音输入，${KB.os()} 版）整理文字用的大模型，我想换成：（这里写哪家、哪个模型）。帮我配好、测通。`,
  `文件在 ${KB.home()}：在 settings.json 里加一项 "llm_api": {"provider": "openai", "api_url": "OpenAI 兼容地址", "model": "模型名", "key_env": "放 Key 的变量名"}（本机 Ollama 的 provider 填 ollama）；`
    + `Key 放 .env：加一行「变量名=」，我自己粘进去，别让我发给你，也别打印。日志是 ${KB.rel('logs', 'client_latest.log')}。`,
  `改之前先让我退出 OpenType（${KB.restart()}），改完再打开。`,
].join('\n');

/* 复制好那段话，弹个窗告诉用户发给本地 AI；复制不了就把字选好让用户自己按复制 */
KB.copy = async text => {
  try { await navigator.clipboard.writeText(text); return true; } catch {}
  const t = document.createElement('textarea'); t.value = text; t.style.cssText = 'position:fixed;left:-9999px;top:0';
  document.body.append(t); t.select();
  let ok = false; try { ok = document.execCommand('copy'); } catch {}
  t.remove(); return ok;
};
KB.dialog = async (why, text) => {
  const ok = await KB.copy(text), d = document.createElement('dialog');
  const go = why === '排查' ? '排查' : '帮你换';
  d.className = 'kdlg';
  d.innerHTML = `<h3>${ok ? '提示词已经复制好' : '没能自动复制'}</h3>
    <p>${ok ? `请把它发送给你的本地 AI（Claude Code、Cursor、Codex 都行），让它${go}。` : `下面的字已经选好了，按 ${KB.mac ? '⌘C' : 'Ctrl+C'} 复制，再发给你的本地 AI，让它${go}。`}</p>
    <textarea readonly rows="7" aria-label="提示词">${esc(text)}</textarea>
    <div class="kdlg-b"><button class="btn pri" type="button">好</button></div>`;
  document.body.append(d);
  d.querySelector('button').addEventListener('click', () => d.close());
  d.addEventListener('close', () => d.remove());
  d.showModal();
  const ta = d.querySelector('textarea');
  if (!ok) { ta.focus(); ta.select(); } else d.querySelector('button').focus();
};

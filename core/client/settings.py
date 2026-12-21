# coding: utf-8
"""
后台里改设置：热词、替换规则、改写预设、开始 / 结束键、放弃键、打字速度、录音留几条、整理风格（含按软件分的箱子）、大模型的 API Key

- 热词和规则直接写回 hot.txt / hot-rule.txt（注释和分组都留着），写完马上重新加载
- 大模型的 API Key：认出是哪家、连通了才写回 .env（只改那一行），换了家再写 settings.json 的 llm_api，马上生效
- 其它的存 settings.json（只存和 config_client.py 默认值不一样的），改完马上生效，不用重启
后台页面通过 dashboard_server 调这里的 handle(action, body)
"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from pathlib import Path

import config_client
from config_client import ClientConfig as Config
from . import logger


class Invalid(ValueError):
    """填的东西不对：原样显示给用户看"""


# 能当开始 / 结束键的：单独按一下不会打出字、也不会在软件里干别的事的键
# （左 Alt 单按会激活菜单栏，Shift 单按会切中英文，Win 单按会弹开始菜单，所以不放）
START_KEYS = {'ctrl', 'ctrl_l', 'ctrl_r', 'alt_r', 'alt_gr', 'caps_lock', 'scroll_lock', 'pause', 'insert', 'menu',
              'x1', 'x2'} | {f'f{i}' for i in range(1, 25)}
CANCEL_KEYS = {'esc', 'pause', 'insert', 'scroll_lock'} | {f'f{i}' for i in range(1, 25)}
MODIFIERS = {'ctrl', 'ctrl_l', 'ctrl_r', 'alt_r', 'alt_gr'}     # 不拦：组合键（Ctrl+C）照常能用
MOUSE_KEYS = {'x1', 'x2'}
if sys.platform == 'darwin':
    # Mac：右 ⌘、左 Option、fn 单按都不干别的，也能当开始键（左 ⌘ 单按也没事，但常用组合太多，不放）
    START_KEYS |= {'cmd_r', 'alt_l', 'fn'}
    MODIFIERS |= {'cmd_r', 'alt_l', 'fn'}
MAX_SHORTCUTS = 3
MAX_PRESETS = 9
MAX_BOXES = 12                       # 整理风格的箱子
MAX_BOX_APPS = 80
MAX_TRAY = 60                        # 托盘里放着的软件
EXE = re.compile(r'^[^\\/:*?"<>|\s][^\\/:*?"<>|]{0,78}\.(exe|app)$', re.I)     # 只是 exe 文件名（不带路径）；Mac 上是 .app 文件名（core/mac/apps.py）

HOT_MARK = '# ====== 在后台加的 ======'
RULE_MARK = '# ====== 在后台加的规则 ======'
_file_lock = threading.Lock()


def _text(v, what: str, limit: int, empty_ok: bool = False) -> str:
    v = '' if v is None else str(v).strip()
    if not v and not empty_ok:
        raise Invalid(f'{what}不能空着')
    if len(v) > limit:
        raise Invalid(f'{what}最多 {limit} 个字')
    if '\n' in v or '\r' in v:
        raise Invalid(f'{what}不能换行')
    return v


def read_lines(path: Path):
    """去掉注释和空行的内容行（和导出给后台的一样）"""
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    return [l.strip() for l in lines if l.strip() and not l.lstrip().startswith('#')]


def _load(path: Path):
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return [], '\n'
    nl = '\r\n' if b'\r\n' in raw else '\n'
    return raw.decode('utf-8').replace('\r\n', '\n').split('\n'), nl


def _save_lines(path: Path, lines, nl: str):
    while lines and lines[-1] == '':
        lines.pop()
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_bytes((nl.join(lines) + nl).encode('utf-8'))
    os.replace(tmp, path)


def _append(lines, mark: str, line: str):
    if mark not in (l.strip() for l in lines):
        while lines and lines[-1] == '':
            lines.pop()
        lines += ['', mark]
    lines.append(line)


def _content(line: str) -> bool:
    st = line.strip()
    return bool(st) and not st.startswith('#')


# ---------- 热词：每行「词 | 听成的样子 | ……」 ----------
def set_word(path: Path, word: str, aliases, old: str = '') -> None:
    word = _text(word, '词', 40)
    if '|' in word:
        raise Invalid('词里不能有 |')
    al = []
    for a in aliases or []:
        a = _text(a, '听成的样子', 40, empty_ok=True)
        if not a:
            continue
        if '|' in a:
            raise Invalid('听成的样子里不能有 |')
        if a.lower() != word.lower() and a.lower() not in (x.lower() for x in al):
            al.append(a)
    if len(al) > 12:
        raise Invalid('听成的样子最多 12 个')
    with _file_lock:
        lines, nl = _load(path)
        head = lambda l: l.split('|')[0].strip().lower()
        if old and old.lower() != word.lower():                   # 改名：旧的那行拿掉
            lines = [l for l in lines if not (_content(l) and head(l) == old.lower())]
        for i, l in enumerate(lines):
            if _content(l) and head(l) == word.lower():
                if old and old.lower() != word.lower():     # 改名改成了已有的词：两边听成的样子合起来
                    for a in (x.strip() for x in l.split('|')[1:]):
                        if a and a.lower() not in (x.lower() for x in al):
                            al.append(a)
                lines[i] = ' | '.join([word] + al)
                break
        else:
            _append(lines, HOT_MARK, ' | '.join([word] + al))
        _save_lines(path, lines, nl)


def delete_word(path: Path, word: str) -> None:
    word = _text(word, '词', 40)
    with _file_lock:
        lines, nl = _load(path)
        keep = [l for l in lines if not (_content(l) and l.split('|')[0].strip().lower() == word.lower())]
        if len(keep) == len(lines):
            raise Invalid(f'没找到「{word}」')
        _save_lines(path, keep, nl)


# ---------- 替换规则：每行「正则 = 换成」 ----------
def _rule_of(line: str):
    if not _content(line):
        return None
    parts = line.split(' = ')
    return parts[0].strip() if len(parts) == 2 else None


def set_rule(path: Path, pattern: str, repl: str, old: str = '') -> None:
    pattern = _text(pattern, '要换掉的', 120)
    repl = _text(repl, '换成', 120)
    if ' = ' in pattern or ' = ' in repl:
        raise Invalid('规则里不能有「 = 」（前后带空格的等号）')
    if pattern.startswith('#'):
        raise Invalid('要换掉的不能用 # 开头')
    try:
        re.compile(pattern)
    except re.error as e:
        raise Invalid(f'要换掉的这一段不是有效的正则：{e}')
    with _file_lock:
        lines, nl = _load(path)
        targets = {pattern, old} - {''}
        new = f'{pattern} = {repl}'
        for i, l in enumerate(lines):
            if _rule_of(l) in targets:
                lines[i] = new
                lines = lines[:i + 1] + [x for x in lines[i + 1:] if _rule_of(x) not in targets]
                break
        else:
            _append(lines, RULE_MARK, new)
        _save_lines(path, lines, nl)


def delete_rule(path: Path, pattern: str) -> None:
    pattern = _text(pattern, '规则', 120)
    with _file_lock:
        lines, nl = _load(path)
        keep = [l for l in lines if _rule_of(l) != pattern]
        if len(keep) == len(lines):
            raise Invalid('没找到这条规则')
        _save_lines(path, keep, nl)


# ---------- 整理风格的箱子：[{name, style, apps: [exe 文件名小写]}] ----------
def clean_style(v) -> str:
    v = ' '.join(str(v or '').split())
    if len(v) > 200:
        raise Invalid('风格写短一点（200 字以内）')
    return v


def clean_profiles(items) -> list:
    if not isinstance(items, list) or len(items) > MAX_BOXES:
        raise Invalid(f'箱子最多 {MAX_BOXES} 个')
    out, names, owner = [], set(), {}
    for p in items:
        if not isinstance(p, dict):
            raise Invalid('箱子的格式不对')
        name = _text(p.get('name'), '箱子名', 12)
        if name in names:
            raise Invalid(f'有两个箱子都叫「{name}」')
        names.add(name)
        apps = p.get('apps') or []
        if not isinstance(apps, list) or len(apps) > MAX_BOX_APPS:
            raise Invalid(f'一个箱子最多放 {MAX_BOX_APPS} 个软件')
        keep = []
        for a in apps:
            a = str(a or '').strip().lower()
            if not EXE.match(a):
                raise Invalid(f'「{a[:40]}」不是软件的 exe 名')
            if a in owner and owner[a] != name:
                raise Invalid(f'{a} 同时在「{owner[a]}」和「{name}」里')
            if a not in keep:
                owner[a] = name
                keep.append(a)
        out.append({'name': name, 'style': clean_style(p.get('style')), 'apps': keep})
    return out


def clean_tray(items) -> list:
    if not isinstance(items, list) or len(items) > MAX_TRAY:
        raise Invalid(f'托盘里最多放 {MAX_TRAY} 个软件')
    out = []
    for a in items:
        a = str(a or '').strip().lower()
        if not EXE.match(a):
            raise Invalid(f'「{a[:40]}」不是软件的 exe 名')
        if a not in out:
            out.append(a)
    return out


# ---------- 大模型的 API Key：认出是哪家、真的连一次，连通了才写进 .env（只改那一行）；换了家写 settings.json 的 llm_api ----------
_KEY_FORM = re.compile(r'^[A-Za-z0-9._-]{16,300}$')


def env_path() -> Path:
    return Path(config_client.BASE_DIR) / '.env'            # Windows：程序文件夹；Mac：~/Library/Application Support/OpenType


def key_status(provider: str = '') -> dict:
    """后台显示用：打了码的 Key、哪家（provider：现在用的，见 history._settings）、放在哪个变量；完整的 Key 不发给页面"""
    from .llm.llm_role_loader import key_env
    from .llm.llm_vendors import VENDORS, mask
    env = key_env()
    k = os.environ.get(env, '') if env else ''
    v = VENDORS.get(provider)
    return {'set': bool(k), 'mask': mask(k) if k else '', 'env': env, 'vendor': v.name if v else provider,
            'builtin': bool(v) or not provider, 'file': str(env_path())}


def clean_key(v) -> str:
    v = ''.join(str(v or '').split()).strip('"\'')           # 复制时带进来的空格、换行、引号
    v = v.split('=')[-1]                                     # 整行贴进来的：DEEPSEEK_API_KEY=sk-...
    if v and not _KEY_FORM.match(v):
        raise Invalid('这不像 API Key：看看有没有复制全')
    return v


def write_env(var: str, value: str) -> None:
    """.env 里 var 那一行改成 var=value（没有就加在最后）；别的行、注释、BOM、换行照留"""
    path = env_path()
    line_rx = re.compile(r'^\s*(#\s*)?' + re.escape(var) + r'\s*=')     # Mac 的模板里这行是注释掉的：# DEEPSEEK_API_KEY=sk-...
    with _file_lock:
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            raw = b''
        bom = raw.startswith(b'\xef\xbb\xbf')                # 记事本存过的可能带 BOM：照留
        try:
            text = (raw[3:] if bom else raw).decode('utf-8')
        except UnicodeDecodeError:
            text = raw.decode('gbk', errors='replace')       # 旧记事本按 ANSI 存的：读出来，存回 UTF-8
        nl = '\r\n' if '\r\n' in text else '\n' if text else os.linesep
        lines = text.replace('\r\n', '\n').split('\n') if text else []
        hits = [i for i, l in enumerate(lines) if line_rx.match(l)]
        live = [i for i in hits if not lines[i].lstrip().startswith('#')]
        new = f'{var}={value}'
        if live or hits:
            lines[(live or hits)[0]] = new                   # 读的时候第一行算数（config_client._load_env_file），改它
        else:
            while lines and lines[-1] == '':
                lines.pop()
            lines.append(new)
        while lines and lines[-1] == '':
            lines.pop()
        tmp = path.with_name('.env.tmp')
        try:
            tmp.write_bytes((b'\xef\xbb\xbf' if bom else b'') + (nl.join(lines) + nl).encode('utf-8'))
            if os.name != 'nt':
                os.chmod(tmp, 0o600)                         # 只有自己能读
            os.replace(tmp, path)
        except OSError as e:
            tmp.unlink(missing_ok=True)
            raise Invalid(f'.env 写不进去（{e.strerror or e}）：OpenType 放在只读的文件夹里的话，挪到别处再试')


# ---------- settings.json ----------
def _plain(k, v):
    if k == 'edit_presets':
        return [list(p) for p in v]
    if k == 'shortcuts':
        return [dict(s) for s in v if s.get('enabled', True)]
    return v


_SAVE_LOCK = threading.Lock()      # 后台的请求各走一个线程：同时存托盘和箱子时别抢同一个临时文件（Windows 上会拒绝访问）


def save_settings() -> None:
    """只存和默认值不一样的；全都一样就删掉 settings.json"""
    with _SAVE_LOCK:
        diff = {k: _plain(k, getattr(Config, k)) for k in config_client.EDITABLE
                if _plain(k, getattr(Config, k)) != _plain(k, config_client.DEFAULTS[k])}
        path = Path(config_client.SETTINGS_FILE)
        if not diff:
            path.unlink(missing_ok=True)
            return
        tmp = path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(diff, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        for i in range(10):                # 别的程序（杀毒、正在读它的）刚好开着 settings.json 时，Windows 不让替换：等一下再试
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if i == 9:
                    raise
                time.sleep(.05)


class SettingsEditor:
    def __init__(self, app):
        self.app = app
        self.base = Path(app.base_dir)
        self.hot, self.rule = self.base / 'hot.txt', self.base / 'hot-rule.txt'

    ACTIONS = ('state', 'word', 'word-del', 'rule', 'rule-del', 'presets', 'keys', 'capture', 'capture-cancel', 'prefs', 'reset',
               'live', 'welcome', 'open-dash', 'practice', 'profiles', 'tray', 'apps', 'hot-restore', 'tone', 'key', 'key-test',
               'update', 'update-check', 'update-start', 'update-cancel', 'update-apply', 'update-page')
    READ_ONLY = ('state', 'capture', 'capture-cancel', 'live', 'welcome', 'open-dash', 'practice', 'apps', 'tone', 'key-test',
                 'update', 'update-check', 'update-start', 'update-cancel', 'update-apply', 'update-page')

    def handle(self, action: str, body: dict) -> dict:
        if action not in self.ACTIONS:
            raise Invalid('不认识的操作')
        out = getattr(self, 'do_' + action.replace('-', '_'))(body if isinstance(body, dict) else {})
        if action not in self.READ_ONLY:              # 改了东西：后台数据也刷新一下
            threading.Thread(target=self.app.history.export, name='HistoryExport', daemon=True).start()
        return out

    def do_state(self, b):
        """页面打开时先拿一份现在的（data.js 可能还是上一次导出的）"""
        return {**self._words_only(), **self._rules_only(), 'settings': self.app.history._settings()}

    def do_live(self, b):
        """新手引导页面隔一会儿来问：刚才发生了什么（开始录音 / 放弃 / 上屏 / 记住）、在不在录音、音量多大、识别引擎连上没有"""
        from . import live
        try:
            since = int(b.get('since', -1))
        except (TypeError, ValueError):
            since = -1
        seq, events = live.since(since)
        st = getattr(self.app, 'state', None)
        rec = bool(getattr(st, 'recording', False))
        return {'seq': seq, 'events': events, 'recording': rec, 'level': round(live.level(), 3) if rec else 0,
                'engine': bool(getattr(st, 'is_connected', False))}

    def do_practice(self, b):
        """新手引导「纠错」那步：放一句认错了的识别原文（最多 60 字，只在内存里，半小时后就不参考了）"""
        raw = str(b.get('raw') or '').strip()
        if not raw or len(raw) > 60 or '\n' in raw:
            raise Invalid('练习的句子不对')
        self.app.learner.practice(raw)
        return {}

    def do_welcome(self, b):
        threading.Thread(target=self.app.history.open_welcome, name='OpenWelcome', daemon=True).start()
        return {}

    def do_open_dash(self, b):
        threading.Thread(target=self.app.history.open_dashboard, name='OpenDashboard', daemon=True).start()
        return {}

    def do_tone(self, b):
        """新手引导「语气」那步：刚说的一句话，按引导里那几个做好的箱子的风格各整理一遍，给你看区别
        和听写整理走同一条路（箱子的风格换掉「保留原话」那条），几个箱子同时问；不上屏、不记历史"""
        text = str(b.get('text') or '').strip()
        styles = b.get('styles')
        if not text:
            raise Invalid('没收到说的话')
        if len(text) > 300:
            raise Invalid('这句话太长了，说短一点再试')
        if not isinstance(styles, list) or not 1 <= len(styles) <= 3:
            raise Invalid('箱子不对')
        styles = [clean_style(s) for s in styles]
        llm = getattr(self.app, 'llm', None)
        if not Config.llm_enabled or not llm or not llm.default_role.enabled:
            raise Invalid('要先在后台「设置」里填大模型的 API Key')
        from concurrent.futures import ThreadPoolExecutor
        from .llm.llm_output_typing import tidy_list
        role = llm.default_role

        def one(style):
            msgs = llm.message_builder.build_messages(role, text, style=style)
            out = llm.processor.process(role_config=role, messages=msgs, should_stop_check=lambda: False)[0].strip()
            return text if not out or len(out) > len(text) * 1.6 + 12 else (tidy_list(out) or out)   # 和上屏前一样：长太多就当没改

        try:
            with ThreadPoolExecutor(len(styles)) as ex:
                outs = list(ex.map(one, styles))
        except Exception as e:                            # 没联网、Key 不对……告诉页面，不当成服务出错
            logger.warning(f'新手引导：按箱子整理失败: {e}')
            raise Invalid('连不上 DeepSeek，等一下再试')
        return {'outs': outs}

    # ---------- 检查更新（core/client/updater.py）：下载时后台每 0.3 秒来问一次进度 ----------
    def _upd(self):
        u = getattr(self.app, 'updater', None)
        if not u:
            raise Invalid('这个版本不能在后台里更新')
        return u

    def do_update(self, b):
        return self._upd().status()

    def do_update_check(self, b):
        u = self._upd()
        u.check_async()
        return {**u.status(), 'checking': True}

    def do_update_start(self, b):
        u = self._upd()
        try:
            u.start_download()
        except RuntimeError as e:
            raise Invalid(str(e))
        return u.status()

    def do_update_cancel(self, b):
        u = self._upd()
        u.cancel()
        return u.status()

    def do_update_apply(self, b):
        u = self._upd()
        try:
            u.apply()
        except RuntimeError as e:
            raise Invalid(str(e))
        return u.status()

    def do_update_page(self, b):
        self._upd().open_page()
        return {}

    def do_key(self, b):
        """后台「设置」、新手引导最后一步里粘贴的 API Key：认出是哪家，真的连一次，连通了才存（.env 里那一行；
        换了家再写 settings.json 的 llm_api），马上生效不用重启。没连通什么都不改，把为什么告诉页面（页面上给「重试」「排查」）"""
        from .llm.llm_vendors import VENDORS, Vendor, clean_api, connect, detect, remember
        key = clean_key(b.get('key'))
        if not key:
            raise Invalid('先把 Key 粘进来')
        api = clean_api(Config.llm_api)
        cands = [VENDORS[v] for v in detect(key)]
        if api and api['provider'] not in VENDORS and api['key_env']:      # 自己配的别家（llm_api 手写的）：也拿它试
            cands.append(Vendor(api['provider'], api['provider'], api['key_env'], api['api_url'], (api['model'],), ''))
        if not cands:
            raise Invalid('认不出这是哪家的 Key：DeepSeek、豆包、元宝的直接粘贴就行；别家的点「排查」，让你电脑上的 AI 助手帮你配')
        role = self.app.llm.default_role if getattr(self.app, 'llm', None) else None
        ds_model = role.model if role and not api and role.provider == 'deepseek' else ''
        tried = [connect(v, key, ds_model) for v in cands[:1]]
        for v in cands[1:]:
            if tried[-1]['ok']:
                break
            tried.append(connect(v, key, ds_model))
        r = tried[-1] if tried[-1]['ok'] else next((t for t in tried if t['kind'] != 'auth'), tried[0])
        if not r['ok']:
            logger.info(f'后台：Key 没连通（{r["name"]} / {r["model"]}）：{r["error"]}')
            return {'fail': r}
        write_env(r['env'], key)
        os.environ[r['env']] = key
        from types import SimpleNamespace
        remember(SimpleNamespace(provider=r['vendor'], api_url='' if r['vendor'] == 'deepseek' else r['url'], model=r['model']), r.get('reported', ''))
        if r['vendor'] == 'deepseek':
            Config.llm_api = {}                                             # 回到 default.py（DeepSeek）
        elif r['vendor'] in VENDORS:
            Config.llm_api = {'provider': r['vendor'], 'api_url': r['url'], 'model': r['model'], 'key_env': r['env']}
        save_settings()
        logger.info(f'后台：Key 连通了，整理改用 {r["name"]} / {r["model"]}（{r["secs"]} 秒）')
        return {'ok': r, 'settings': self.app.history._settings()}

    def do_key_test(self, b):
        """测一下现在存着的 Key 连不连得通（什么都不改）"""
        from .llm.llm_constants import APIConfig
        from .llm.llm_role_loader import key_env
        from .llm.llm_vendors import VENDORS, ping, remember
        role = self.app.llm.default_role if getattr(self.app, 'llm', None) else None
        env = key_env()
        key = os.environ.get(env, '') if env else ''
        if not role or not role.module_name:
            raise Invalid('大模型配置读不了：看看 LLM/default.py')
        if not key and role.provider not in ('ollama', 'lmstudio'):
            raise Invalid('还没填 Key')
        v = VENDORS.get(role.provider)
        url = role.api_url or APIConfig.DEFAULT_API_URLS.get(role.provider, '')
        r = ping(role.provider, url, role.model, key, v.name if v else role.provider, v.console if v else '')
        r.update(vendor=role.provider, name=v.name if v else role.provider, url=url, model=role.model, env=env)
        if r['ok']:
            remember(role, r.get('reported', ''))
            return {'ok': r, 'settings': self.app.history._settings()}
        return {'fail': r}

    def _words_only(self):
        return {'hotwords': read_lines(self.hot)}

    def _rules_only(self):
        return {'rules': [l for l in read_lines(self.rule) if ' = ' in l]}

    # 热词和规则：写完马上重新加载（不等文件监控那几秒），自动学词的「撤销」作废（它记的是改之前的整个文件）
    def _words(self):
        self.app.hotword._load_hot()
        self.app.learner._undo = None
        return self._words_only()

    def _rules(self):
        self.app.hotword._load_rule()
        return self._rules_only()

    def do_word(self, b):
        set_word(self.hot, b.get('word'), b.get('aliases') or [], b.get('old') or '')
        return self._words()

    def do_word_del(self, b):
        delete_word(self.hot, b.get('word'))
        return self._words()

    def do_hot_restore(self, b):
        """把自动清理掉的一个热词（或它的一个认错写法）放回去"""
        got = self.app.hot_clean.restore(str(b.get('id') or ''))
        if not got:
            raise Invalid('没找到这一条，可能已经恢复过了')
        return {**self._words(), 'hot_removed': self.app.hot_clean.recent()}

    def do_rule(self, b):
        set_rule(self.rule, b.get('pattern'), b.get('repl'), b.get('old') or '')
        return self._rules()

    def do_rule_del(self, b):
        delete_rule(self.rule, b.get('pattern'))
        return self._rules()

    def do_presets(self, b):
        items = b.get('presets')
        if not isinstance(items, list) or len(items) > MAX_PRESETS:
            raise Invalid(f'预设最多 {MAX_PRESETS} 个')
        out, names = [], set()
        for p in items:
            if not isinstance(p, dict):
                raise Invalid('预设格式不对')
            name = _text(p.get('name'), '预设名', 6)
            if name in names:
                raise Invalid(f'「{name}」重名了')
            names.add(name)
            ask = p.get('ask')
            ask = None if ask is None else _text(ask, f'「{name}」的要求', 300)
            out.append((name, ask, _text(p.get('desc'), f'「{name}」的说明', 24, empty_ok=True)))
        Config.edit_presets = out
        self.app.shortcut.reload_presets()
        save_settings()
        return {'settings': self.app.history._settings()}

    def do_keys(self, b):
        keys = b.get('shortcuts')
        if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_SHORTCUTS:
            raise Invalid(f'开始 / 结束键要有 1～{MAX_SHORTCUTS} 个')
        cancel = str(b.get('cancel_key', Config.cancel_key)).lower()
        if cancel not in CANCEL_KEYS:
            raise Invalid('放弃键只能是 Esc、F1～F24、Pause、Insert 或 ScrollLock')
        out, seen = [], set()
        for k in keys:
            name = str((k or {}).get('key', '')).lower()
            if name not in START_KEYS:
                raise Invalid(f'「{name}」不能当开始 / 结束键')
            if name in seen:
                raise Invalid('同一个键用了两次')
            if name == cancel:
                raise Invalid('开始键和放弃键不能是同一个')
            seen.add(name)
            out.append({'key': name, 'type': 'mouse' if name in MOUSE_KEYS else 'keyboard',
                        'suppress': name not in MODIFIERS, 'hold_mode': bool(k.get('hold')), 'enabled': True})
        old = (Config.shortcuts, Config.cancel_key)
        Config.shortcuts, Config.cancel_key = out, cancel
        from .shortcut.shortcut_config import Shortcut
        try:
            self.app.shortcut.apply_shortcuts([Shortcut(**s) for s in out])
        except RuntimeError as e:
            Config.shortcuts, Config.cancel_key = old
            raise Invalid(str(e))
        save_settings()
        return {'settings': self.app.history._settings()}

    def do_capture(self, b):
        slot = b.get('slot', 'start')
        try:
            got = self.app.shortcut.capture(timeout=10)
        except RuntimeError as e:
            raise Invalid(str(e))
        if not got:
            return {'key': None}
        allowed = CANCEL_KEYS if slot == 'cancel' else START_KEYS
        ok = got['key'] in allowed
        why = '' if ok else ('这个键平时打字要用，换一个吧：右 Ctrl、右 Alt、CapsLock、F1～F24、鼠标侧键都行'
                             if slot != 'cancel' else '放弃键用 Esc、F1～F24、Pause、Insert 或 ScrollLock')
        return {'key': got['key'], 'ok': ok, 'why': why}

    def do_capture_cancel(self, b):
        self.app.shortcut.cancel_capture()
        return {}

    def do_prefs(self, b):
        if 'typing_cpm' in b:
            try:
                v = int(b['typing_cpm'])
            except (TypeError, ValueError):
                raise Invalid('打字速度填一个数')
            if not 5 <= v <= 300:
                raise Invalid('打字速度填 5～300 之间')
            Config.typing_cpm = v
        if 'audio_keep' in b:
            try:
                v = int(b['audio_keep'])
            except (TypeError, ValueError):
                raise Invalid('录音条数填一个数')
            if not 0 <= v <= 1000:
                raise Invalid('录音条数填 0～1000（0 = 全部留着）')
            Config.audio_keep = v
            if Config.save_audio:
                from .audio.file_manager import prune_recordings
                prune_recordings(v)
        if 'polish_style' in b:
            Config.polish_style = clean_style(b['polish_style'])
        if 'dictate_preset' in b:                         # 新手引导「换预设」那步练完，放回练之前的
            name = str(b['dictate_preset'] or '')
            if name and name not in [n for n, ask, _ in Config.edit_presets if ask]:
                raise Invalid(f'没有叫「{name}」的预设')
            Config.dictate_preset = name
        save_settings()
        return {'settings': self.app.history._settings()}

    def do_profiles(self, b):
        """整理风格的箱子：整排发过来、整排存（拖一个软件进箱子也是存整排）"""
        Config.polish_profiles = clean_profiles(b.get('profiles'))
        save_settings()
        n = sum(len(p['apps']) for p in Config.polish_profiles)
        logger.info(f'后台：整理风格的箱子 {len(Config.polish_profiles)} 个，分进去的软件 {n} 个')
        return {'settings': self.app.history._settings()}

    def do_tray(self, b):
        """托盘里放着的软件：整排发过来、整排存（拖进托盘、拖进箱子、丢进垃圾桶都是存整排）"""
        Config.tray_apps = clean_tray(b.get('apps'))
        save_settings()
        logger.info(f'后台：托盘里的软件 {len(Config.tray_apps)} 个')
        return {'settings': self.app.history._settings()}

    def do_apps(self, b):
        """「整理风格」下面那堆图标：用过的、正开着的、开始菜单里装了的（第一次要读 exe 的名字和图标，之后有缓存）"""
        used = {}
        for r in self.app.history.load():
            if r.get('app') and r.get('kind') != 'edit':
                k = r['app'].lower()
                used[k] = used.get(k, 0) + 1
        apps = self.app.history.apps.candidates(used)
        if Config.tray_apps is None:                         # 第一次：挑十个左右放进托盘，存下来，以后就不再挑了
            boxed = {a for p in Config.polish_profiles for a in p['apps']}
            Config.tray_apps = self.app.history.apps.initial_tray(apps, used, skip=boxed | set(getattr(Config, 'legacy_hidden', None) or []))
            save_settings()
            logger.info(f'后台：第一次打开整理风格，托盘里先放了 {len(Config.tray_apps)} 个：{", ".join(Config.tray_apps)}')
        return {'apps': apps, 'tray': Config.tray_apps}

    def do_reset(self, b):
        """预设、键、打字速度、录音条数、默认整理风格回到 config_client.py 的默认值（热词、按软件分的箱子、托盘里的软件、用哪家的大模型不动）"""
        D = config_client.DEFAULTS
        shortcuts = [dict(s) for s in D['shortcuts'] if s.get('enabled', True)]
        keys = [k for k in config_client.EDITABLE if k not in ('polish_profiles', 'tray_apps', 'llm_api')]
        old = {k: getattr(Config, k) for k in keys}
        for k in keys:
            setattr(Config, k, [dict(s) for s in D['shortcuts']] if k == 'shortcuts' else D[k])
        from .shortcut.shortcut_config import Shortcut
        try:
            self.app.shortcut.apply_shortcuts([Shortcut(**s) for s in shortcuts])
        except RuntimeError as e:
            for k, v in old.items():
                setattr(Config, k, v)
            raise Invalid(str(e))
        self.app.shortcut.reload_presets()
        save_settings()
        logger.info('后台：设置回到默认')
        return {'settings': self.app.history._settings()}

# coding: utf-8
"""
听写历史与后台数据

每次上屏追加一条记录到 dashboard/history.jsonl（只存本机），
并重新生成 dashboard/data.js 给后台页面（dashboard/index.html）读取。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from config_client import BASE_DIR, ClientConfig as Config, __version__
from core.version import VERSION as APP_VERSION
from . import logger
from .appinfo import AppRegistry

RECENT_LIMIT = 800       # 后台页面里最多带多少条明细
TEXT_LIMIT = 600         # 每条明细最多带多少字

# 与 TextOutput.count_semantic_units 一致：中文字=1，英文单词=1，连续数字=1
_UNIT_RE = re.compile(r'[一-鿿㐀-䶿豈-﫿]|[a-zA-Z]+|\d+')


def count_units(text: str) -> int:
    return len(_UNIT_RE.findall(text or ''))


DASHBOARD_TITLE = 'OpenType · 后台'   # 与 dashboard/index.html 的 <title> 一致
WELCOME_TITLE = 'OpenType · 新手引导'   # 与 dashboard/welcome.html 的 <title> 一致


def _launch(url: str, w: int, h: int, pos=None, title: str = DASHBOARD_TITLE) -> bool:
    """用 Edge / Chrome 的应用窗口打开（没有标签栏、地址栏）；都没装返回 False。Mac：OpenType 自己开一个原生窗口（WKWebView）"""
    if sys.platform == 'darwin':
        if url.startswith('file:'):
            subprocess.Popen(['open', url])               # 后台服务没开：用默认浏览器看（只能看，不能改）
            return True
        from core.ui.macos_app import open_window
        open_window(url, title, w, h, center=pos is not None)
        return True
    local = os.environ.get('LOCALAPPDATA', '')
    for exe in (r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
                os.path.join(local, r'Microsoft\Edge\Application\msedge.exe'),
                r'C:\Program Files\Google\Chrome\Application\chrome.exe',
                os.path.join(local, r'Google\Chrome\Application\chrome.exe')):
        if exe and os.path.exists(exe):
            args = [exe, f'--app={url}', f'--window-size={w},{h}']
            if pos:
                args.append(f'--window-position={pos[0]},{pos[1]}')
            subprocess.Popen(args)
            return True
    return False


def _focus_window(title: str) -> bool:
    """标题完全一致的浏览器窗口已经开着 → 还原并切到前面，返回 True

    只认 Edge / Chrome 的窗口（类名 Chrome_WidgetWin_1）。任务栏会给网页窗口建同名的
    Windows.Internal.Shell.TabProxyWindow（属于 explorer.exe），窗口关了它还留着；
    只按标题找就会找到它，以为后台开着，结果什么也不弹。
    """
    if sys.platform == 'darwin':
        from core.ui.macos_app import focus_window
        return focus_window(title)
    if sys.platform != 'win32':
        return False
    import ctypes
    from ctypes import wintypes as wt
    u = ctypes.WinDLL('user32')
    u.FindWindowExW.restype = wt.HWND
    u.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
    u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
    for arg in ('ShowWindow', 'SetForegroundWindow', 'IsWindowVisible'):
        getattr(u, arg).argtypes = [wt.HWND] + ([ctypes.c_int] if arg == 'ShowWindow' else [])
    hwnd = None
    while True:
        hwnd = u.FindWindowExW(None, hwnd, 'Chrome_WidgetWin_1', title)
        if not hwnd:
            return False
        if u.IsWindowVisible(hwnd):
            break
    u.ShowWindow(hwnd, 9)          # SW_RESTORE：最小化了就还原
    if not u.SetForegroundWindow(hwnd):
        # 不是用户刚点过的程序时 Windows 不让抢前台：临时置顶再取消，至少让它露出来
        u.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0003 | 0x0040)   # HWND_TOPMOST，不改大小位置，显示
        u.SetWindowPos(hwnd, wt.HWND(-2), 0, 0, 0, 0, 0x0003 | 0x0040)   # HWND_NOTOPMOST
    return True


def _read_lines(path: Path):
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    return [l.strip() for l in lines if l.strip() and not l.lstrip().startswith('#')]


class HistoryStore:
    def __init__(self, base_dir: Path, app=None):
        self.base = Path(base_dir)
        self.dir = self.base / 'dashboard'
        self.file = self.dir / 'history.jsonl'
        self.app = app
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()   # 两个导出线程同时写 data.js.tmp 会互相踩
        self.apps = AppRegistry(self.dir)

    # ---------- 写入 ----------
    def record(self, **rec) -> None:
        """追加一条听写记录，然后在后台线程里刷新 data.js"""
        from . import live
        live.emit('result', edit=rec.get('kind') == 'edit' or rec.get('role') == '改写', role=rec.get('role') or '',
                  n=count_units(rec.get('out', '')))
        if not getattr(Config, 'history', True):
            return
        rec.setdefault('ts', time.time())
        rec['n'] = count_units(rec.get('out', ''))
        rec['nr'] = count_units(rec.get('raw', ''))
        try:
            with self._lock:
                self.dir.mkdir(parents=True, exist_ok=True)
                with open(self.file, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        except OSError as e:
            logger.warning(f"写入听写历史失败: {e}")
            return
        threading.Thread(target=self.export, name='HistoryExport', daemon=True).start()

    def load(self):
        records = []
        try:
            with open(self.file, encoding='utf-8') as f:
                for line in f:
                    try:
                        records.append(json.loads(line))
                    except ValueError:
                        continue
        except OSError:
            pass
        return records

    # ---------- 导出给后台页面 ----------
    def _settings(self):
        from .settings import key_status
        from .llm.llm_vendors import seen
        llm = getattr(self.app, 'llm', None)
        role = llm.default_role if llm else None
        default_model = role.model if role and role.enabled else ''
        presets = [{'name': str(p[0]), 'ask': p[1], 'desc': str(p[2]) if len(p) > 2 and p[2] else str(p[1] or '')[:20],
                    'own_desc': str(p[2]) if len(p) > 2 and p[2] else ''}
                   for p in (getattr(Config, 'edit_presets', None) or []) if len(p) >= 2][:9]
        try:
            from config_server import ServerConfig
            asr = ServerConfig.model_type
        except Exception:
            asr = ''
        return {
            'shortcuts': [{'key': s['key'], 'hold': s.get('hold_mode', True), 'type': s.get('type', 'keyboard')}
                          for s in Config.shortcuts if s.get('enabled', True)],
            'cancel_key': getattr(Config, 'cancel_key', 'esc'),
            'asr': asr, 'llm': default_model if Config.llm_enabled else '',
            'typing_cpm': getattr(Config, 'typing_cpm', 50), 'polish_style': getattr(Config, 'polish_style', ''),
            'polish_profiles': [dict(p) for p in getattr(Config, 'polish_profiles', None) or []],
            'tray_apps': list(Config.tray_apps) if getattr(Config, 'tray_apps', None) is not None else None,
            'audio_keep': getattr(Config, 'audio_keep', 0) if Config.save_audio else -1,
            'presets': presets, 'dictate_preset': getattr(Config, 'dictate_preset', ''), 'version': __version__,
            'key': key_status(role.provider if role and role.module_name else ''), 'home': str(BASE_DIR),
            'llm_provider': role.provider if role and role.module_name else '',     # 读不到 default.py 时是个空的配置，别当成 Ollama
            'llm_name': seen(role) if role and role.enabled else '',                # 接口回复里说的模型名；还没回过就是空的，后台就不显示模型名
            'app_version': APP_VERSION,
            'update': self.app.updater.status() if getattr(self.app, 'updater', None) else None,   # 检查更新（core/client/updater.py）
        }

    def export(self) -> None:
        """汇总历史 → dashboard/data.js（先写临时文件再替换，页面不会读到半截）"""
        with self._lock:
            records = self.load()
            days, hours, apps = {}, [0] * 24, {}
            cleaned = polished = 0
            tokens = {'in': 0, 'out': 0, 'cache': 0}
            for r in records:
                if r.get('kind') == 'edit':          # 快捷键改写：不是听写，只算 token
                    tokens['in'] += r.get('tok_in', 0); tokens['out'] += r.get('tok_out', 0)
                    tokens['cache'] += r.get('tok_cache', 0)
                    continue
                lt = time.localtime(r.get('ts', 0))
                # 每天：[字数, 秒, 次数, token 数]
                day = days.setdefault(time.strftime('%Y-%m-%d', lt), [0, 0.0, 0, 0])
                day[0] += r.get('n', 0); day[1] += r.get('dur', 0.0); day[2] += 1
                day[3] += r.get('tok_in', 0) + r.get('tok_out', 0)
                tokens['in'] += r.get('tok_in', 0); tokens['out'] += r.get('tok_out', 0)
                tokens['cache'] += r.get('tok_cache', 0)
                hours[lt.tm_hour] += r.get('n', 0)
                app = apps.setdefault(r.get('app') or '未知', [0, 0])
                app[0] += r.get('n', 0); app[1] += 1
                cleaned += max(0, r.get('nr', 0) - r.get('n', 0))
                polished += 1 if r.get('polished') else 0
            for day in days.values():
                day[1] = round(day[1], 1)
            recent = []
            for r in records[-RECENT_LIMIT:]:
                item = {k: r.get(k) for k in ('ts', 'dur', 'app', 'role', 'asr_t', 'llm_t', 'polished', 'n',
                                              'tok_in', 'tok_out', 'style', 'model')}
                item['raw'] = (r.get('raw') or '')[:TEXT_LIMIT]
                item['out'] = (r.get('out') or '')[:TEXT_LIMIT]
                audio = r.get('audio')
                item['audio'] = audio if audio and (self.base / audio).exists() else None
                recent.append(item)
            data = {
                'generated': time.time(), 'days': days, 'hours': hours,
                'apps': sorted(([k, v[0], v[1]] for k, v in apps.items()), key=lambda x: -x[1])[:12],
                'cleaned': cleaned, 'polished': polished, 'recent': recent,
                'count': sum(1 for r in records if r.get('kind') != 'edit'),
                'tokens': tokens,
                'hotwords': _read_lines(self.base / 'hot.txt'),
                'rules': [l for l in _read_lines(self.base / 'hot-rule.txt') if ' = ' in l],
                'hot_removed': self._hot_removed(),
                'settings': self._settings(),
            }
            procs = {r.get('app') for r in records if r.get('app')}
        # 应用名和图标：第一次见到的要读 exe（几十毫秒），放在锁外面，不耽误下一句写历史
        try:
            data['appinfo'] = self.apps.resolve(procs)
        except Exception as e:
            data['appinfo'] = {}
            logger.debug(f"读应用名和图标失败: {e}")
        with self._write_lock:
            try:
                self.dir.mkdir(parents=True, exist_ok=True)
                tmp = self.dir / 'data.js.tmp'
                tmp.write_text('window.CW_DATA = ' + json.dumps(data, ensure_ascii=False) + ';\n', encoding='utf-8')
                os.replace(tmp, self.dir / 'data.js')
            except OSError as e:
                logger.warning(f"生成后台数据失败: {e}")

    def _hot_removed(self):
        """自动清理掉的热词（hotclean.py），后台「热词」页能恢复"""
        hc = getattr(self.app, 'hot_clean', None) if self.app else None
        try:
            return hc.recent() if hc else []
        except Exception:
            return []

    # ---------- 打开后台 ----------
    def open_dashboard(self, refresh: bool = True) -> None:
        """用 Edge / Chrome 的应用窗口打开后台（没有就用默认浏览器）；已经开着就切到前面

        已经开着：先切到前面再刷新数据（页面每 3 秒自己重读，几秒内就是新的）——点托盘后 Windows
        只给一小会儿抢前台的机会，先导出再切常常就错过了。没开着：先导出，新页面一打开就是新数据。
        """
        if sys.platform == 'darwin' and getattr(getattr(self.app, 'dash', None), 'port', 1) is None:
            # Mac：另一个 OpenType 已经开着（这个进程马上就退出，开不了自己的窗口）：用浏览器打开那边的后台
            from .dashboard_server import running_url
            url = running_url(self.dir)
            if url:
                subprocess.Popen(['open', url])
            return
        if _focus_window(DASHBOARD_TITLE):
            if refresh:
                self.export()
            return
        if refresh:
            self.export()
        page = self.dir / 'index.html'
        if not page.exists():
            logger.warning(f"后台页面不存在: {page}")
            return
        # 有后台服务就从服务打开（能直接改设置）：自己开着的，或者正在运行的那个语音输入开着的；都没有才直接打开文件（只能看）
        from .dashboard_server import running_url
        dash = getattr(self.app, 'dash', None) if self.app else None
        url = (dash.url if dash else None) or running_url(self.dir) or page.resolve().as_uri()
        if not _launch(url, 810, 680) and sys.platform == 'win32':     # 第一次开的大小；Edge 记住了上次的大小就按它的
            os.startfile(str(page))

    def open_welcome(self) -> None:
        """新手引导：一个小窗口，放在屏幕中间；已经开着就切到前面（要有后台服务：页面要从它那里知道你按了键、说了话）"""
        if _focus_window(WELCOME_TITLE):
            return
        from .dashboard_server import running_url
        dash = getattr(self.app, 'dash', None) if self.app else None
        url = (dash.url if dash else None) or running_url(self.dir)
        if not url:
            logger.warning('后台服务没开，新手引导打不开')
            return
        w, h, pos = 540, 720, None
        if sys.platform == 'win32':
            try:
                import ctypes
                from ctypes import wintypes as wt
                u = ctypes.WinDLL('user32')
                r = wt.RECT()
                u.SystemParametersInfoW(0x30, 0, ctypes.byref(r), 0)          # SPI_GETWORKAREA：去掉任务栏的那块
                k = (u.GetDpiForSystem() or 96) / 96                          # 窗口大小按 100% 缩放算，屏幕是真像素
                h = int(min(h, (r.bottom - r.top) / k - 40))
                pos = (int((r.left + r.right) / 2 / k - w / 2), int((r.top + r.bottom) / 2 / k - h / 2))
            except Exception:
                pass
        if sys.platform == 'darwin':
            pos = (0, 0)                                  # Mac：放在屏幕中间（macos_app 按屏幕算）
        _launch(url.replace('/index.html', '/welcome.html'), w, h, pos, title=WELCOME_TITLE)

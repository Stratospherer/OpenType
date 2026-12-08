# coding: utf-8
"""
应用名和图标：文字去了哪个应用，后台要能叫出它的名字、画出它的图标

history 里只存进程名（WXWork.exe）。这里趁它还开着找到 exe，读 exe 里自带的名字（ProductName / FileDescription，
任务管理器里显示的就是它）和图标，存进 dashboard/apps.json + dashboard/icons/，以后它关了也还认得。
读不到名字就用 exe 名，读不到图标就让后台画首字。只读 exe 文件本身，不读窗口标题。
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import sys
import threading
import time
import xml.etree.ElementTree as ET
from ctypes import wintypes as wt
from pathlib import Path

from . import logger

IS_MAC = sys.platform == 'darwin'

RETRY_SECONDS = 600         # 没开着、找不到 exe 的，过这么久再找一次
ICON_PX = 64                # 存 64 像素，后台按 16~20 像素显示，高分屏也清楚
# 这些写的是「套装 / 系统」的名字，不是这个程序自己的（explorer.exe 的 ProductName 是「Microsoft Windows Operating System」）
_GENERIC = re.compile(r'operating system|microsoft office|microsoft 365|^electron$', re.I)
# 「整理风格」那堆图标里不放的：语音输入自己、系统界面的壳子（输入法候选框、开始菜单……）
_SKIP = {'start_client.exe', 'start_server.exe', 'applicationframehost.exe', 'textinputhost.exe', 'shellexperiencehost.exe',
         'startmenuexperiencehost.exe', 'lockapp.exe', 'msedgewebview2.exe', 'conhost.exe', 'systemsettings.exe',
         'opentype.app', 'python.app', 'system settings.app', 'system preferences.app', 'app store.app'}
# 开始菜单里：卸载、安装、更新、帮助这类不是打字用的；C:\Windows 下面的只留这几个能打字的
_JUNK = re.compile(r'unins|uninstall|卸载|setup|install|安装|update|升级|helper|crash|report|repair|修复|帮助|help|readme|license|config|配置', re.I)
_SYS_OK = {'cmd.exe', 'powershell.exe', 'powershell_ise.exe', 'notepad.exe', 'write.exe', 'wordpad.exe', 'mspaint.exe', 'explorer.exe'}
# 常拿来打字的软件（聊天、AI、写代码、浏览器、写东西的），按这个顺序。第一次挑托盘、搜软件排先后都用它；_FIRST 是装了就先放进去的
_FIRST = ('weixin.exe', 'wechat.exe', 'qq.exe', 'claude.exe', 'chatgpt.exe', 'antigravity.exe',
          'wechat.app', 'qq.app', 'claude.app', 'chatgpt.app', 'antigravity.app')
_TYPING = _FIRST + ('wxwork.exe', 'feishu.exe', 'lark.exe', 'dingtalk.exe', 'doubao.exe', 'kimi.exe', 'yuanbao.exe', 'cursor.exe', 'code.exe',
                    'windsurf.exe', 'trae.exe', 'kiro.exe', 'chrome.exe', 'msedge.exe', 'firefox.exe', 'telegram.exe', 'slack.exe', 'ms-teams.exe',
                    'teams.exe', 'discord.exe', 'winword.exe', 'wps.exe', 'notion.exe', 'obsidian.exe', 'typora.exe', 'onenote.exe', 'olk.exe',
                    'outlook.exe', 'notepad.exe', 'windowsterminal.exe',
                    # Mac（.app 文件名小写，见 core/mac/apps.py）
                    '企业微信.app', 'wecom.app', 'feishu.app', '飞书.app', 'lark.app', 'dingtalk.app', '钉钉.app', 'doubao.app', '豆包.app',
                    'kimi.app', 'cursor.app', 'visual studio code.app', 'windsurf.app', 'trae.app', 'kiro.app', 'google chrome.app',
                    'safari.app', 'microsoft edge.app', 'firefox.app', 'telegram.app', 'slack.app', 'microsoft teams.app',
                    'discord.app', 'microsoft word.app', 'wps office.app', 'notion.app', 'obsidian.app', 'typora.app',
                    'notes.app', 'textedit.app', 'terminal.app', 'iterm.app')
INITIAL_TRAY = 10           # 第一次打开「整理风格」时，托盘里先放几个
RECENT_DAYS = 30            # 「最近在用」：这些天里打开过


class AppRegistry:
    def __init__(self, dashboard_dir: Path):
        self.file = Path(dashboard_dir) / 'apps.json'
        self.icons = Path(dashboard_dir) / 'icons'
        self._lock = threading.Lock()
        self._tried = {}                 # 进程名 → 上次找 exe 的时间（找不到的不每次都扫一遍进程）
        try:
            self.known = json.loads(self.file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.known = {}

    def resolve(self, procs) -> dict:
        """进程名 → {进程名小写: {'name': 显示名, 'icon': 'icons/xx.png' 或 ''}}；没见过、又正开着的现在去读"""
        procs = {p.lower() for p in procs if p}
        if sys.platform not in ('win32', 'darwin'):
            return {}
        with self._lock:
            now = time.time()
            todo = [p for p in procs if p not in self.known and now - self._tried.get(p, 0) > RETRY_SECONDS]
            if todo:
                running = _mac().running_apps() if IS_MAC else _running_exes()
                for p in todo:
                    self._tried[p] = now
                    if p in running:
                        self.known[p] = self._describe(p, running[p])
                if any(p in self.known for p in todo):
                    self._save()
            return {p: {'name': self.known[p]['name'], 'icon': self.known[p]['icon']} for p in procs if p in self.known}

    def candidates(self, used: dict) -> list:
        """后台「整理风格」底下那堆图标。used = {进程名小写: 在里面说过几句}
        返回 [{exe, name, icon, where, n, alias}]，where：used 用过 / open 正开着窗口 / menu 装了没开（开始菜单、桌面、商店，只在搜的时候冒出来）
        第一次见到的 exe 现在读名字和图标（几十个，第一次要一两秒），之后都在 apps.json 里"""
        if sys.platform not in ('win32', 'darwin'):
            return []
        self.resolve(used)                               # 用过的、正开着的先按老办法认
        windows, menu = (_mac().running_apps(), _mac().installed_apps()) if IS_MAC else (_window_exes(), _installed())
        order = sorted(used, key=lambda p: -used[p]) + [p for p in windows if p not in used] + [p for p in menu if p not in used and p not in windows]
        out, seen, fresh = [], set(), 0
        with self._lock:
            for p in order:
                if p in seen or p in _SKIP:
                    continue
                seen.add(p)
                exe = windows.get(p) or (menu[p][0] if p in menu else '')
                if p not in self.known and exe:
                    self.known[p] = self._describe(p, exe)
                    fresh += 1
                k, where = self.known.get(p, {}), 'used' if p in used else 'open' if p in windows else 'menu'
                # 只在开始菜单里的，用开始菜单上的名字（Git Bash / Git GUI 的 exe 里都只写着 Git）；
                # 系统自带的那几个不用：好几个快捷方式都指向 cmd.exe、powershell.exe，名字对不上
                title = menu[p][1] if p in menu and p not in _SYS_OK else ''
                name = (title if where == 'menu' else '') or k.get('name') or title or Path(p).stem
                out.append({'exe': p, 'name': name, 'icon': k.get('icon', ''), 'n': used.get(p, 0), 'where': where,
                            'alias': _alias(name, title, k.get('name', ''), Path(p).stem)})
            if fresh:
                self._save()
        return out

    def initial_tray(self, cands: list, used: dict, skip=()) -> list:
        """第一次打开「整理风格」时，托盘里先放哪几个（exe 名，按放进去的顺序）。只挑这一次，之后托盘跟着用户拖进拖出变。
        先后：常拿来打字的里最近在用的 → 微信、QQ、Claude、ChatGPT、Antigravity（装了就放）→ 别的最近在用的 → 别的常拿来打字的。
        「最近在用」= 用 OpenType 在里面说过话、正开着窗口，或者 Windows 记着这 30 天里打开过它"""
        try:
            recent = {} if IS_MAC else _recent_exes(RECENT_DAYS)
        except Exception as e:
            logger.debug(f"读最近打开过的程序失败: {e}")
            recent = {}
        rows = []
        for c in cands:
            p = c['exe']
            if p in skip or p in _SKIP:
                continue
            active = p in used or c['where'] == 'open' or p in recent
            if p in _TYPING and active:
                key = (0, _TYPING.index(p))
            elif p in _FIRST:
                key = (1, _FIRST.index(p))
            elif active and '8wekyb3d8bbwe' not in self.known.get(p, {}).get('exe', '').lower():   # 系统自带的商店应用（照片、应用商店）不算
                key = (2, -used.get(p, 0), -recent.get(p, 0))
            elif p in _TYPING:
                key = (3, _TYPING.index(p))
            else:
                continue
            rows.append((key, p))
        return [p for _, p in sorted(rows)[:INITIAL_TRAY]]

    def _describe(self, proc: str, exe: str) -> dict:
        if IS_MAC:                                       # Mac：exe 是 .app 的路径；名字是访达里显示的（跟着系统语言）
            mac, icon = _mac(), ''
            name = mac.display_name(exe)
            img = mac.icon(exe, ICON_PX)
            if img is not None:
                try:
                    self.icons.mkdir(parents=True, exist_ok=True)
                    fn = re.sub(r'[^a-z0-9._-]', '_', proc) + '.png'
                    if '_' in fn:                                 # 中文名（企业微信.app）换成下划线会撞名：带上哈希
                        import hashlib
                        fn = fn[:-4] + '-' + hashlib.md5(proc.encode('utf-8')).hexdigest()[:8] + '.png'
                    img.save(self.icons / fn)
                    icon = 'icons/' + fn
                except OSError as e:
                    logger.debug(f"存图标失败 {proc}: {e}")
            return {'name': name or Path(exe).stem, 'icon': icon, 'exe': exe}
        # 商店装的先看它的清单：ChatGPT.exe 里写的名字是 Codex，不少商店应用的 exe 里也没有图标
        store = {}
        try:
            store = _store_info(exe)
        except Exception as e:
            logger.debug(f"读商店应用清单失败 {proc}: {e}")
        name = store.get('name', '')
        try:
            name = name or _version_name(exe)
        except Exception as e:
            logger.debug(f"读应用名失败 {proc}: {e}")
        icon = ''
        try:
            img = _icon(exe)
            if img is None and store.get('logo'):
                img = _logo(store['logo'])
            if img is not None:
                self.icons.mkdir(parents=True, exist_ok=True)
                fn = re.sub(r'[^a-z0-9._-]', '_', proc) + '.png'
                img.save(self.icons / fn)
                icon = 'icons/' + fn
        except Exception as e:
            logger.debug(f"读图标失败 {proc}: {e}")
        name = name or Path(exe).stem
        logger.debug(f"认出应用 {proc} → {name}{'（带图标）' if icon else ''}")
        return {'name': name, 'icon': icon, 'exe': exe}

    def _save(self) -> None:
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(self.known, ensure_ascii=False, indent=1), encoding='utf-8')
            os.replace(tmp, self.file)
        except OSError as e:
            logger.warning(f"保存应用名失败: {e}")


def _mac():
    from core.mac import apps
    return apps


# ---------- Windows 调用（只用 ctypes，不依赖 psutil / pywin32） ----------
class _ICONINFO(ctypes.Structure):
    _fields_ = [('fIcon', wt.BOOL), ('xHotspot', wt.DWORD), ('yHotspot', wt.DWORD), ('hbmMask', wt.HBITMAP), ('hbmColor', wt.HBITMAP)]


class _BITMAP(ctypes.Structure):
    _fields_ = [('bmType', wt.LONG), ('bmWidth', wt.LONG), ('bmHeight', wt.LONG), ('bmWidthBytes', wt.LONG),
                ('bmPlanes', wt.WORD), ('bmBitsPixel', wt.WORD), ('bmBits', ctypes.c_void_p)]


class _BMIH(ctypes.Structure):
    _fields_ = [('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG), ('biPlanes', wt.WORD), ('biBitCount', wt.WORD),
                ('biCompression', wt.DWORD), ('biSizeImage', wt.DWORD), ('biXPelsPerMeter', wt.LONG), ('biYPelsPerMeter', wt.LONG),
                ('biClrUsed', wt.DWORD), ('biClrImportant', wt.DWORD)]


_api = None
_WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM) if sys.platform == 'win32' else None


def _win():
    """把要用的 Windows 函数声明好参数类型（64 位下句柄不声明会被截断）"""
    global _api
    if _api:
        return _api
    k32, psapi, ver = ctypes.WinDLL('kernel32'), ctypes.WinDLL('psapi'), ctypes.WinDLL('version')
    u32, g32, sh = ctypes.WinDLL('user32'), ctypes.WinDLL('gdi32'), ctypes.WinDLL('shell32')
    for fn, res, args in (
        (psapi.EnumProcesses, wt.BOOL, [ctypes.POINTER(wt.DWORD), wt.DWORD, ctypes.POINTER(wt.DWORD)]),
        (k32.OpenProcess, wt.HANDLE, [wt.DWORD, wt.BOOL, wt.DWORD]),
        (k32.QueryFullProcessImageNameW, wt.BOOL, [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]),
        (k32.CloseHandle, wt.BOOL, [wt.HANDLE]),
        (ver.GetFileVersionInfoSizeW, wt.DWORD, [wt.LPCWSTR, ctypes.POINTER(wt.DWORD)]),
        (ver.GetFileVersionInfoW, wt.BOOL, [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p]),
        (ver.VerQueryValueW, wt.BOOL, [ctypes.c_void_p, wt.LPCWSTR, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wt.UINT)]),
        (sh.SHDefExtractIconW, ctypes.c_long, [wt.LPCWSTR, ctypes.c_int, wt.UINT, ctypes.POINTER(wt.HICON), ctypes.POINTER(wt.HICON), wt.UINT]),
        (u32.GetIconInfo, wt.BOOL, [wt.HICON, ctypes.POINTER(_ICONINFO)]),
        (u32.DestroyIcon, wt.BOOL, [wt.HICON]),
        (u32.GetDC, wt.HDC, [wt.HWND]),
        (u32.ReleaseDC, ctypes.c_int, [wt.HWND, wt.HDC]),
        (g32.GetObjectW, ctypes.c_int, [wt.HANDLE, ctypes.c_int, ctypes.c_void_p]),
        (g32.GetDIBits, ctypes.c_int, [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p, ctypes.POINTER(_BMIH), wt.UINT]),
        (g32.DeleteObject, wt.BOOL, [wt.HANDLE]),
        (u32.EnumWindows, wt.BOOL, [_WNDENUMPROC, wt.LPARAM]),
        (u32.IsWindowVisible, wt.BOOL, [wt.HWND]),
        (u32.GetWindowTextLengthW, ctypes.c_int, [wt.HWND]),
        (u32.GetWindowLongW, wt.LONG, [wt.HWND, ctypes.c_int]),
        (u32.GetWindow, wt.HWND, [wt.HWND, wt.UINT]),
        (u32.GetWindowThreadProcessId, wt.DWORD, [wt.HWND, ctypes.POINTER(wt.DWORD)]),
    ):
        fn.restype, fn.argtypes = res, args
    dwm = ctypes.WinDLL('dwmapi')
    dwm.DwmGetWindowAttribute.restype, dwm.DwmGetWindowAttribute.argtypes = ctypes.c_long, [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]
    _api = dict(k32=k32, psapi=psapi, ver=ver, u32=u32, g32=g32, sh=sh, dwm=dwm)
    return _api


def _exe_of(pid: int, buf) -> str:
    a = _win()
    h = a['k32'].OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION：管理员进程也读得到路径
    if not h:
        return ''
    try:
        n = wt.DWORD(len(buf))
        return buf.value if a['k32'].QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ''
    finally:
        a['k32'].CloseHandle(h)


def _running_exes() -> dict:
    """正在运行的进程：{exe 文件名小写: 完整路径}"""
    a = _win()
    pids, got = (wt.DWORD * 8192)(), wt.DWORD()
    if not a['psapi'].EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got)):
        return {}
    out, buf = {}, ctypes.create_unicode_buffer(1024)
    for pid in pids[:got.value // ctypes.sizeof(wt.DWORD)]:
        exe = _exe_of(pid, buf)
        if exe:
            out.setdefault(Path(exe).name.lower(), exe)
    return out


def _window_exes() -> dict:
    """开着窗口的软件：{exe 文件名小写: 完整路径}。只看任务栏上那种窗口（看得见、有标题、不是工具窗、没被藏起来），不读标题写的什么"""
    a = _win()
    u32, pids, cloak = a['u32'], set(), wt.DWORD()

    def each(h, _):
        if (u32.IsWindowVisible(h) and u32.GetWindowTextLengthW(h) > 0 and not u32.GetWindow(h, 4)        # GW_OWNER：不是别人的弹窗
                and not u32.GetWindowLongW(h, -20) & 0x80                                                  # WS_EX_TOOLWINDOW
                and not (a['dwm'].DwmGetWindowAttribute(h, 14, ctypes.byref(cloak), 4) == 0 and cloak.value)):    # DWMWA_CLOAKED：藏着的
            pid = wt.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            pids.add(pid.value)
        return True
    u32.EnumWindows(_WNDENUMPROC(each), 0)
    out, buf = {}, ctypes.create_unicode_buffer(1024)
    for pid in pids:
        exe = _exe_of(pid, buf)
        if exe:
            out.setdefault(Path(exe).name.lower(), exe)
    return out


def _installed() -> dict:
    """装了的软件：{exe 文件名小写: (完整路径, 名字)}。开始菜单的快捷方式 → 桌面上的快捷方式 → 商店装的（它们没有 .lnk）；同一个 exe 先找到的算"""
    out = _shortcuts([os.path.expandvars(r'%ProgramData%\Microsoft\Windows\Start Menu\Programs'),
                      os.path.expandvars(r'%APPDATA%\Microsoft\Windows\Start Menu\Programs')], deep=True)
    for p, v in _shortcuts([_shell_folder(0x10), _shell_folder(0x19)], deep=False).items():   # 桌面：自己的、所有用户的（被 OneDrive 挪走的也对）
        out.setdefault(p, v)
    try:
        for p, v in _store_apps().items():
            out.setdefault(p, v)
    except OSError as e:
        logger.debug(f"读商店应用失败: {e}")
    return out


def _shortcuts(roots, deep: bool) -> dict:
    """这些文件夹里的快捷方式指向的软件：{exe 文件名小写: (完整路径, 快捷方式的名字)}；deep = 子文件夹也找"""
    sysroot = os.environ.get('SystemRoot', r'C:\Windows').lower()
    out = {}
    for root in roots:
        if not root:
            continue
        try:
            links = sorted(Path(root).rglob('*.lnk') if deep else Path(root).glob('*.lnk'))
        except OSError:
            continue
        for lnk in links:
            if _JUNK.search(lnk.stem):
                continue
            exe = _lnk_target(lnk)
            p = Path(exe).name.lower()
            # C:\Windows 下面的只留能打字的那几个（指向 wscript.exe 这种脚本启动器的不算）
            if not p.endswith('.exe') or _JUNK.search(p) or (exe.lower().startswith(sysroot) and p not in _SYS_OK) or not os.path.isfile(exe):
                continue
            out.setdefault(p, (exe, lnk.stem))
    return out


def _shell_folder(csidl: int) -> str:
    buf = ctypes.create_unicode_buffer(260)
    return buf.value if ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buf) == 0 else ''


# ---------- 商店（MSIX）装的软件：开始菜单里没有 .lnk；注册表里登记着包，包里的 AppxManifest.xml 写着 exe、名字和图标 ----------
_PACKAGES = r'Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion\AppModel\Repository\Packages'


def _store_apps() -> dict:
    """{exe 文件名小写: (完整路径, 开始菜单上的名字)}；系统界面（Windows 文件夹里的包）、运行库、不进开始菜单的不要"""
    import winreg
    sysroot = os.environ.get('SystemRoot', r'C:\Windows').lower()
    out = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PACKAGES) as k:
        for i in range(winreg.QueryInfoKey(k)[0]):
            full = winreg.EnumKey(k, i)
            try:
                with winreg.OpenKey(k, full) as pk:
                    root = winreg.QueryValueEx(pk, 'PackageRootFolder')[0]
            except OSError:
                continue
            if root.lower().startswith(sysroot):
                continue
            for exe, name, _, _ in _manifest_apps(Path(root), full):
                out.setdefault(Path(exe).name.lower(), (exe, name))
    return out


def _manifest_apps(root: Path, full: str) -> list:
    """包里开始菜单上看得到的程序：[(exe 完整路径, 名字, 图标 png 路径, 程序 Id)]；运行库、读不了的包返回空"""
    try:
        tree = ET.parse(root / 'AppxManifest.xml')
    except (OSError, ET.ParseError):
        return []
    tag = lambda e, t: e.tag.rsplit('}', 1)[-1] == t
    if any(tag(e, 'Framework') and (e.text or '').strip().lower() == 'true' for e in tree.iter()):
        return []
    pkg_name = next((e.text or '' for e in tree.iter() if tag(e, 'DisplayName')), '')
    out = []
    for app in (e for e in tree.iter() if tag(e, 'Application')):
        rel = app.get('Executable') or ''
        ve = next((c for c in app if tag(c, 'VisualElements')), None)
        if not rel.lower().endswith('.exe') or ve is None or (ve.get('AppListEntry') or '').lower() == 'none':
            continue
        exe = str(root / rel)
        if not os.path.isfile(exe):
            continue
        name = _resource(ve.get('DisplayName') or '', full) or _resource(pkg_name, full)
        logo = ve.get('Square44x44Logo') or ve.get('Square150x150Logo') or ''
        out.append((exe, name, root / logo if logo else None, app.get('Id') or ''))
    return out


def _store_info(exe: str) -> dict:
    """exe 是商店装的（在 WindowsApps 里）：{'name': 开始菜单上的名字, 'logo': 图标 png 路径}；不是就空"""
    parts = Path(exe).parts
    low = [x.lower() for x in parts]
    if 'windowsapps' not in low or low.index('windowsapps') + 1 >= len(parts):
        return {}
    i = low.index('windowsapps')
    for e, name, logo, _ in _manifest_apps(Path(*parts[:i + 2]), parts[i + 1]):     # 包的文件夹名就是包全名
        if os.path.normcase(e) == os.path.normcase(exe):
            return {'name': name, 'logo': logo}
    return {}


# ---------- 最近打开过哪些程序：Windows 自己记在 UserAssist 里（资源管理器、开始菜单、任务栏点开的都记） ----------
_USERASSIST = r'Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist'


def _recent_exes(days: int) -> dict:
    """{exe 文件名小写: 上次打开的时间}，只要这些天里打开过的。值的名字是 ROT13 过的路径（快捷方式、exe，或商店应用的「包名!程序 Id」），
    数据的第 60 字节起是上次打开的时间（FILETIME）。只在这台电脑上读，用来挑第一次托盘里放哪几个，不存、不发出去"""
    import codecs
    import struct
    import winreg
    cutoff, out, store = time.time() - days * 86400, {}, None
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _USERASSIST) as k:
        for i in range(winreg.QueryInfoKey(k)[0]):
            try:
                ck = winreg.OpenKey(k, winreg.EnumKey(k, i) + r'\Count')
            except OSError:
                continue
            with ck:
                for j in range(winreg.QueryInfoKey(ck)[1]):
                    name, data, _ = winreg.EnumValue(ck, j)
                    if not isinstance(data, bytes) or len(data) < 68:
                        continue
                    ft = struct.unpack_from('<Q', data, 60)[0]
                    last = ft / 1e7 - 11644473600 if ft else 0
                    if last < cutoff:
                        continue
                    path = _known_path(codecs.decode(name, 'rot13'))
                    if '!' in path and '\\' not in path:            # 商店应用
                        store = _store_families() if store is None else store
                        exe = store.get(path.lower(), '')
                    elif path.lower().endswith('.lnk'):
                        exe = _lnk_target(Path(path))
                    else:
                        exe = path
                    p = Path(exe).name.lower() if exe else ''
                    if p.endswith('.exe') and last > out.get(p, 0):
                        out[p] = last
    return out


def _known_path(s: str) -> str:
    """{已知文件夹的 GUID}\\后面的路径 → 真的路径（开始菜单、任务栏固定的、Program Files…）；不是这种开头的原样返回"""
    m = re.match(r'\{([0-9A-Fa-f-]{36})\}', s)
    if not m:
        return s

    class GUID(ctypes.Structure):
        _fields_ = [('a', wt.DWORD), ('b', wt.WORD), ('c', wt.WORD), ('d', ctypes.c_ubyte * 8)]
    h = m.group(1).replace('-', '')
    g = GUID(int(h[:8], 16), int(h[8:12], 16), int(h[12:16], 16), (ctypes.c_ubyte * 8)(*bytes.fromhex(h[16:])))
    out = ctypes.c_wchar_p()
    sh, ole = ctypes.WinDLL('shell32'), ctypes.WinDLL('ole32')
    sh.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wt.DWORD, wt.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
    if sh.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(out)) != 0:
        return s
    try:
        return out.value + s[m.end():]
    finally:
        ole.CoTaskMemFree(out)


def _store_families() -> dict:
    """商店应用：{「包名_发布者!程序 Id」小写: exe 完整路径}"""
    import winreg
    out = {}
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PACKAGES) as k:
        for i in range(winreg.QueryInfoKey(k)[0]):
            full = winreg.EnumKey(k, i)
            try:
                with winreg.OpenKey(k, full) as pk:
                    root = winreg.QueryValueEx(pk, 'PackageRootFolder')[0]
            except OSError:
                continue
            family = f"{full.split('_')[0]}_{full.rsplit('__', 1)[-1]}".lower()
            for exe, _, _, app_id in _manifest_apps(Path(root), full):
                out.setdefault(f'{family}!{app_id.lower()}', exe)
    return out


def _resource(s: str, full: str) -> str:
    """清单里的名字：直接写着的就用；ms-resource:xx 要到包里查（@{包全名?ms-resource://包名/Resources/xx}），查到的是系统语言的名字"""
    if not s or not s.startswith(('ms-resource:', '@')):
        return s or ''
    if s.startswith('ms-resource:'):
        r = s[len('ms-resource:'):]
        uri = s if r.startswith('//') else f"ms-resource://{full.split('_')[0]}/" + (r.lstrip('/') if '/' in r else 'Resources/' + r)
        s = f'@{{{full}?{uri}}}'
    shlwapi = ctypes.WinDLL('shlwapi')
    shlwapi.SHLoadIndirectString.restype, shlwapi.SHLoadIndirectString.argtypes = ctypes.c_long, [wt.LPCWSTR, wt.LPWSTR, wt.UINT, ctypes.c_void_p]
    buf = ctypes.create_unicode_buffer(512)
    return buf.value if shlwapi.SHLoadIndirectString(s, buf, len(buf), None) == 0 else ''


def _logo(png: Path):
    """商店应用的图标：清单里写的是 Logo.png，实际放的是 Logo.targetsize-48.png、Logo.scale-200.png 这些。挑最接近 64 像素、不带底板的那张"""
    from PIL import Image
    try:
        files = [f for f in png.parent.glob(png.stem + '.*' + png.suffix) if 'contrast' not in f.name.lower()]
    except OSError:
        return None
    if png.is_file():
        files.append(png)

    def score(f):
        n = f.name.lower()
        t, sc = re.search(r'targetsize-(\d+)', n), re.search(r'scale-(\d+)', n)
        size = int(t.group(1)) if t else 44 * int(sc.group(1)) // 100 if sc else 44
        return ('unplated' in n, size >= ICON_PX // 2, -abs(size - ICON_PX))
    for f in sorted(files, key=score, reverse=True):
        try:
            return Image.open(f).convert('RGBA').resize((ICON_PX, ICON_PX), Image.LANCZOS)
        except OSError:
            continue
    return None


def _lnk_target(path: Path) -> str:
    """快捷方式指向的本地文件：读 .lnk 里 LinkInfo 写的路径（格式见 MS-SHLLINK）；读不到返回空"""
    try:
        d = path.read_bytes()
        if len(d) < 0x4C or int.from_bytes(d[:4], 'little') != 0x4C:
            return ''
        flags, i = int.from_bytes(d[0x14:0x18], 'little'), 0x4C
        if flags & 1:                                          # HasLinkTargetIDList：跳过这段
            i += 2 + int.from_bytes(d[i:i + 2], 'little')
        if not flags & 2:                                      # 没有 LinkInfo（商店应用的快捷方式）
            return ''
        li = d[i:]
        num = lambda o: int.from_bytes(li[o:o + 4], 'little')
        if not num(8) & 1:                                     # 不是本机路径（网络共享）
            return ''
        nul = b'\x00'
        if num(4) >= 0x24 and num(0x1C):                       # 有 Unicode 版的路径就用它（中文路径不会乱码）
            off = num(0x1C)
            end = next(j for j in range(off, len(li) - 1, 2) if li[j:j + 2] == nul * 2)
            base = li[off:end].decode('utf-16-le')
        else:
            off = num(0x10)
            base = li[off:li.index(nul, off)].decode('mbcs', errors='replace')
        soff = num(0x18)
        return base + li[soff:li.index(nul, soff)].decode('mbcs', errors='replace') if soff else base
    except (OSError, ValueError, IndexError, StopIteration, LookupError):
        return ''


def _alias(*names) -> str:
    """搜软件用的：名字本身，中文名再加全拼和首字母（企业微信 → qiyeweixin、qywx）"""
    out = set()
    for n in names:
        if not n:
            continue
        out.add(n.lower())
        if re.search('[\u4e00-\u9fff]', n):
            try:
                from pypinyin import lazy_pinyin
                py = [w for w in lazy_pinyin(n) if w.isalnum()]
                out.update({''.join(py).lower(), ''.join(w[0] for w in py).lower()})
            except Exception:
                pass
    return ' '.join(sorted(out - {''}))


def _version_name(exe: str) -> str:
    """exe 里写的名字：先 ProductName（企业微信、Windows Terminal），是套装 / 系统名时换 FileDescription（Windows 资源管理器）"""
    ver = _win()['ver']
    size = ver.GetFileVersionInfoSizeW(exe, None)
    if not size:
        return ''
    data = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(exe, 0, size, data):
        return ''
    ptr, n = ctypes.c_void_p(), wt.UINT()
    langs = []
    if ver.VerQueryValueW(data, '\\VarFileInfo\\Translation', ctypes.byref(ptr), ctypes.byref(n)) and n.value:
        raw = ctypes.string_at(ptr, n.value)
        langs = ['%04x%04x' % (int.from_bytes(raw[i:i + 2], 'little'), int.from_bytes(raw[i + 2:i + 4], 'little')) for i in range(0, len(raw) - 3, 4)]

    def field(key):
        for lang in langs + ['080404b0', '040904b0', '040904e4']:
            if ver.VerQueryValueW(data, f'\\StringFileInfo\\{lang}\\{key}', ctypes.byref(ptr), ctypes.byref(n)) and n.value > 1:
                s = re.sub(r'[®™©]', '', ctypes.wstring_at(ptr)).strip()
                if s:
                    return s
        return ''
    for s in (field('ProductName'), field('FileDescription')):
        if s and not _GENERIC.search(s) and len(s) <= 40:
            return s
    return ''


def _icon(exe: str):
    """exe 里的图标 → 64×64 的 PIL 图（带透明）；拿不到就 None"""
    from PIL import Image, ImageOps
    a = _win()
    big, small = wt.HICON(), wt.HICON()
    if a['sh'].SHDefExtractIconW(exe, 0, 0, ctypes.byref(big), ctypes.byref(small), (16 << 16) | ICON_PX) != 0 or not big:
        return None
    if small:
        a['u32'].DestroyIcon(small)
    info = _ICONINFO()
    try:
        if not a['u32'].GetIconInfo(big, ctypes.byref(info)):
            return None
        bm = _BITMAP()
        a['g32'].GetObjectW(info.hbmColor or info.hbmMask, ctypes.sizeof(bm), ctypes.byref(bm))
        w, h = bm.bmWidth, bm.bmHeight if info.hbmColor else bm.bmHeight // 2
        if w <= 0 or h <= 0 or not info.hbmColor:
            return None
        dc = a['u32'].GetDC(None)
        try:
            def bits(hbm):
                hdr = _BMIH(ctypes.sizeof(_BMIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)    # 负高度 = 从上往下一行行
                buf = ctypes.create_string_buffer(w * h * 4)
                return buf.raw if a['g32'].GetDIBits(dc, hbm, 0, h, buf, ctypes.byref(hdr), 0) == h else None
            color = bits(info.hbmColor)
            if not color:
                return None
            img = Image.frombuffer('RGBA', (w, h), color, 'raw', 'BGRA', 0, 1).copy()
            if not any(color[3::4]):                          # 老式图标没有透明通道，透明的部分在遮罩里（白 = 透明）
                mask = bits(info.hbmMask) if info.hbmMask else None
                if mask:
                    img.putalpha(ImageOps.invert(Image.frombuffer('RGBA', (w, h), mask, 'raw', 'BGRA', 0, 1).getchannel('R')))
                else:
                    img.putalpha(255)
        finally:
            a['u32'].ReleaseDC(None, dc)
        return img if (w, h) == (ICON_PX, ICON_PX) else img.resize((ICON_PX, ICON_PX), Image.LANCZOS)
    finally:
        for hbm in (info.hbmColor, info.hbmMask):
            if hbm:
                a['g32'].DeleteObject(hbm)
        a['u32'].DestroyIcon(big)

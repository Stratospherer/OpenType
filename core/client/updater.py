# coding: utf-8
"""
检查更新、下载更新包。装更新在 core/update_boot.py（下次启动最先跑）；Mac 只查版本，「更新」打开 Release 页面自己下

国内不开代理时（2026-12 在公司网络实测，_scratch/update/probe_github.sh）：
- github.com/<repo>/releases/latest 会 302 跳到 /releases/tag/vX.Y.Z：15/15 通、多数 1 秒左右 → 查版本靠它，不用下载网页
- api.github.com：5 次里 4 次连不上，别用；Release 附件：连得上但每秒只有几 KB → 下载要开代理
urllib 默认走系统代理（Windows 读注册表），用户开了 Clash 这类软件的「系统代理」或 TUN 模式就会快

每个 Release 附一个 OpenType-update.zip（_scratch/pack/build_update.py 打的：只有源码，几 MB），
里面 manifest.json 写着版本、最低能从哪个版本升上来、每个文件的 sha256、要删的文件
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from core.update_boot import verify
from core.version import REPO, VERSION
from . import logger

ASSET = 'OpenType-update.zip'
BASE = os.environ.get('OPENTYPE_UPDATE_BASE', 'https://github.com').rstrip('/')    # 测试时换成本机的假 GitHub
FIRST, EVERY = 40, 6 * 3600           # 启动后多久查第一次、之后隔多久查一次
PROBE = 10                            # 查版本、找下载地址最多等几秒
READ = 30                             # 下载时这么久一个字节都没收到，算断了
SLOW = 60 * 1024                      # 低于这个速度（字节/秒）提示开代理
UA = f'OpenType/{VERSION}'


def parse_ver(s):
    m = re.search(r'(\d+)\.(\d+)(?:\.(\d+))?', str(s or ''))
    return tuple(int(x or 0) for x in m.groups()) if m else None


def newer(latest, current=VERSION) -> bool:
    a, b = parse_ver(latest), parse_ver(current)
    return bool(a and b and a > b)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):        # 不跟着跳：跳到哪就是我们要的答案
        return None


def _opener(follow: bool = True):
    """每次现建：build_opener 自带的 ProxyHandler 建的时候才读系统代理，用户中途开了代理也要用上"""
    return urllib.request.build_opener() if follow else urllib.request.build_opener(_NoRedirect)


def _location(url: str, timeout: float = 0) -> str:
    """请求 url 但不跟着跳，返回它要跳去的地址；404 抛 FileNotFoundError；连不上抛 OSError"""
    req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': UA})
    try:
        with _opener(False).open(req, timeout=timeout or PROBE) as r:
            return r.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (301, 302, 303, 307, 308) and e.headers.get('Location'):
            return urllib.request.urljoin(url, e.headers['Location'])
        if e.code == 404:
            raise FileNotFoundError(url) from None
        raise OSError(f'HTTP {e.code}') from None


def via_proxy() -> bool:
    try:
        return bool(urllib.request.getproxies().get('https'))
    except Exception:
        return False


class Updater:
    def __init__(self, app):
        self.app = app
        self.dir = Path(app.base_dir) / 'update'
        self.lock = threading.Lock()
        self.stop_dl = threading.Event()
        self.latest = ''
        self.checked, self.checking, self.check_error = 0.0, False, ''
        self.state, self.error, self.msg = 'idle', '', ''     # idle / connecting / downloading / paused / ready / error / restarting
        self.got = self.total = 0
        self.speed, self.slow = 0.0, False
        self._last_export = 0.0

    # ---------- 查版本 ----------
    def start(self) -> None:
        threading.Thread(target=self._loop, name='UpdateCheck', daemon=True).start()

    def _loop(self) -> None:
        time.sleep(FIRST)
        while True:
            self.check()
            time.sleep(EVERY)

    def check_async(self) -> None:
        if not self.checking:
            self.checking = True
            threading.Thread(target=self.check, name='UpdateCheckNow', daemon=True).start()

    def check(self) -> None:
        self.checking = True
        try:
            loc = _location(f'{BASE}/{REPO}/releases/latest')
            tag = loc.rstrip('/').rsplit('/', 1)[-1]
            if '/releases/tag/' not in loc or not parse_ver(tag):
                raise OSError(f'看不懂跳转地址 {loc}')
            ver = '.'.join(map(str, parse_ver(tag)))
            self.latest, self.check_error = ver, ''
            self._restore()
            logger.info(f'检查更新：最新 {ver}，现在 {VERSION}{"，有新版本" if newer(ver) else ""}')
        except Exception as e:
            self.check_error = 'net'
            logger.info(f'检查更新：连不上 GitHub（{e}）')
        finally:
            self.checking, self.checked = False, time.time()
            self._changed(force=True)

    def _restore(self) -> None:
        """上次已经下好（没点重启）或者下了一半：接着这个状态，不用从头来"""
        if self.state not in ('idle', 'error', 'paused') or not newer(self.latest):
            return
        ready = _read(self.dir / 'ready.json') or {}
        done, part = self.dir / f'OpenType-update-{self.latest}.zip', self.dir / f'OpenType-update-{self.latest}.zip.part'
        if ready.get('version') == self.latest and done.exists():
            self.state, self.got = 'ready', done.stat().st_size
            self.total = self.got
        elif part.exists() and self.state == 'idle':
            self.state, self.got = 'paused', part.stat().st_size

    # ---------- 下载 ----------
    def start_download(self) -> None:
        if sys.platform != 'win32':
            raise RuntimeError('Mac 版请前往发布页面下载安装包')
        with self.lock:
            if self.state in ('connecting', 'downloading', 'restarting'):
                return
            if not newer(self.latest):
                raise RuntimeError('当前已是最新版本')
            self.stop_dl.clear()
            self.state, self.error, self.msg, self.slow = 'connecting', '', '', False
        self._changed(force=True)
        threading.Thread(target=self._download, name='UpdateDownload', daemon=True).start()

    def cancel(self) -> None:
        self.stop_dl.set()

    def _download(self) -> None:
        ver = self.latest
        self.dir.mkdir(exist_ok=True)
        part, done = self.dir / f'OpenType-update-{ver}.zip.part', self.dir / f'OpenType-update-{ver}.zip'
        try:
            if not done.exists():
                # 先找真正的下载地址：GitHub 会跳到它的下载服务器（国内这一步就可能连不上）
                try:
                    url = _location(f'{BASE}/{REPO}/releases/download/v{ver}/{ASSET}')
                except FileNotFoundError:
                    return self._fail('nopatch', '此版本未提供增量更新包，请下载完整安装包')
                except OSError as e:
                    return self._fail('net', f'找不到下载地址（{e}）')
                self._fetch(url, part)
                if self.stop_dl.is_set():
                    self.state = 'paused'
                    return
                os.replace(part, done)
            man = verify(done, ver)
            if newer(man.get('min_from'), VERSION):     # 这次换了 exe / dll / 自带的 Python：老版本只能装完整包
                done.unlink(missing_ok=True)
                return self._fail('nopatch', f'从 {VERSION} 升级到 {ver} 需要下载完整安装包')
            _write(self.dir / 'ready.json', {'version': ver, 'zip': str(done), 'ts': time.time()})
            self.state, self.got = 'ready', self.total or done.stat().st_size
            logger.info(f'更新包 {ver} 下好了，验过了')
        except _Fail as e:
            self._fail(e.kind, str(e))
        except ValueError as e:                   # 包坏了 / 对不上：删掉，下次重新下
            for p in (done, part):
                p.unlink(missing_ok=True)
            self._fail('bad', str(e))
        except Exception as e:
            self._fail('net', str(e))
        finally:
            self._changed(force=True)

    def _fetch(self, url: str, part: Path) -> None:
        have = part.stat().st_size if part.exists() else 0
        headers = {'User-Agent': UA}
        if have:
            headers['Range'] = f'bytes={have}-'              # 上次下了一半：接着下
        try:
            r = _opener().open(urllib.request.Request(url, headers=headers), timeout=READ)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:                      # 上次其实已经下完了
                self.got = self.total = have
                return
            raise _Fail('net', f'下载地址打不开（HTTP {e.code}）') from None
        except OSError as e:
            raise _Fail('net', f'连不上下载地址（{e}）') from None
        with r:
            if r.status != 206:
                have = 0                                    # 服务器不支持接着下：从头来
            size = int(r.headers.get('Content-Length') or 0)
            self.total, self.got = (have + size if size else 0), have
            self.state = 'downloading'
            self._changed(force=True)
            t0 = mark = time.time()
            got0 = have
            with open(part, 'ab' if have else 'wb') as f:
                while not self.stop_dl.is_set():
                    try:
                        chunk = r.read(64 * 1024)
                    except OSError as e:
                        raise _Fail('net', f'下载断了（{e}）') from None
                    if not chunk:
                        break
                    f.write(chunk)
                    self.got += len(chunk)
                    now = time.time()
                    if now - mark >= 0.5:                   # 速度：最近一段的平均，平滑一下
                        inst = (self.got - got0) / (now - mark)
                        self.speed = inst if not self.speed else self.speed * 0.6 + inst * 0.4
                        self.slow = now - t0 > 4 and self.speed < SLOW
                        mark, got0 = now, self.got
                        self._changed()
            if not self.stop_dl.is_set() and self.total and self.got < self.total:
                raise _Fail('net', '下载断了，没下完')

    def _fail(self, kind: str, msg: str) -> None:
        self.state, self.error, self.msg = 'error', kind, msg
        logger.info(f'更新：{msg}')

    # ---------- 装：记下要装的，重启（新进程最先跑 core/update_boot.py） ----------
    def apply(self) -> None:
        ready = _read(self.dir / 'ready.json')
        if self.state != 'ready' or not ready or ready.get('version') != self.latest:
            raise RuntimeError('更新包尚未下载完成')
        _write(self.dir / 'pending.json', {'version': ready['version'], 'zip': ready['zip'], 'from': VERSION, 'pid': os.getpid(), 'ts': time.time()})
        (self.dir / 'ready.json').unlink(missing_ok=True)
        self.state = 'restarting'
        self._changed(force=True)
        cmd = sys.argv if getattr(sys, 'frozen', False) else [sys.executable] + sys.argv
        logger.info(f'更新：重启换成 {ready["version"]}')
        subprocess.Popen(cmd, env=dict(os.environ, CAPSWRITER_RESTART='1', OPENTYPE_UPDATE_PID=str(os.getpid())))
        threading.Timer(0.4, self.app.stop).start()        # 先让后台收到「正在重启」再退

    def open_page(self) -> None:
        import webbrowser
        webbrowser.open(f'{BASE}/{REPO}/releases/tag/v{self.latest}' if self.latest else f'{BASE}/{REPO}/releases/latest')

    # ---------- 给后台看 ----------
    def status(self) -> dict:
        ap = _read(self.dir / 'applied.json') or {}
        just = {}
        if ap.get('state') in ('ok', 'rolled_back', 'failed') and time.time() - ap.get('ok_ts', ap.get('back_ts', ap.get('ts', 0))) < 3 * 86400:
            just = {'state': ap['state'], 'version': ap.get('version', ''), 'from': ap.get('from', ''), 'error': ap.get('error', '')}
        return {
            'current': VERSION, 'latest': self.latest, 'newer': newer(self.latest),
            'checked': int(self.checked), 'checking': self.checking, 'check_error': self.check_error,
            'state': self.state, 'error': self.error, 'msg': self.msg, 'got': self.got, 'total': self.total,
            'speed': int(self.speed), 'slow': self.slow, 'proxy': via_proxy(), 'can_install': sys.platform == 'win32', 'just': just,
        }

    def _changed(self, force: bool = False) -> None:
        """版本、状态变了：重导 data.js（侧栏的小点靠它）。下载中不用每次都导，后台那时直接问 /api/update"""
        now = time.time()
        if not force and now - self._last_export < 3:
            return
        self._last_export = now
        hist = getattr(self.app, 'history', None)
        if hist:
            threading.Thread(target=hist.export, name='HistoryExport', daemon=True).start()


class _Fail(Exception):
    def __init__(self, kind, msg):
        super().__init__(msg)
        self.kind = kind


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding='utf-8')
    os.replace(tmp, p)

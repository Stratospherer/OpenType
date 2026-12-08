# coding: utf-8
"""
后台的本机服务：托盘打开的后台从这里加载，页面里改热词 / 预设 / 快捷键也走这里（见 settings.py）

只有这台电脑自己连得上：
- 只监听 127.0.0.1；Host 头必须是 127.0.0.1 / localhost 加这个端口（挡掉 DNS 重绑定：别的网站把自己的域名解析到 127.0.0.1）
- 浏览器标了「跨站」的请求不给（Sec-Fetch-Site；只有整页打开首页例外），POST 的 Origin 必须是这里自己；不能嵌进别的网页的框里
- 改东西要带令牌（每次启动随机生成，只写进这里发出的后台页面里，别的网页读不到）
- 只给 dashboard/ 里的页面文件和录音文件夹里的录音；不给 history.jsonl、.env、配置文件
"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import logger

PORTS = range(6017, 6027)            # 6016 是识别引擎；先试 6017，被占了往后找
STATIC = re.compile(r'^/(index\.html|welcome\.html|data\.js|assets/[\w.-]+|icons/[^/\\:]+\.png)$')
AUDIO = re.compile(r'^/rec/(\d{4}/\d{2}/assets/[^/\\:]+\.(mp3|wav|ogg|m4a|opus|flac))$', re.I)   # 录音：年/月/assets/xx.wav
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
         '.png': 'image/png', '.ico': 'image/x-icon', '.svg': 'image/svg+xml', '.wav': 'audio/wav', '.mp3': 'audio/mpeg',
         '.ogg': 'audio/ogg', '.m4a': 'audio/mp4', '.opus': 'audio/ogg', '.flac': 'audio/flac'}   # 不用注册表猜：有的电脑把 .js 记成 text/plain
MAX_BODY = 64 * 1024
PING = 'window.CW_PING = true;\n'


class _Handler(BaseHTTPRequestHandler):
    server_version = 'CapsWriter'
    sys_version = ''

    @property
    def dash(self) -> 'DashboardServer':
        return self.server.dash

    def log_message(self, fmt, *args):
        if '/api/live' in self.requestline:      # 新手引导一秒问好几次，不记
            return
        logger.debug('后台服务: ' + fmt % args)

    # ---------- 安全检查 ----------
    def _host_ok(self) -> bool:
        return (self.headers.get('Host') or '').lower() in self.dash.hosts

    def _same_site(self) -> bool:
        return self.headers.get('Sec-Fetch-Site', 'same-origin') in ('same-origin', 'none')

    def _send(self, code: int, body: bytes, ctype: str = 'text/plain; charset=utf-8'):
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')      # 本机，不缓存：改了页面重开就是新的
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _json(self, code: int, obj):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    # ---------- GET：页面和录音 ----------
    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b'forbidden')
        path = unquote(urlsplit(self.path).path)
        if path == '/ping.js':                 # 直接双击打开的旧页面（file://）靠它发现这里开着，跳过来
            return self._send(200, PING.encode(), 'text/javascript; charset=utf-8')
        # 整页打开首页（从 file:// 跳过来算「跨站」）可以：别的网页读不到它的内容，也嵌不进框里；页面里的其它东西只给同源
        top = self.headers.get('Sec-Fetch-Mode') == 'navigate' and self.headers.get('Sec-Fetch-Dest') == 'document'
        if not self._same_site() and not (top and path in ('/', '/index.html', '/welcome.html')):
            return self._send(403, b'forbidden')
        if path == '/':
            self.send_response(302)
            self.send_header('Location', '/index.html')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        if STATIC.match(path):
            return self._file(self.dash.dir, path[1:], index=path in ('/index.html', '/welcome.html'))
        m = AUDIO.match(path)
        if m:
            return self._file(self.dash.base, m.group(1))
        self._send(404, b'not found')

    do_HEAD = do_GET

    def _file(self, root: Path, rel: str, index: bool = False):
        try:
            f = (root / rel).resolve()
            f.relative_to(root.resolve())
            data = f.read_bytes()
        except (OSError, ValueError):
            return self._send(404, b'not found')
        if index:   # 令牌只写进这里发出的页面
            tag = f'<script>window.CW_TOKEN = {json.dumps(self.dash.token)};</script>\n</head>'
            data = data.decode('utf-8').replace('</head>', tag, 1).encode('utf-8')
        ctype = TYPES.get(f.suffix.lower(), 'application/octet-stream')
        self._send(200, data, ctype)

    # ---------- POST：改设置 ----------
    def do_POST(self):
        if not self._host_ok() or not self._same_site():
            return self._send(403, b'forbidden')
        origin = self.headers.get('Origin')
        if origin and origin.lower() not in self.dash.origins:
            return self._send(403, b'forbidden')
        if not secrets.compare_digest(self.headers.get('X-CW-Token', ''), self.dash.token):
            return self._json(403, {'error': '令牌不对：请从托盘重新打开后台'})
        if not (self.headers.get('Content-Type') or '').startswith('application/json'):
            return self._json(415, {'error': 'bad content type'})
        m = re.match(r'^/api/([a-z-]{1,20})$', urlsplit(self.path).path)
        if not m:
            return self._json(404, {'error': 'not found'})
        try:
            n = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BODY:
            return self._json(413, {'error': 'too large'})
        try:
            body = json.loads(self.rfile.read(n) or b'{}')
        except ValueError:
            return self._json(400, {'error': '格式不对'})
        from .settings import Invalid
        try:
            out = self.dash.editor.handle(m.group(1), body)
        except Invalid as e:
            return self._json(400, {'error': str(e)})
        except Exception as e:
            logger.exception(f'后台改设置出错: {e}')
            return self._json(500, {'error': '出错了，详情在 logs/client_latest.log'})
        self._json(200, {'ok': True, **out})


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False       # Windows 上 True 会让两个进程绑到同一个端口

    def server_bind(self):
        import socket
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):     # 别的程序不能再绑到这个端口上冒充后台
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        self.socket.bind(self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = '127.0.0.1', self.server_address[1]


class DashboardServer:
    def __init__(self, app):
        from .settings import SettingsEditor
        self.app = app
        self.base = Path(app.base_dir)
        self.dir = self.base / 'dashboard'
        self.info = self.dir / 'server.json'
        self.token = secrets.token_urlsafe(24)
        self.editor = SettingsEditor(app)
        self.httpd = None
        self.port = None
        self.hosts = set()
        self.origins = set()

    @property
    def url(self) -> str | None:
        return f'http://127.0.0.1:{self.port}/index.html' if self.port else None

    def start(self) -> None:
        for port in PORTS:
            try:
                self.httpd = _Server(('127.0.0.1', port), _Handler)
                break
            except OSError:
                continue
        else:
            logger.warning('后台服务没起来（6017～6026 端口都被占了），后台只能看不能改')
            return
        self.httpd.dash = self
        self.port = port
        self.hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        self.origins = {f'http://{h}' for h in self.hosts}
        threading.Thread(target=self.httpd.serve_forever, name='DashboardServer', daemon=True).start()
        try:
            self.info.write_text(json.dumps({'port': port, 'pid': os.getpid()}), encoding='utf-8')
        except OSError:
            pass
        logger.info(f'后台服务: http://127.0.0.1:{port}/（只有这台电脑能连）')
        self._first_run()

    def _first_run(self) -> None:
        """第一次用：打开新手引导（只自动开这一次；托盘菜单「新手引导」随时能再打开）"""
        mark = self.dir / 'welcomed'
        if mark.exists():
            return
        try:
            mark.write_text(time.strftime('%Y-%m-%d %H:%M:%S'), encoding='utf-8')
        except OSError:
            return
        t = threading.Timer(1.2, self.app.history.open_welcome)
        t.daemon = True
        t.start()

    def stop(self) -> None:
        if self.httpd:
            self.httpd.shutdown()
            self.httpd.server_close()
            self.httpd = None
            try:
                if json.loads(self.info.read_text(encoding='utf-8')).get('pid') == os.getpid():
                    self.info.unlink()
            except (OSError, ValueError):
                pass


def running_url(dashboard_dir: Path) -> str | None:
    """另一个进程（正在运行的语音输入）开着的后台服务；没有返回 None"""
    import socket
    try:
        port = int(json.loads((dashboard_dir / 'server.json').read_text(encoding='utf-8'))['port'])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=0.5):
            return f'http://127.0.0.1:{port}/index.html'
    except OSError:
        return None

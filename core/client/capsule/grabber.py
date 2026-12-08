# coding: utf-8
"""
后台截屏：给玻璃取背后的画面

从屏幕 DC 截图（BitBlt）要等 DWM 合成完一帧，一次约 16 毫秒——正好是一帧动画的时间。
放在渲染线程里截，胶囊和圆圈每 50 毫秒各截一次，三帧里有两帧被拖慢，动画一卡一卡的。
所以挪到这个线程：胶囊和圆圈一起截一张（取两块的并集），截完、磨砂好，渲染线程下一帧直接拿来用。
（截图时 ctypes 会放开 GIL，渲染线程照常画）
"""
import logging
import threading

from PIL import Image

import sys
if sys.platform == 'darwin':
    from . import window_mac as win
else:
    from . import window as win

logger = logging.getLogger('client.capsule')


class BgGrabber:
    def __init__(self):
        self._lock = threading.Lock()
        self._job = None             # 最新的请求 [(名字, (x, y, w, h), 磨砂函数)]：来不及截的旧请求直接被覆盖
        self._done = {}              # 名字 -> (区域, 磨砂好的底图)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name='CapsuleGrab', daemon=True)
        self._thread.start()

    def request(self, targets):
        """要截哪几块：[(名字, (x, y, w, h), 磨砂函数)]，磨砂函数把截到的 RGB 图变成玻璃用的底图"""
        with self._lock:
            self._job = list(targets)
        self._wake.set()

    def take(self, name, rect):
        """拿走截好的底图；区域已经变了（窗口挪了、缩放变了）的旧图不要。没有返回 None"""
        with self._lock:
            got = self._done.get(name)
            if got is None or got[0] != rect:
                return None
            del self._done[name]
            return got[1]

    def stop(self):
        self._stop.set()
        self._wake.set()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait()
            self._wake.clear()
            with self._lock:
                job, self._job = self._job, None
            if not job or self._stop.is_set():
                continue
            try:
                x0 = min(r[0] for _, r, _ in job)
                y0 = min(r[1] for _, r, _ in job)
                x1 = max(r[0] + r[2] for _, r, _ in job)
                y1 = max(r[1] + r[3] for _, r, _ in job)
                data = win.capture_screen(x0, y0, x1 - x0, y1 - y0)
                if not data:
                    continue
                shot = Image.frombytes('RGB', (x1 - x0, y1 - y0), data, 'raw', 'BGRX')
                ready = {}
                for name, (x, y, w, h), prep in job:
                    ready[name] = ((x, y, w, h), prep(shot.crop((x - x0, y - y0, x - x0 + w, y - y0 + h))))
                with self._lock:
                    self._done.update(ready)
            except Exception as e:
                logger.debug(f'后台截取背景失败: {e}')

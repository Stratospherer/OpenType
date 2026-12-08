# coding: utf-8
"""
玻璃胶囊浮窗：录音时显示音量，识别 / 润色时显示流动动画，文字上屏后收起

公开方法都线程安全，可在键盘钩子、音频回调、asyncio 等任意线程直接调用。
窗口与绘制在独立线程中运行，不阻塞其它逻辑。
"""
import logging
import math
import threading
import time

from .anim import Anim
from .grabber import BgGrabber
from .picker import PickAnim, PickRenderer
from .render import Renderer
import sys
if sys.platform == 'darwin':
    from . import window_mac as win       # Mac：NSPanel + 系统毛玻璃（接口和 Windows 的分层窗口一样）
else:
    from . import window as win
from . import glass as G
from core.client import live

logger = logging.getLogger('client.capsule')

FPS = 60
BG_INTERVAL = 0.05               # 实时玻璃：每隔这么久重新截一次背后画面（约 20 次/秒，在截屏线程里截）
BG_WAIT = 0.08                   # 圆圈出现前最多等背后画面这么久
TASK_TIMEOUT = 90.0              # 识别 + 润色超过这么久还没结果，视为失败
SETTLE_SECONDS = 0.26            # 结果出来后，进度走满用的时间（之后才上屏）
NOTICE_SECONDS = 1.6             # 提示文字停留时长
DB_FLOOR, DB_CEIL = -52.0, -16.0  # 音量映射范围（dBFS）


def _log_fps(stamps):
    """胶囊收起时记一笔这次显示的帧率（调试日志），看动画顺不顺"""
    if len(stamps) < 10:
        return
    gaps = [(b - a) * 1000 for a, b in zip(stamps, stamps[1:])]
    logger.debug(f'胶囊帧率：{len(stamps) / (stamps[-1] - stamps[0]):.0f} fps，{len(stamps)} 帧，'
                 f'最长间隔 {max(gaps):.0f}ms，超过 25ms 的 {sum(g > 25 for g in gaps)} 帧')


class Capsule:
    def __init__(self, blur=True, margin=72, hide_from_capture=True):
        self.blur = blur
        self.margin = margin
        self.hide_from_capture = hide_from_capture
        self._live_bg = False        # 能否在显示期间实时截背景（需要窗口不被截图看到）
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._recording = False
        self._rec_start = self._show_at = 0.0
        self._rec_task = None        # 正在录音的 task_id
        self._pending = {}           # task_id -> [提交时间, 阶段 'asr' / 'polish']
        self._live = {}              # task_id -> 边说边认出来的字
        self._hint = {}              # task_id -> 还没认出字时显示的提示（如「说出要怎么改」）
        self._notice = None          # (文字, 类型, 截止时间)
        self._level = 0.0
        self._win_visible = False    # 渲染线程维护，别的线程只读
        # 预设圆圈（选中文字后开始录音时）：{'labels', 'texts', 'sel', 'seq', 'bump', 'task'}；没有圆圈为 None
        self._pick = None
        self._pick_seq = 0
        self._pick_close = None      # 刚收起时的方式 'cancel' / 'confirm'，渲染线程取走
        self._tag = None             # (预设名, 序号)：按 ← → 换了预设，声波变成这个名字（渲染线程按序号认新旧）
        self._tag_seq = 0
        self._grabber = None         # 后台截屏（支持截图排除时才有）
        self._picker_live = False    # 圆圈窗口在用：截屏时连它背后一起截

    # ---------- 生命周期 ----------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='Capsule', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=1.0)

    # ---------- 状态接口 ----------
    def recording_started(self, show_delay=0.0, task_id=None):
        now = time.time()
        with self._lock:
            self._recording, self._rec_start, self._show_at = True, now, now + show_delay
            self._rec_task = task_id
            self._notice, self._level = None, 0.0
        self._wake.set()

    def recording_stopped(self, task_id):
        """录音结束，进入识别中（等 done / fail）"""
        with self._lock:
            self._recording = False
            self._close_pick()                      # 没选圆圈就结束了：圆圈收起，照常听写（换掉选中的字）
            if task_id:
                self._pending[task_id] = [time.time(), 'asr']
        self._wake.set()

    def recording_cancelled(self, notify=False):
        with self._lock:
            if not self._recording:
                return
            self._recording = False
            self._close_pick()
            self._forget(self._rec_task)
            if notify:
                self._notice = ('已取消', 'info', time.time() + 1.0)
        self._wake.set()

    def busy(self, task_id, label=''):
        """不经过录音、直接进入处理中（快捷键改写）：label 作为淡色提示显示"""
        with self._lock:
            self._pending[task_id] = [time.time(), 'polish']
            if label:
                self._hint[task_id] = label
        self._wake.set()

    # ---------- 预设圆圈（选中文字后开始录音时出现在胶囊上方） ----------
    def pick_open(self, task_id, labels, texts):
        """
        录音中读到了选中的文字：胶囊上方浮出一排圆圈，一开始都不选（= 照常听写，换掉选中的字）
        labels 预设名，texts 选中某个圆圈时胶囊里显示的说明
        """
        with self._lock:
            if not self._recording or task_id != self._rec_task:
                return                              # 读到选区时录音已经结束了
            self._pick_seq += 1
            self._pick = {'labels': list(labels), 'texts': list(texts), 'sel': -1,
                          'seq': self._pick_seq, 'bump': (0, 0), 'task': task_id}
            self._pick_close = None
        self._wake.set()

    def pick_move(self, sel, bump=0):
        """选中第 sel 个（-1 = 都不选）；bump=±1 表示已经到头了还在往那边按"""
        with self._lock:
            if self._pick:
                self._pick['sel'] = sel
                if bump:
                    self._pick['bump'] = (self._pick['bump'][0] + 1, bump)
        self._wake.set()

    def pick_close(self, confirm=False):
        with self._lock:
            self._close_pick(confirm)
        self._wake.set()

    def _close_pick(self, confirm=False):
        """（持锁调用）"""
        if self._pick:
            self._pick = None
            self._pick_close = 'confirm' if confirm else 'cancel'

    def tag(self, task_id, text):
        """说话时按 ← → 换了预设（或开始说话时提醒一下现在是「翻译」）：胶囊里的声波收成一条线，变成这个名字，再散回去"""
        with self._lock:
            if task_id and task_id == self._rec_task and self._recording:
                self._tag_seq += 1
                self._tag = (text, self._tag_seq)
        self._wake.set()

    def live_text(self, task_id, text):
        """边说边认：服务端每认出一段，把到目前为止的字交给胶囊显示"""
        with self._lock:
            if task_id and (task_id == self._rec_task or task_id in self._pending):
                self._live[task_id] = text or ''
        self._wake.set()

    def hint(self, task_id, text):
        """还没认出字时，胶囊里显示的淡色提示"""
        with self._lock:
            if task_id and (task_id == self._rec_task or task_id in self._pending):
                self._hint[task_id] = text or ''
        self._wake.set()

    def _forget(self, task_id):
        """（持锁调用）任务结束，丢掉它的实时文字"""
        self._live.pop(task_id, None)
        self._hint.pop(task_id, None)

    def push_level(self, rms):
        """音频线程调用：传入一块音频的 RMS（float32 采样）"""
        db = 20 * math.log10(max(rms, 1e-7))
        self._level = max(0.0, min(1.0, (db - DB_FLOOR) / (DB_CEIL - DB_FLOOR)))

    def polishing(self, task_id=None):
        """进入 LLM 润色阶段（换一套配色）"""
        with self._lock:
            for tid, item in self._pending.items():
                if (task_id is None or tid == task_id) and item[1] != 'done':
                    item[1] = 'polish'
        self._wake.set()

    def complete(self, task_id=None):
        """
        结果已经出来、马上要上屏：进度走满

        Returns:
            调用方上屏前应等待的秒数（胶囊没在显示进度时返回 0，不白等）
        """
        with self._lock:
            hit = [tid for tid in self._pending if task_id is None or tid == task_id]
            showing = self._win_visible and not self._recording
            for tid in hit:
                self._pending[tid][1] = 'done'
        self._wake.set()
        return SETTLE_SECONDS if hit and showing else 0.0

    def done(self, task_id):
        """文字已上屏：收起胶囊（若没有别的任务）"""
        with self._lock:
            self._pending.pop(task_id, None)
            self._forget(task_id)
        self._wake.set()

    def fail(self, task_id, text, kind='error'):
        live.emit('note', text=text, level=kind)       # 新手引导页面也写一遍
        with self._lock:
            self._pending.pop(task_id, None)
            self._forget(task_id)
            self._notice = (text, kind, time.time() + NOTICE_SECONDS)
        self._wake.set()

    def fail_all(self, text, kind='error'):
        """连接断开等：清掉所有等待中的任务（没有任务时不提示）"""
        with self._lock:
            if not self._pending:
                return
            for tid in self._pending:
                self._forget(tid)
            self._pending.clear()
            self._notice = (text, kind, time.time() + NOTICE_SECONDS)
        live.emit('note', text=text, level=kind)
        self._wake.set()

    def notice(self, text, kind='info', seconds=NOTICE_SECONDS):
        live.emit('note', text=text, level=kind)
        with self._lock:
            self._notice = (text, kind, time.time() + seconds)
        self._wake.set()

    # ---------- 渲染线程 ----------
    def _snapshot(self):
        """决定当前显示什么：录音 > 处理中 > 提示文字 > 隐藏"""
        now = time.time()
        with self._lock:
            for tid in [t for t, (t0, _) in self._pending.items() if now - t0 > TASK_TIMEOUT]:
                del self._pending[tid]
                self._forget(tid)
                self._notice = ('处理超时', 'warn', now + NOTICE_SECONDS)
            if self._notice and now > self._notice[2]:
                self._notice = None
            phases = [p for _, p in self._pending.values()]
            phase = ('done' if phases and all(p == 'done' for p in phases)
                     else 'polish' if 'polish' in phases else 'asr')
            pick = dict(self._pick) if self._pick else None
            pick_close, self._pick_close = self._pick_close, None
            if self._recording and now >= self._show_at:
                mode, tid = 'listen', self._rec_task
            elif self._pending:
                mode, tid = 'busy', max(self._pending, key=lambda t: self._pending[t][0])
            elif self._notice:
                mode, tid = 'msg', None
            else:
                mode, tid = 'hidden', None
            live, hint = self._live.get(tid, ''), self._hint.get(tid, '')
            if pick and mode == 'listen':
                live, hint = '', ''                  # 圆圈出来了：圆圈就在投字的地方，字先不投（选中的圆圈自己写着名字）
            waiting = self._recording and now < self._show_at
            return mode, phase, self._notice, now - self._rec_start, waiting, live, hint, pick, pick_close, self._tag

    def _target_width(self, mode, anim):
        if mode == 'msg':
            return self._renderer.message_width(anim.msg_text)
        if mode == 'hidden':
            return anim.width or self._renderer.listen_w
        return self._renderer.live_width(anim.live_text, anim.tag_text if anim.tag_t < anim.TAG_HOLD else '')

    def _place(self):
        """出现前：定位到前台窗口所在屏幕的底部居中，并截取背后画面做毛玻璃"""
        r = self._renderer
        rect, scale = win.find_work_area()
        r.set_scale(scale)
        x = (rect.left + rect.right - r.win_w) // 2
        y = rect.bottom - int(self.margin * scale) - r.h - r.top      # 玻璃上面还有一层投字的地方
        self._win.resize(x, y, r.win_w, r.win_h)
        r.clear_background()
        self._capture_background()

    def _capture_background(self):
        if not self.blur:
            return
        w = self._win
        try:
            data = win.capture_screen(w.x, w.y, w.width, w.height)
            if data:
                self._renderer.set_background(data)
        except Exception as e:
            logger.debug(f'截取背景失败，使用纯色玻璃: {e}')
        self._bg_time = time.perf_counter()

    def _place_picker(self, labels):
        """圆圈出现前：放在胶囊正上方，背后画面交给截屏线程去截（不在这里等）"""
        p, r = self._picker, self._renderer
        p.set_scale(r.scale)
        p.set_labels(labels)
        x, y = p.origin(self._win.x, r.win_w, self._win.y + r.top)
        self._pwin.resize(x, y, p.win_w, p.win_h)
        p.clear_background()
        self._picker_live = True
        if self._grabber:
            self._request_backgrounds()
        elif self.blur:
            self._capture_picker_bg()                # 系统不支持截图排除：只能在这里截一次

    def _capture_picker_bg(self):
        w = self._pwin
        try:
            data = win.capture_screen(w.x, w.y, w.width, w.height)
            if data:
                self._picker.set_background(data)
        except Exception as e:
            logger.debug(f'截取选择条背景失败: {e}')

    def _request_backgrounds(self):
        """请截屏线程截胶囊（和圆圈）背后的画面"""
        w, p = self._win, self._pwin
        targets = [('capsule', (w.x, w.y, w.width, w.height), self._renderer.prep_fn())]
        if self._picker_live:
            targets.append(('picker', (p.x, p.y, p.width, p.height), self._picker.prep_fn()))
        self._grabber.request(targets)
        self._bg_time = time.perf_counter()

    def _take_backgrounds(self):
        """截屏线程截好了：换上新的底图"""
        w, p = self._win, self._pwin
        bg = self._grabber.take('capsule', (w.x, w.y, w.width, w.height))
        if bg is not None:
            self._renderer.apply_background(bg)
        bg = self._grabber.take('picker', (p.x, p.y, p.width, p.height))
        if bg is not None:
            self._picker.apply_background(bg)

    def _step_picker(self, dt, pick, pick_close, panim, seen):
        """圆圈这一帧：打开 / 换选中 / 收起，画出来。seen 是上一帧见过的状态（seq, sel, bump, placed）"""
        if pick_close and self._pwin.visible:
            panim.close(pick_close)
        if pick and not self._win.visible:
            pick = None                              # 胶囊还没出来：等它出来再放圆圈（要按胶囊的位置放）
        if pick and seen.get('placing') != pick['seq'] and (
                not self._pwin.visible or panim.closing or seen.get('seq') != pick['seq']):
            self._place_picker(pick['labels'])
            seen.clear()
            seen.update(placing=pick['seq'], placed_at=time.perf_counter())
        if pick and seen.get('placing') == pick['seq']:
            # 等背后画面截好再出来（最多等 BG_WAIT）：不然头几帧是纯色玻璃，颜色还会跳一下
            if self._picker.bg is None and self.blur and time.perf_counter() - seen['placed_at'] < BG_WAIT:
                return
            panim.reset(len(pick['labels']), pick['sel'], self._picker.estimate_ink())
            seen.clear()
            seen.update(seq=pick['seq'], sel=pick['sel'], bump=pick['bump'])
        if pick:
            if pick['sel'] != seen['sel']:
                panim.select(pick['sel'])
                seen['sel'] = pick['sel']
            if pick['bump'] != seen['bump']:
                panim.bump(pick['bump'][1])
                seen['bump'] = pick['bump']
        if not self._pwin.visible and not pick:
            self._picker_live = False
            return
        panim.step(dt, self._picker.ink_target)
        if panim.finished:
            self._pwin.hide()
            self._picker.clear_background()
            self._picker_live = False
            return
        self._pwin.present(self._picker.frame(panim), 1.0)

    def _run(self):
        try:
            win.set_thread_dpi_aware()
            self._win = win.LayeredWindow()
            self._pwin = win.LayeredWindow()        # 预设选择条（平时不显示）
            self._renderer = Renderer()
            self._picker = PickRenderer()
            if self.blur and self.hide_from_capture:
                self._live_bg = self._win.exclude_from_capture()
                self._pwin.exclude_from_capture()
                if not self._live_bg and sys.platform == 'darwin':
                    G.BACKDROP = True                # 没有录屏权限：不截屏，胶囊后面放系统的毛玻璃
                    logger.info('没有录屏权限：胶囊用系统的毛玻璃（给 OpenType 开「录屏」权限后玻璃会和 Windows 版一样实时透出背后的画面）')
                elif not self._live_bg:
                    logger.info('系统不支持截图排除，玻璃背景改为出现时截一次')
        except Exception as e:
            logger.warning(f'胶囊浮窗初始化失败，已停用: {e}')
            return
        if self._live_bg:
            self._grabber = BgGrabber()             # 截屏要等一帧合成（约 16ms），放到别的线程，动画不卡
        anim, panim, seen, seen_tag = Anim(), PickAnim(), {}, 0
        last = time.perf_counter()
        self._bg_time = 0.0
        shown = []                                  # 这一次显示期间每帧提交的时间（收起时记一笔帧率）
        try:
            while not self._stop.is_set():
                self._win.pump()
                self._pwin.pump()
                mode, phase, notice, elapsed, waiting, live, hint, pick, pick_close, tag = self._snapshot()
                if mode == 'hidden' and not self._win.visible and not self._pwin.visible:
                    self._wake.wait(0.03 if waiting else 0.5)
                    self._wake.clear()
                    last = time.perf_counter()
                    continue
                now = time.perf_counter()
                dt, last = min(now - last, 1 / 30), now
                if self._grabber:
                    self._take_backgrounds()
                if notice:
                    anim.msg_text, anim.msg_kind = notice[0], notice[1]
                if mode in ('listen', 'busy'):
                    anim.set_live(live or hint, is_hint=not live)
                elif mode == 'msg':
                    anim.set_live('')
                if not self._win.visible:
                    if mode != 'hidden':
                        self._place()
                        anim.reset(mode, self._target_width(mode, anim))
                        anim.ink = self._renderer.estimate_ink()
                if tag and tag[1] != seen_tag:                     # 换了预设：放在出现之后，免得被 reset 清掉
                    seen_tag = tag[1]
                    if mode == 'listen':
                        anim.set_tag(tag[0])
                elif self._grabber and now - self._bg_time >= BG_INTERVAL:
                    self._request_backgrounds()     # 实时玻璃：背后画面变了，胶囊跟着变
                if self._win.visible or mode != 'hidden':
                    anim.step(dt, mode, self._target_width(mode, anim), phase, self._level, elapsed,
                              self._renderer.ink_target)
                    if mode == 'hidden' and anim.opacity < 0.02:
                        self._win.hide()
                        self._win_visible = False
                        self._renderer.clear_background()
                        _log_fps(shown)
                        shown = []
                    else:
                        frame = self._renderer.frame(anim)
                        if G.BACKDROP:
                            self._win.set_glass(self._renderer.glass_rect(anim))
                        self._win.present(frame, anim.opacity)
                        self._win_visible = True
                        shown.append(time.perf_counter())
                self._step_picker(dt, pick, pick_close, panim, seen)   # 在胶囊之后提交，叠在胶囊上面
                spare = 1 / FPS - (time.perf_counter() - now)
                if spare > 0:
                    time.sleep(spare)
        except Exception as e:
            logger.error(f'胶囊浮窗异常退出: {e}', exc_info=True)
        finally:
            if self._grabber:
                self._grabber.stop()
            self._win.destroy()
            self._pwin.destroy()

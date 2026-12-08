# coding: utf-8
"""
事件处理器

处理键盘和鼠标事件的逻辑
"""

import ctypes
import time
from . import logger


# 键盘单击模式：按下到松开超过这个时长，视为按住而非单击（秒）
TAP_MAX_DURATION = 0.5

# 用于检测「按住修饰键期间点了鼠标」（如 Ctrl+单击打开链接）
_VK_MOUSE_BUTTONS = (0x01, 0x02, 0x04)  # 左键、右键、中键
try:
    _GetAsyncKeyState = ctypes.windll.user32.GetAsyncKeyState
except AttributeError:
    _GetAsyncKeyState = None

_clicked = False                       # Mac：键盘钩子顺带听着鼠标点击（core/mac/keytap.py 调 note_click）


def note_click() -> None:
    global _clicked
    _clicked = True


def _mouse_clicked_since_last_check() -> bool:
    """GetAsyncKeyState 最低位：自上次查询以来是否按过该键（启发式，不保证精确）"""
    global _clicked
    if _GetAsyncKeyState is None:
        hit, _clicked = _clicked, False
        return hit
    # 用列表而非 any()，保证每个按键都被查询一次、标志都被清掉
    return any([_GetAsyncKeyState(vk) & 0x0001 for vk in _VK_MOUSE_BUTTONS])



class ShortcutEventHandler:
    """
    快捷键事件处理器

    处理按键按下和释放的逻辑，包括录音启动、取消、完成等
    """

    def __init__(self, tasks, pool, emulator):
        """
        初始化事件处理器

        Args:
            tasks: 快捷键任务字典
            pool: 线程池
            emulator: 快捷键模拟器
        """
        self.tasks = tasks
        self.pool = pool
        self.emulator = emulator
        self.finish_hook = None     # 单击结束录音前先问一下：返回 True 表示已经处理（不再照常结束）

    def handle_keydown(self, key_name, task) -> None:
        """处理按键按下事件"""
        # 长按模式
        if task.shortcut.hold_mode:
            if not task.is_recording:
                task.launch()
            return

        # 单击模式
        if task.released:
            from threading import Event
            task.pressed = True
            task.released = False
            task.event = Event()  # 创建新事件对象
            self.pool.submit(self._count_down, task)
            self.pool.submit(self._manage_task, task)

    def handle_keyup(self, key_name, task) -> None:
        """处理按键释放事件"""
        # 单击模式
        if not task.shortcut.hold_mode:
            if task.pressed:
                task.pressed = False
                task.released = True
                task.event.set()
            return

        # 长按模式
        if not task.is_recording:
            return

        duration = time.time() - task.recording_start_time
        logger.debug(f"[{key_name}] 松开，持续时间: {duration:.2f}s")

        if duration < task.threshold:
            self._handle_short_press(key_name, task)
        else:
            task.finish()

    # ========== 键盘单击模式（松开时判定，组合键安全） ==========

    def handle_tap_keydown(self, key_name, task) -> None:
        """单击模式按下：只记录，不动作（按住时的自动重复会被忽略）"""
        if task.tap_down_time:
            return
        task.tap_down_time = time.time()
        task.tap_dirty = False
        _mouse_clicked_since_last_check()  # 清掉之前残留的鼠标点击标志
        if not task.is_recording:
            task.app.stream.prewarm()      # 麦克风闲久了要约 0.3 秒才醒：按下就先开，松开才算开始录音

    def handle_tap_keyup(self, key_name, task) -> None:
        """单击模式松开：干净的短按才切换录音状态"""
        down_time = task.tap_down_time
        task.tap_down_time = 0.0
        if not down_time:
            return

        duration = time.time() - down_time
        if task.tap_dirty:
            logger.debug(f"[{key_name}] 期间按了其它键，视为组合键，忽略")
            return
        if _mouse_clicked_since_last_check():
            logger.debug(f"[{key_name}] 期间点了鼠标（如 Ctrl+单击），忽略")
            return
        if duration > TAP_MAX_DURATION:
            logger.debug(f"[{key_name}] 按住 {duration:.2f}s，不算单击，忽略")
            return

        if task.is_recording:
            if self.finish_hook and self.finish_hook(task):
                return                          # 录音中选了预设圆圈：执行圆圈，说的话不要了
            task.finish()
        else:
            task.launch(show_delay=0)

    def mark_combo(self, exclude=None) -> None:
        """有其它键按下：所有正按着的单击键都作废（exclude 为按键自身，避免被自己的自动重复作废）"""
        for task in self.tasks.values():
            if task is not exclude and task.tap_down_time:
                task.tap_dirty = True

    def cancel_recording(self) -> bool:
        """放弃所有进行中的录音，返回是否真的取消了录音"""
        cancelled = False
        for key_name, task in self.tasks.items():
            if task.is_recording:
                logger.info(f"[{key_name}] 用户放弃本次录音")
                task.cancel(notify=True)
                cancelled = True
        return cancelled

    def _handle_short_press(self, key_name, task) -> None:
        """处理短按情况"""
        cancel_start = time.perf_counter()
        task.cancel()
        cancel_time = (time.perf_counter() - cancel_start) * 1000
        logger.debug(f"[{key_name}] task.cancel() 耗时: {cancel_time:.2f}ms")

        if task.shortcut.suppress:
            logger.debug(f"[{key_name}] 安排异步补发按键")
            self.pool.submit(self.emulator.emulate_key, key_name)

    def _count_down(self, task) -> None:
        """倒计时（单击模式）"""
        time.sleep(task.threshold)
        task.event.set()

    def _manage_task(self, task) -> None:
        """管理录音任务（单击模式）"""
        was_recording = task.is_recording

        if not was_recording:
            task.launch()

        if task.event.wait(timeout=task.threshold * 0.8):
            if task.is_recording and was_recording:
                task.finish()
        else:
            if not was_recording:
                task.cancel()

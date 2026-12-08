# coding: utf-8
"""
一次录音（Session）：从单击右 Ctrl 开始，到结果上屏 / 放弃为止，这一次的状态都放在这里

- 开始录音时选中了什么字（后台读，不耽误录音）
- 胶囊上方的预设圆圈有没有出来、选了哪个
- 最后一次中途识别结果

以前这些分散在快捷键任务、快捷键管理器、读选区的类、结果处理器里，各自按 task_id 记，
有的还挂在每次录音都重复使用的对象上（Esc 放弃后，下一次录音吞掉方向键的 bug 就是这么来的）。
现在每次录音一个新的 Session，结束就丢掉，不会把上一次的状态带到下一次。

选中的字只在内存里，用完即丢。
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import logger

STALE_SECONDS = 180          # 超过这么久还没结束的（断线、出错没走到结束），开始新录音时清掉


@dataclass
class Session:
    id: str
    started: float = field(default_factory=time.time)
    selection: object = None                     # 开始录音时选中的字（selection.Selection），没选中为 None
    selection_ready: threading.Event = field(default_factory=threading.Event)
    circles: bool = False                        # 胶囊上方的预设圆圈出来了
    pick: int = -1                               # 选中第几个圆圈，-1 = 都没选（说的话换掉选中的字）
    last_partial: str = ''                       # 最后一次中途识别结果
    app: str = ''                                # 开始录音时在哪个软件里（读选区的线程顺手看的）
    boxed: Optional[bool] = None                 # 这个软件在不在「整理风格」的箱子里；None = 还不知道
    say: Optional[int] = None                    # 说话时按 ← → 换到第几个改写预设（-1 = 不改）；None = 没换过，用默认的

    def wait_selection(self, timeout: float = 1.0):
        """等读选区读完（最多 timeout 秒），返回选中的字；没选中返回 None"""
        self.selection_ready.wait(timeout)
        return self.selection


class Sessions:
    """进行中的录音（按 task_id）"""

    def __init__(self):
        self._lock = threading.Lock()
        self._items = {}
        self.on_selection: Optional[Callable[[Session], None]] = None   # 读到了选中的字：浮出预设圆圈
        self.on_app: Optional[Callable[[Session], None]] = None         # 知道了在哪个软件里（还没读选区）：要不要提醒现在的预设

    def begin(self, task_id: str, read_selection: bool = True) -> Session:
        """开始录音时调用；read_selection：在后台看一眼当前有没有选中文字"""
        s = Session(task_id)
        with self._lock:
            for tid in [t for t, it in self._items.items() if s.started - it.started > STALE_SECONDS]:
                del self._items[tid]
            self._items[task_id] = s
        if read_selection:
            threading.Thread(target=self._grab, args=(s,), name='SelectionGrab', daemon=True).start()
        else:
            s.selection_ready.set()
        return s

    def get(self, task_id: str) -> Optional[Session]:
        with self._lock:
            return self._items.get(task_id)

    def end(self, task_id: str) -> Optional[Session]:
        """这次录音结束了（上屏 / 放弃 / 出错）：丢掉它的状态"""
        with self._lock:
            return self._items.pop(task_id, None)

    def _grab(self, s: Session):
        try:
            from core.tools.window_detector import get_active_window_info
            from .selection import read_selection
            app = get_active_window_info().get('process_name', '') or ''
            s.app = app
            if self.on_app:
                self.on_app(s)
            s.selection = read_selection(app)
        except Exception as e:
            logger.debug(f"读选区出错（不影响听写）: {e}")
        finally:
            s.selection_ready.set()
        if s.selection is None or self.get(s.id) is not s:
            return                                   # 没选中，或者读完时这次录音已经结束了
        logger.info(f"[改写] {s.selection.app} 里选中了 {len(s.selection.text)} 个字"
                    + ('' if s.selection.editable else '（只读，结果放进剪贴板）'))
        from .capsule import get_capsule
        get_capsule().hint(s.id, '← → 选预设；直接说就换掉选中的字')
        from . import live
        live.emit('selection', n=len(s.selection.text))
        if self.on_selection:
            self.on_selection(s)

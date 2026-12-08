"""
LLM 输出中断：按 Esc（Config.llm_stop_key）停止正在进行的整理 / 改写

按键由快捷键钩子（ShortcutManager）接收后调用 on_stop_pressed，
这里不再单独装一个全局键盘钩子。
"""
import threading

from . import logger


class StopMonitor:
    def __init__(self):
        self._stop_event = threading.Event()

    def should_stop(self) -> bool:
        return self._stop_event.is_set()

    def reset(self):
        """开始新的输出前调用"""
        self._stop_event.clear()

    def on_stop_pressed(self):
        logger.debug("检测到 ESC 键按下，停止 LLM 输出")
        self._stop_event.set()

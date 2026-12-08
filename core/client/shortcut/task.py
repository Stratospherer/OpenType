# coding: utf-8
"""
快捷键任务模块

管理单个快捷键的录音任务状态
"""

from __future__ import annotations
import asyncio
import sys
import time
import uuid
from threading import Event

from config_client import ClientConfig as Config
from typing import TYPE_CHECKING, Optional

from . import logger
from core.tools.my_status import Status
from core.client.capsule import get_capsule
from core.client import live
 
if TYPE_CHECKING:
    from core.client.shortcut.shortcut_config import Shortcut
    from core.client.state import ClientState
    from core.client.audio.recorder import AudioRecorder
    from core.client.app import CapsWriterClient



class ShortcutTask:
    """
    单个快捷键的录音任务

    跟踪每个快捷键独立的录音状态，防止互相干扰。
    """

    def __init__(self, app: CapsWriterClient, shortcut: Shortcut, recorder_class=None):
        """
        初始化快捷键任务

        Args:
            app: 客户端 App 实例
            shortcut: 快捷键配置
            recorder_class: AudioRecorder 类（可选，用于延迟导入）
        """
        self.app = app
        self.shortcut = shortcut
        self._recorder_class = recorder_class

        # 任务状态
        self.task: Optional[asyncio.Future] = None
        self.recording_start_time: float = 0.0
        self.is_recording: bool = False

        # hold_mode 状态跟踪
        self.pressed: bool = False
        self.released: bool = True
        self.event: Event = Event()

        # 键盘单击模式状态跟踪（按下时刻、期间是否按了别的键）
        self.tap_down_time: float = 0.0
        self.tap_dirty: bool = False

        # 当前录音会话的任务 ID（胶囊浮窗用它匹配识别结果）
        self.task_id: Optional[str] = None

        # 线程池（用于 countdown）
        self.pool = None

        # 录音状态动画
        self._status = Status('开始录音', spinner='point')

    @property
    def state(self) -> ClientState:
        """快捷访问状态单例"""
        return self.app.state

    def _get_recorder(self) -> AudioRecorder:
        """获取 AudioRecorder 实例"""
        if self._recorder_class is None:
            from core.client.audio.recorder import AudioRecorder
            self._recorder_class = AudioRecorder
        return self._recorder_class(self.app)

    def launch(self, show_delay: Optional[float] = None) -> None:
        """
        启动录音任务

        Args:
            show_delay: 录音多久后才显示胶囊（秒）。None 表示用触发阈值，
                        避免长按模式下短按补发时胶囊一闪而过
        """
        # 识别引擎没连上就不录了，免得说完一大段才发现白说
        if not self.app.ws.is_connected:
            status = self.app.engine.status()
            logger.warning(f"[{self.shortcut.key}] {status}，不开始录音")
            get_capsule().notice(status, kind='info' if status.endswith('…') else 'error')
            return

        logger.info(f"[{self.shortcut.key}] 触发：开始录音")

        # 记录开始时间
        self.recording_start_time = time.time()
        self.is_recording = True
        self.task_id = str(uuid.uuid1())
        get_capsule().recording_started(
            self.threshold if show_delay is None else show_delay, task_id=self.task_id
        )
        self.app.learner.stop_watching()        # 上一句的自动学词收尾：接下来输入框的变化是这次造成的
        # 选中了文字再说话 = 改写：后台看一眼有没有选中文字（不耽误录音）
        self.app.sessions.begin(self.task_id, read_selection=sys.platform in ('win32', 'darwin') and getattr(Config, 'voice_edit', True))

        # 将开始标志放入队列
        asyncio.run_coroutine_threadsafe(
            self.state.queue_in.put({'type': 'begin', 'time': self.recording_start_time, 'data': None}),
            self.app.loop
        )

        # 更新录音状态
        self.state.start_recording(self.recording_start_time)
        self.app.stream.acquire(self.task_id)     # 这时候才开麦克风（不录音时关着，省电）
        live.emit('start', key=self.shortcut.key)

        # 打印动画：正在录音
        self._status.start()

        # 启动识别任务
        recorder = self._get_recorder()
        recorder.task_id = self.task_id
        self.task = asyncio.run_coroutine_threadsafe(
            recorder.record_and_send(),
            self.app.loop,
        )

    def cancel(self, notify: bool = False) -> None:
        """
        取消录音任务

        Args:
            notify: 是否在胶囊里提示「已取消」（用户主动放弃时为 True，短按误触为 False）
        """
        logger.debug(f"[{self.shortcut.key}] 取消录音任务{'（用户放弃）' if notify else '（时间过短）'}")

        self.is_recording = False
        self.state.stop_recording()
        self.app.stream.release()                # 录完就关麦克风
        live.emit('cancel', by='user' if notify else 'short')
        self._status.stop()
        get_capsule().recording_cancelled(notify=notify)
        self.app.sessions.end(self.task_id)

        if self.task:
            self.task.cancel()
        self.task = None

    def finish(self) -> None:
        """完成录音任务"""
        logger.info(f"[{self.shortcut.key}] 释放：完成录音")

        self.is_recording = False
        self.state.stop_recording()
        self.app.stream.release()                # 录完就关麦克风
        live.emit('stop')
        self._status.stop()
        get_capsule().recording_stopped(self.task_id)
        self.app.llm.warmup()

        asyncio.run_coroutine_threadsafe(
            self.state.queue_in.put({
                'type': 'finish',
                'time': time.time(),
                'data': None
            }),
            self.app.loop
        )

        # 执行 restore（可恢复按键 + 非阻塞模式）
        # 阻塞模式下按键不会发送到系统，状态不会改变，不需要恢复
        if self.shortcut.is_toggle_key() and not self.shortcut.suppress:
            self._restore_key()

    def _restore_key(self) -> None:
        """恢复按键状态（防自捕获逻辑由 ShortcutManager 处理）"""
        # 通知管理器执行 restore
        # 防自捕获：管理器会设置 flag 再发送按键
        manager = self._manager_ref()
        if manager:
            logger.debug(f"[{self.shortcut.key}] 自动恢复按键状态 (suppress={self.shortcut.suppress})")
            manager.schedule_restore(self.shortcut.key)
        else:
            logger.warning(f"[{self.shortcut.key}] manager 引用丢失，无法 restore")

# coding: utf-8
"""
识别结果处理模块

ResultProcessor：连上识别引擎、收消息；中途结果交给胶囊显示，最终结果交给 core.client.pipeline 处理。
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Optional

from core.client.state import console
from core.protocol import RecognitionMessage
from core.client.capsule import get_capsule
from core.client.pipeline import handle_final, show_partial
from . import logger

if TYPE_CHECKING:
    from core.client.state import ClientState
    from core.client.app import CapsWriterClient
    from core.client.connection import WebSocketManager


class ResultProcessor:
    """识别结果处理器：连接、接收、分发"""

    def __init__(self, app: CapsWriterClient):
        self.app = app
        self._exit_event = asyncio.Event()
        self._loop = asyncio.get_running_loop()  # 保存事件循环引用

    @property
    def state(self) -> ClientState:
        return self.app.state

    @property
    def ws(self) -> WebSocketManager:
        return self.app.ws

    def request_exit(self):
        """请求退出处理循环（线程安全）"""
        logger.info("收到退出请求，设置退出事件")
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._exit_event.set)
        else:
            self._exit_event.set()

    async def start(self) -> None:
        """开启工作循环（含自动重联）"""
        while not self._exit_event.is_set():
            # 1. 尝试连接，失败则（必要时在后台拉起识别引擎后）重试
            if not await self.ws.connect():
                self.app.engine.on_connect_failed()
                await asyncio.sleep(1 if self.app.engine.alive else 2)
                continue

            # 2. 消息接收循环
            while not self._exit_event.is_set():
                try:
                    message = await self.ws.receive()
                    if message is None: break
                    await self._handle_message(message)
                except Exception as e:
                    logger.debug(f"连接异常中断: {e}")
                    break

            console.print(f'[bold red]已断开服务端连接[/bold red]\n')
            get_capsule().fail_all('服务端已断开')
            self._cleanup()

    async def _handle_message(self, message: Optional[RecognitionMessage]) -> None:
        if message is None:
            return
        text = message.text
        delay = message.time_complete - message.time_submit
        session = self.app.sessions.get(message.task_id)

        if not message.is_final:
            logger.debug(f"接收到识别结果，文本: {text[:50]}{'...' if len(text) > 50 else ''}, 时延: {delay:.2f}s")
            if session:
                session.last_partial = text or ''
            show_partial(self.app.hotword, message.task_id, text)
            return

        logger.info(f"收到最终识别结果: {text}, 时延: {delay:.2f}s")
        # 看松开时已经认出了多少字：如果常常是全的，就值得在松开时先开始整理（和尾段识别并行）
        total = len(re.sub(r'[\W_]+', '', text or ''))
        if total and session:
            seen = len(re.sub(r'[\W_]+', '', session.last_partial))
            logger.debug(f"松开前已认出 {seen} / {total} 字，尾段 {total - seen} 字")

        capsule = get_capsule()
        try:
            await handle_final(self.app, message, delay, session)
        except Exception:
            capsule.fail(message.task_id, '处理出错')
            raise
        finally:
            capsule.done(message.task_id)          # 无论成功失败，处理完都收起（对已移除的任务无副作用）
            self.app.sessions.end(message.task_id)

    def _cleanup(self) -> None:
        """清理资源"""
        if self.state.websocket is not None:
            try:
                if self.state.websocket.closed:
                    self.state.websocket = None
                    logger.debug("WebSocket 连接已清理")
            except Exception:
                self.state.websocket = None

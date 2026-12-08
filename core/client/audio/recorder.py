# coding: utf-8
"""
音频录制模块

提供 AudioRecorder 类用于管理录音会话，包括开始录音、
发送音频数据到服务端、结束录音等功能。
"""

from __future__ import annotations

import asyncio
import base64
import uuid
from typing import TYPE_CHECKING, Optional

import numpy as np
import websockets

from config_client import ClientConfig as Config
from core.client.state import console
from core.client.audio.file_manager import AudioFileManager
from core.client.audio.pause import PauseCutter
from core.client.connection import WebSocketManager
from core.client.capsule import get_capsule
from core.protocol import AudioMessage
from . import logger

# 音量超过这个（dBFS）才算「听到了声音」，之后才把热词上下文发给识别模型。
# 这台电脑的麦克风驱动安静时直接输出 0（约 -140 dB），说话在 -45 ~ -15 dB
HEARD_DB = -50.0

if TYPE_CHECKING:
    from core.client.state import ClientState
    from core.client.app import CapsWriterClient

# 日志记录器


class AudioRecorder:
    """
    音频录制器
    
    管理一次完整的录音会话，包括：
    - 从音频流接收数据
    - 可选地保存到本地文件
    - 将音频数据发送到识别服务端
    """
    
    def __init__(self, app: CapsWriterClient):
        """
        初始化录制器
        
        Args:
            app: 客户端 App 实例
        """
        self.app = app
        self.task_id: Optional[str] = None
        self._file_manager: Optional[AudioFileManager] = None
        self._start_time: float = 0.0
        self._duration: float = 0.0
        self._cache: list = []
        self._cutter: Optional[PauseCutter] = None
        self._context: str = ''          # 这次录音发给识别引擎的上下文（hot.txt 的词）
        self._heard: bool = False        # 这次录音里听到过像是说话的声音

    @property
    def state(self) -> ClientState:
        """快捷访问状态单例"""
        return self.app.state

    @property
    def _ws_manager(self) -> WebSocketManager:
        """快捷访问桥接到 app.ws"""
        return self.app.ws
    
    async def _send_message(self, message: AudioMessage) -> None:
        """发送消息到服务端"""
        if not self._ws_manager.is_connected:
            if message.is_final:
                self.state.pop_audio_file(message.task_id)
                get_capsule().fail(message.task_id, '服务端未连接')
                console.print('    服务端未连接，无法发送\n')
                logger.warning("服务端未连接，无法发送音频数据")
            return

        # 使用 WebSocketManager 发送协议消息
        success = await self._ws_manager.send(message)
        if not success and message.is_final:
            self.state.pop_audio_file(message.task_id)
            get_capsule().fail(message.task_id, '发送失败')
            # 具体错误日志由 WebSocketManager 记录

    def _send_audio(self, data: np.ndarray) -> None:
        """一块 48k 录音 → 16k 单声道发给服务端；开了停顿即切的话，由 PauseCutter 决定发哪些、在哪儿切"""
        mono = np.mean(data[::3], axis=1)
        db = 20 * np.log10(max(float(np.sqrt(np.mean(np.square(mono)))), 1e-7))
        if db >= HEARD_DB:
            self._heard = True
        if self._cutter:
            blocks, cut = self._cutter.push(mono, db, len(mono) / 16000)
        else:
            blocks, cut = [mono], False
        if not blocks:
            return
        message = AudioMessage(
            task_id=self.task_id,
            source='mic',
            data=base64.b64encode(np.concatenate(blocks).tobytes()).decode('utf-8'),
            is_final=False,
            time_start=self._start_time,
            seg_duration=Config.mic_seg_duration,
            seg_overlap=Config.mic_seg_overlap,
            context=self._context if self._heard else '',
            language=Config.language,
            cut=cut,
        )
        asyncio.create_task(self._send_message(message))

    async def record_and_send(self) -> None:
        """
        录音并发送数据

        从队列中读取音频数据，保存到文件（如果启用），
        并发送到服务端进行识别。
        """
        try:
            # 生成唯一任务 ID（快捷键任务会预先指定，便于胶囊浮窗匹配结果）
            self.task_id = self.task_id or str(uuid.uuid1())
            logger.debug(f"创建录音任务，任务ID: {self.task_id}")

            self._start_time = 0.0
            self._duration = 0.0
            self._cache = []
            pause = getattr(Config, 'mic_pause_cut', 0)
            self._cutter = PauseCutter(pause=pause) if pause and pause > 0 else None
            # 告诉识别模型这次可能会说到哪些词（hot.txt）；一次录音里的每一段都用同一份
            # 听到有人说话之前不带：整段都是静音时，带着热词表模型会把热词表念出来
            self._context = self.app.hotword.asr_context()
            self._heard = False
            if self._context:
                logger.debug(f"识别上下文 {len(self._context)} 字")
            
            # 音频文件管理
            file_path = None
            if Config.save_audio:
                self._file_manager = AudioFileManager()
            
            # 从队列读取数据
            while task := await self.state.queue_in.get():
                self.state.queue_in.task_done()
                
                if task['type'] == 'begin':
                    self._start_time = task['time']
                    logger.debug(f"录音开始，时间戳: {self._start_time}")
                    
                elif task['type'] == 'data':
                    # 在阈值之前积攒音频数据
                    if task['time'] - self._start_time < Config.threshold:
                        self._cache.append(task['data'])
                        continue
                    
                    # 创建音频文件
                    if Config.save_audio and self._file_manager and file_path is None:
                        file_path, _ = self._file_manager.create(
                            task['data'].shape[1],
                            self._start_time
                        )
                        self.state.register_audio_file(self.task_id, file_path)
                        logger.debug(f"创建音频文件: {file_path}")
                    
                    # 获取音频数据
                    if self._cache:
                        data = np.concatenate(self._cache)
                        self._cache.clear()
                    else:
                        data = task['data']
                    
                    # 保存音频至本地文件（录音文件始终是完整的，停顿即切只影响发给引擎的部分）
                    self._duration += len(data) / 48000
                    if Config.save_audio and self._file_manager:
                        self._file_manager.write(data)

                    # 发送音频数据用于识别
                    self._send_audio(data)

                elif task['type'] == 'finish':
                    # 如果有缓存的数据未发送，先发送缓存
                    if self._cache:
                        data = np.concatenate(self._cache)
                        self._cache.clear()
                        
                        self._duration += len(data) / 48000
                        if Config.save_audio and self._file_manager:
                            self._file_manager.write(data)
                        self._send_audio(data)

                    # 完成写入本地文件
                    if Config.save_audio and self._file_manager:
                        self._file_manager.finish()
                        logger.debug("完成音频文件写入")
                    
                    console.print(f'任务标识：{self.task_id}')
                    console.print(f'    录音时长：{self._duration:.2f}s')
                    logger.info(f"录音任务完成，任务ID: {self.task_id}, 时长: {self._duration:.2f}s")
                    
                    # 告诉服务端音频片段结束了
                    message = AudioMessage(
                        task_id=self.task_id,
                        source='mic',
                        data='',
                        is_final=True,
                        time_start=self._start_time,
                        seg_duration=Config.mic_seg_duration,
                        seg_overlap=Config.mic_seg_overlap,
                        context=self._context if self._heard else '',
                        language=Config.language,
                    )
                    asyncio.create_task(self._send_message(message))
                    break

        except asyncio.CancelledError:
            # 录音被取消（短按时间过短 / 单击模式超时取消）。
            # 此时本会话的 begin 以及阈值前积攒的 data 可能还残留在全局
            # queue_in 中，而该队列由所有录音会话共用。若不清理，下一次
            # record_and_send() 会读到带旧 task_id 语义的脏数据，导致
            # 「前文丢失 / 旧结果混入」的串线问题。
            drained = 0
            while True:
                try:
                    self.state.queue_in.get_nowait()
                    self.state.queue_in.task_done()
                    drained += 1
                except asyncio.QueueEmpty:
                    break
            logger.debug(
                f"录音任务被取消，已排空队列残留 {drained} 条，任务ID: {self.task_id}"
            )
            # 已经开始写的录音文件（用户中途放弃时）：关闭并删除
            if Config.save_audio and self._file_manager and self._file_manager.file_handle:
                self._file_manager.finish()
                file_path = self.state.pop_audio_file(self.task_id)
                try:
                    if file_path:
                        file_path.unlink(missing_ok=True)
                except OSError as e:
                    logger.debug(f"删除放弃的录音文件失败: {e}")
            raise

        except Exception as e:
            logger.error(f"录音任务错误: {e}", exc_info=True)
    
    def get_file_manager(self) -> Optional[AudioFileManager]:
        """获取当前的文件管理器"""
        return self._file_manager

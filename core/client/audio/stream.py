# coding: utf-8
"""
音频流管理模块

提供 AudioStreamManager 类用于管理音频输入流，包括流的创建、
启动、停止和设备检测。
"""

from __future__ import annotations

import os
import sys
import time
import threading
from typing import TYPE_CHECKING, Optional
from core.client import live

import numpy as np
import sounddevice as sd

from config_client import ClientConfig as Config
from core.client.state import console
from core.client.capsule import get_capsule
from . import logger

if TYPE_CHECKING:
    from core.client.state import ClientState
    from ..app import CapsWriterClient



WARM_SECONDS = 1.5      # 单击键按下后先开着麦克风多久（组合键不会开始录音，过了这么久就关）


class AudioStreamManager:
    """
    音频流管理器

    负责管理音频输入流的生命周期，包括：
    - 检测和选择音频设备
    - 创建和启动音频流
    - 处理音频数据回调
    - 流的重启和关闭

    Attributes:
        state: 客户端状态实例
        sample_rate: 采样率（默认 48000Hz）
        block_duration: 每个数据块的时长（秒，默认 0.05s）
    """

    SAMPLE_RATE = 48000
    BLOCK_DURATION = 0.05  # 50ms

    def __init__(self, app: CapsWriterClient):
        """
        初始化音频流管理器

        Args:
            app: 客户端 App 实例
        """
        self.app = app
        self._channels = 1
        self._running = False  # 标志是否应该运行
        self._wake = threading.Event()   # 叫醒管麦克风的线程：开始 / 结束录音、麦克风意外断了
        self._lock = threading.Lock()
        self._worker = None
        self._broken = False             # 麦克风意外断了，要刷新设备列表
        self._task_id = ''               # 这次录音（打不开麦克风时在胶囊里提示）
        self._gen = 0                    # 第几次打开：自己关掉的流结束时，回调对不上代数就不管
        self._warm_until = 0.0           # 单击键按下后先开着麦克风，到这个时间还没开始录音就关

    @property
    def state(self) -> ClientState:
        """快捷访问状态单例"""
        return self.app.state

    def _audio_callback(
        self,
        indata: np.ndarray,
        frames: int,
        time_info,
        status: sd.CallbackFlags
    ) -> None:
        """
        音频数据回调函数

        当音频流接收到新数据时调用，将数据放入异步队列中。
        """
        # 只在录音状态时处理数据
        if not self.state.recording:
            return

        # 音量交给胶囊浮窗显示（新手引导页面也要）
        rms = float(np.sqrt(np.mean(np.square(indata))))
        get_capsule().push_level(rms)
        live.push_level(rms)

        import asyncio

        # 将数据放入队列
        if self.app.loop and self.state.queue_in:
            asyncio.run_coroutine_threadsafe(
                self.state.queue_in.put({
                    'type': 'data',
                    'time': time.time(),
                    'data': indata.copy(),
                }),
                self.app.loop
            )

    def _on_stream_finished(self, gen: int = -1) -> None:
        """音频流结束回调：自己关掉的（代数对不上）不管，意外断开才重开"""
        if gen != self._gen or not self._running:
            return
        if not threading.main_thread().is_alive():
            return

        logger.info("音频流意外结束，正在尝试重启...")
        self.reopen()

    def start(self) -> Optional[sd.InputStream]:
        """
        启动音频流

        Returns:
            创建的音频输入流，如果失败返回 None
        """
        if self._running:
            logger.debug("音频流已在运行，跳过启动")
            return self.state.stream
        if os.environ.get('CAPSWRITER_FAKE_MIC'):
            return self._start_fake_mic(os.environ['CAPSWRITER_FAKE_MIC'])

        # 检测音频设备
        try:
            device = sd.query_devices(kind='input')
            self._channels = min(2, device['max_input_channels'])
            device_name = device.get('name', '未知设备')
            console.print(
                f'使用默认音频设备：[italic]{device_name}，声道数：{self._channels}',
                end='\n\n'
            )
            logger.info(f"找到音频设备: {device_name}, 声道数: {self._channels}")
        except UnicodeDecodeError:
            logger.warning("无法获取音频设备名称（编码问题）")
        except sd.PortAudioError:
            logger.error("未找到麦克风设备")
            input('按回车键退出')
            sys.exit(1)

        # 麦克风交给一个线程管：默认只在录音时打开（mic_idle_close），不录就关着
        self._running = True
        self._worker = threading.Thread(target=self._keeper, name='MicKeeper', daemon=True)
        self._worker.start()
        self._wake.set()                                 # mic_idle_close = False 时马上打开
        logger.debug(f"音频流已就绪: 采样率={self.SAMPLE_RATE}, 块大小={int(self.BLOCK_DURATION * self.SAMPLE_RATE)}"
                     + ('，只在录音时打开麦克风' if getattr(Config, 'mic_idle_close', True) else '，麦克风一直开着'))
        return None

    def _start_fake_mic(self, control: str) -> None:
        """
        测试用的假麦克风（只在设了环境变量 CAPSWRITER_FAKE_MIC 时）：不开真的麦克风；
        每次开始录音时读 control 文件里写的 wav 路径（16kHz 单声道），按真实速度喂进录音，放完了喂静音。
        后面的停顿即切、识别、整理、上屏都是真的，自动测试不用对着扬声器放声音。
        """
        import wave

        def load():
            try:
                with open(control, encoding='utf-8') as f:
                    path = f.read().strip()
                with wave.open(path) as w:
                    pcm = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
                return np.repeat(pcm, 3)[:, None]           # 16k → 48k（录音那边每 3 个取 1 个，原样还原）
            except Exception as e:
                logger.warning(f"假麦克风读不到 wav：{e}")
                return np.zeros((0, 1), np.float32)

        def run():
            block = int(self.BLOCK_DURATION * self.SAMPLE_RATE)
            audio, pos, was_recording = None, 0, False
            next_t = time.perf_counter()
            while self._running:
                if self.state.recording and not was_recording:
                    audio, pos = load(), 0                  # 新的一次录音：从头放这次的 wav
                was_recording = self.state.recording
                chunk = audio[pos:pos + block] if audio is not None else np.zeros((0, 1), np.float32)
                pos += block
                if len(chunk) < block:
                    chunk = np.concatenate([chunk, np.zeros((block - len(chunk), 1), np.float32)])
                self._audio_callback(chunk, block, None, None)
                next_t += self.BLOCK_DURATION
                time.sleep(max(0.0, next_t - time.perf_counter()))

        self._running = True
        threading.Thread(target=run, name='FakeMic', daemon=True).start()
        logger.warning(f"测试模式：用假麦克风（{control}），不录真实声音")
        return None

    def stop(self) -> None:
        """退出时：停掉管麦克风的线程，关掉麦克风"""
        if not self._running:
            return

        self._running = False  # 标记为停止
        self._wake.set()
        with self._lock:
            self._close()
        if self._worker and self._worker is not threading.current_thread():
            self._worker.join(timeout=2)

    def reopen(self) -> None:
        """麦克风意外断了（拔了设备、换了默认设备）：交给管麦克风的线程刷新设备列表、需要的话重新打开"""
        logger.info("正在重启音频流...")
        self._broken = True
        self._wake.set()

    def _refresh_portaudio(self) -> None:
        """重载 PortAudio，更新设备列表"""
        try:
            sd._terminate()
            sd._ffi.dlclose(sd._lib)
            sd._lib = sd._ffi.dlopen(sd._libname)
            sd._initialize()
        except Exception as e:
            logger.warning(f"重载 PortAudio 时发生警告: {e}")
        time.sleep(0.1)                                  # 等待设备稳定

    # ---------- 只在录音时开麦克风 ----------
    # 麦克风一直开着，就算没在录音，Windows 的音频服务（audiodg）也一直在处理声音：实测约占一个 CPU 核的 10%，
    # 整台笔记本待机多耗约 1.7 瓦。所以录音时才开、录完就关。
    # 刚关不久再开，第一块声音约 0.1 秒就到；闲了半分钟以上，设备睡了，要约 0.32 秒。
    # 用户按完键最快约 0.5 秒开口，所以单击键一按下（还没松开、还不知道是不是单击）就先开：prewarm
    def prewarm(self) -> None:
        """（按键钩子线程）单击键刚按下：先开麦克风；松开才算开始录音，不是单击（组合键）的话过一会儿自己关掉"""
        self._warm_until = time.time() + WARM_SECONDS
        self._wake.set()

    def acquire(self, task_id: str = '') -> None:
        """开始录音时调用（在按键钩子线程里，要快）：叫管麦克风的线程去打开"""
        self._task_id = task_id
        self._wake.set()

    def release(self) -> None:
        """录音结束 / 放弃时调用：叫管麦克风的线程去关掉"""
        self._wake.set()

    def _want_open(self) -> bool:
        return self._running and (self.state.recording or time.time() < self._warm_until
                                  or not getattr(Config, 'mic_idle_close', True))

    def _keeper(self) -> None:
        """管麦克风的线程：打开、关掉都在这一个线程里做（PortAudio 不要多线程同时开关），不卡按键钩子"""
        while self._running:
            left = self._warm_until - time.time()            # 先开着等松开的那一会儿过了，回来看要不要关
            self._wake.wait(left + 0.05 if 0 < left < 30 else 30)
            self._wake.clear()
            with self._lock:
                if not self._running:
                    break
                if self._broken:
                    self._broken = False
                    self._close()
                    self._refresh_portaudio()
                want = self._want_open()
                if want and self.state.stream is None:
                    if self._open() is None and self.state.recording:
                        get_capsule().hint(self._task_id, '麦克风打不开：可能被别的软件占用了')
                        live.emit('note', text='麦克风打不开', level='error')
                elif not want and self.state.stream is not None:
                    self._close()

    def _open(self) -> Optional[sd.InputStream]:
        self._gen += 1
        gen = self._gen
        try:
            stream = sd.InputStream(
                samplerate=self.SAMPLE_RATE,
                blocksize=int(self.BLOCK_DURATION * self.SAMPLE_RATE),
                device=None,
                dtype="float32",
                channels=self._channels,
                callback=self._audio_callback,
                finished_callback=lambda: self._on_stream_finished(gen),
            )
            stream.start()
            self.state.stream = stream
            logger.debug("麦克风已打开")
            return stream
        except Exception as e:
            logger.error(f"打开麦克风失败: {e}")
            if '-9999' in str(e):
                logger.error("麦克风被占用或没权限：设置 > 隐私和安全性 > 麦克风 打开「允许桌面应用访问麦克风」；"
                             "麦克风属性里关掉「允许应用程序独占控制该设备」和「增强效果」")
            return None

    def _close(self) -> None:
        stream, self.state.stream = self.state.stream, None
        if stream is None:
            return
        self._gen += 1                                   # 自己关的：它的 finished_callback 对不上代数，不会当成意外断开
        try:
            stream.close()
            logger.debug("麦克风已关闭")
        except Exception as e:
            logger.debug(f"关闭麦克风时发生错误: {e}")

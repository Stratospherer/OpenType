# coding: utf-8
import asyncio
from . import logger
from ..ui import TipsDisplay
from ..capsule import start_capsule
from config_client import ClientConfig as Config, __version__


class MicRunner:
    """
    麦克风模式运行器：负责麦克风模式下的资源初始化、识别处理器循环及生命周期监控。
    """
    def __init__(self, app):
        self.app = app
        self.processor = None

    @property
    def state(self):
        return self.app.state

    @property
    def ws_manager(self):
        return self.app.ws

    @property
    def tray_manager(self):
        return self.app.tray

    def start_resources(self):
        """初始化麦克风模式特有资源 (音频硬件、快捷键、UI 托盘)"""
        # 1. 托盘、胶囊浮窗
        self.tray_manager.start()
        if getattr(Config, 'capsule', False):
            start_capsule(blur=Config.capsule_blur, margin=Config.capsule_margin,
                          hide_from_capture=getattr(Config, 'capsule_hide_from_capture', True))

        # 2. UI 提示
        TipsDisplay.show_mic_tips()

        # 3. 开启运行组件 (音频流、快捷键监听)
        self.app.stream.start()
        self.app.shortcut.start()
        
        # 5. 开启后台服务 (热词、LLM、后台页面)
        self.app.hotword.start()
        self.app.llm.start()
        self.app.dash.start()
        self.app.dash_icon.start()
        self.app.updater.start()

        # 6. 启动时清理一次旧录音，并刷新后台数据（删掉的录音不再显示播放按钮）
        if Config.save_audio:
            from ..audio.file_manager import prune_recordings
            prune_recordings(getattr(Config, 'audio_keep', 0))
        import threading
        threading.Thread(target=self.app.history.export, name='HistoryExport', daemon=True).start()

        # 7. 都起来了：要是刚换上新版本，就算更新成功（不然 core/update_boot.py 会退回旧版本）
        from core.update_boot import mark_ok
        mark_ok()

    async def run(self):
        """麦克风模式主入口"""

        logger.info("=" * 50)
        logger.info(f"CapsWriter Offline Client {__version__} (麦克风模式)")
        logger.info(f"日志级别: {Config.log_level}")

        # 0. 只允许一个语音输入在运行；再次双击图标 → 打开后台，然后退出
        import os
        from .. import instance
        restarting = os.environ.pop('CAPSWRITER_RESTART', None)
        if not instance.acquire(wait=15 if restarting else 0):
            logger.info("语音输入已经在运行，打开后台后退出")
            self.app.history.open_dashboard(refresh=False)
            return

        # 1. 资源启动
        self.start_resources()
        
        # 2. 启动核心处理器 (内部处理连接与循环)
        
        from ..output import ResultProcessor
        self.processor = ResultProcessor(self.app)
        await self.processor.start()
            


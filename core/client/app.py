# coding: utf-8
"""
CapsWriter Offline 客户端主程序门面类 (Facade)

采用外观模式统一管理音频流 (AudioStreamManager)、
识别结果处理 (ResultProcessor) 和快捷键管理 (ShortcutManager)。
"""

import os
import sys
import asyncio
from pathlib import Path

from .state import ClientState
from . import logger
from config_client import ClientConfig as Config, __version__
from core.tools.signal_handler import register_signal
from .state import console
from .connection import WebSocketManager
from typing import TYPE_CHECKING, Optional
from .manager import TrayManager, MicRunner
from .audio.stream import AudioStreamManager
from .shortcut.shortcut_manager import ShortcutManager
from .shortcut.shortcut_config import Shortcut


from .hotword.manager import HotwordManager
from .llm.llm_handler import LLMHandler
from .output.text_output import TextOutput
from .history import HistoryStore
from .dashboard_server import DashboardServer
from .dash_icon import DashIcon
from .learner import WordLearner
from .hotclean import HotCleaner
from .session import Sessions
from .engine import EngineManager
from .updater import Updater
from .capsule import stop_capsule
from core.tools.empty_working_set import empty_current_working_set
from platform import system



class CapsWriterClient:
    """
    CapsWriter 客户端门面类
    
    管理的外部接口简洁：start()。
    """
    def __init__(self):
        # 确保正确的工作目录（Mac 打包版是 ~/Library/Application Support/OpenType，见 config_client.BASE_DIR）
        from config_client import BASE_DIR
        self.base_dir = Path(BASE_DIR)
        os.chdir(self.base_dir)
            
        # 初始化事件循环
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
            
        # 初始化状态容器
        self.state = ClientState(app=self)

        # 初始化热词管理器
        self.hotword = HotwordManager(
            hotword_files=None,
            threshold=Config.hot_thresh,
            similar_threshold=Config.hot_similar
        )

        # 4. 初始化 LLM 润色系统
        self.llm = LLMHandler(app=self)
        
        self.output = TextOutput()
        self.history = HistoryStore(self.base_dir, app=self)
        self.dash = DashboardServer(self)     # 后台的本机服务（托盘打开的后台从这里加载，能直接改设置）
        from .history import DASHBOARD_TITLE
        self.dash_icon = DashIcon(str(self.base_dir / 'assets' / 'icon.ico'), DASHBOARD_TITLE)   # 后台窗口在任务栏上的图标
        self.learner = WordLearner(self.base_dir)
        self.hot_clean = HotCleaner(self)     # 每天查一遍自动学到的热词，学歪了的删掉（后台「热词」页能恢复）
        self.hot_clean.start()
        self.sessions = Sessions()      # 进行中的录音（每次录音一个 Session）
        self.updater = Updater(self)    # 检查更新、下载更新包（后台「设置」最下面；侧栏左下角的图标有更新时变黄）

        # 初始化各管理器
        self.engine = EngineManager(self.base_dir)
        self.ws = WebSocketManager(self)
        self.tray = TrayManager(self)

        # 实例化硬件资源管理组件
        self.stream = AudioStreamManager(self)
        self.shortcut = ShortcutManager(self, [Shortcut(**sc) for sc in Config.shortcuts])

        # 内存清理
        empty_current_working_set()

    def stop(self):
        """
        统一释放所有资源（清理顺序：硬件 -> 托盘 -> WebSocket -> State）
        """
        logger.info("正在执行 CapsWriterClient 资源释放...")

        # 1. 停止核心运行组件
        self.shortcut.stop()
        self.stream.stop()

        # 2. 托盘、胶囊浮窗、后台服务
        self.tray.stop()
        self.dash_icon.stop()
        self.dash.stop()
        stop_capsule()

        # 3. 关闭监控
        self.hotword.stop()
        self.llm.stop()

        # 4. 关闭 WebSocket 连接，再关掉我们在后台拉起的识别引擎
        try:
            self.ws.close_sync()
        finally:
            self.engine.stop()

        # 5. 重置 State
        try:
            self.state.reset()
        except Exception as e:
            logger.warning(f"重置状态时发生错误: {e}")

        # 6. 停止事件循环（最后一步，确保前面的异步操作已调度）。Mac 上事件循环在后台线程，退出可能是菜单栏（主线程）点的
        try:
            self.loop.call_soon_threadsafe(self.loop.stop)
        except RuntimeError:
            pass

        logger.info("资源释放完成")
        console.print('[green4]再见！')


    def start(self):
        """
        启动客户端 (唯一入口)
        
        自动根据命令行参数识别模式。内部管理异步循环。
        """

        # 注册退出函数
        register_signal(self.stop)

        if any(os.path.exists(f) for f in sys.argv[1:]):
            logger.warning("不再支持把音视频文件拖到程序上转字幕，按普通的麦克风听写启动")
        runner = MicRunner(self)

        if sys.platform == 'darwin':
            # Mac：主线程跑 AppKit（菜单栏、胶囊、后台窗口），asyncio 在后台线程
            from core.ui.macos_app import run
            run(self.loop, runner.run(), on_reopen=self.history.open_dashboard)
            return

        try:
            self.loop.run_until_complete(runner.run())
        except RuntimeError:
            ...



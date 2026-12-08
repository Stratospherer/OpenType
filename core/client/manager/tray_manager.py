# coding: utf-8
import os
from . import logger
from config_client import ClientConfig as Config


class TrayManager:
    """
    托盘管理器：负责系统托盘图标的初始化、菜单构建及回调处理。
    """
    def __init__(self, app):
        self.app = app

    @property
    def state(self):
        return self.app.state

    def start(self):
        """初始化系统托盘图标"""
        if not Config.enable_tray:
            return

        try:
            from ..ui import enable_min_to_tray
        except ImportError as e:
            logger.warning(f"托盘模块导入失败，跳过托盘功能: {e}")
            return

        # 托盘用不带底板的水晶（icon.ico 是带白瓷底板的，给快捷方式用）
        icon_path = os.path.join(self.app.base_dir, 'assets', 'icon-tray.ico')
        if not os.path.exists(icon_path):
            icon_path = os.path.join(self.app.base_dir, 'assets', 'icon.ico')
        
        # 启用托盘
        enable_min_to_tray(
            'OpenType · 语音输入',
            icon_path,
            exit_callback=self.app.stop,
            show_console=False,                         # 黑窗口不展示：左键单击图标 = 打开后台
            # 只留两项：其它的后台里都有（复制、热词、删刚学的词），音频断了会自己重开
            more_options=[
                ('后台', self._open_dashboard, True),
                ('新手引导', self._open_welcome),
            ]
        )
        logger.info("托盘图标已启用")

    def stop(self):
        """停止托盘图标"""
        if not Config.enable_tray:
            return
            
        try:
            from ..ui import stop_tray
            stop_tray()
            logger.info("TrayManager: 托盘图标已卸载")
        except Exception as e:
            logger.debug(f"TrayManager: 卸载托盘时发生错误: {e}")

    def _open_dashboard(self):
        """打开后台页面（数据统计、历史记录、词典）"""
        import threading
        threading.Thread(target=self.app.history.open_dashboard, name='OpenDashboard', daemon=True).start()

    def _open_welcome(self):
        """新手引导：怎么说话、放弃、改写、纠错"""
        import threading
        threading.Thread(target=self.app.history.open_welcome, name='OpenWelcome', daemon=True).start()

    def _request_exit(self, icon=None, item=None):
        """托盘图标引用的退出回调"""
        logger.info("托盘退出: 用户点击退出菜单，准备清理资源并退出")
        self.app.stop()

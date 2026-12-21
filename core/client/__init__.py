# coding: utf-8
"""
客户端模块

提供 CapsWriter 客户端的所有功能模块。

模块架构：
- state: 客户端状态管理
- connection/: WebSocket 连接管理
- audio/: 音频相关（录制、流、文件管理）
- shortcut/: 快捷键处理（原 input/）
- output/: 结果处理和输出（原 processing/）
- ui/: 用户界面
"""

# 最先执行：双击启动时立刻藏起黑窗口，不等后面几秒的加载
from .console import hide_own_console
hide_own_console()

# 第二件事：有等着装的更新就先换文件，换完重新启动（core/update_boot.py；上次换的新版本没起来就退回旧版本）
from core import update_boot
update_boot.run()

from config_client import ClientConfig as Config
from core.logger import get_logger, setup_logger

# 直接在这里配置主日志级别
setup_logger('client', level=Config.log_level)
logger = get_logger('client')

# 门面类
from core.client.app import CapsWriterClient

__all__ = [
    'CapsWriterClient',
]


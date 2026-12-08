"""
LLM 模块：用 DeepSeek（LLM/default.py 里配置）整理听写结果、改写选中的文字
"""
from core import get_logger

logger = get_logger('client')

from .llm_handler import LLMHandler, LLMResult
from .llm_role_config import RoleConfig
from .llm_role_loader import RoleLoader
from .llm_message_builder import MessageBuilder
from .llm_client_pool import ClientPool
from .llm_stop_monitor import StopMonitor
from .llm_output_typing import handle_typing_mode

__all__ = [
    'LLMHandler',
    'LLMResult',
    'RoleConfig',
    'RoleLoader',
    'MessageBuilder',
    'ClientPool',
    'StopMonitor',
    'handle_typing_mode',
]

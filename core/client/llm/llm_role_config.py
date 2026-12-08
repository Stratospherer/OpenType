"""
大模型配置（LLM/default.py 里写的那些字段）
"""

from dataclasses import dataclass, field
from typing import Dict, Any


@dataclass
class RoleConfig:
    """整理听写 / 改写选中文字用的大模型配置"""

    DEFAULT_ROLE_NAME = '默认'

    name: str = ''                               # 留空 = 默认（整理听写）；改写时换成「改写」
    module_name: str = ""                         # 来自哪个模块（如 "LLM.default"）
    enabled: bool = True

    # API
    provider: str = 'ollama'                      # API 提供商
    api_url: str = ''                             # 留空则按 provider 用默认地址
    api_key: str = ''
    model: str = 'gemma3:4b'

    # 功能
    enable_thinking: bool = False                 # 是否启用思考（仅 Ollama 支持）
    enable_hotwords: bool = False                 # 是否把可能的热词告诉模型

    # 生成参数
    temperature: float = 0.7
    top_p: float = 0.9
    max_tokens: int = 1024                        # 0 表示用模型默认值
    stop: str = ''
    extra_options: Dict[str, Any] = field(default_factory=dict)  # 额外的 API 参数

    # 提示词前缀
    prompt_prefix_hotwords: str = '热词列表：'
    prompt_prefix_selection: str = '选中文字：'
    prompt_prefix_input: str = '用户输入：'

    system_prompt: str = ''

    @property
    def display_name(self) -> str:
        return self.name or self.DEFAULT_ROLE_NAME

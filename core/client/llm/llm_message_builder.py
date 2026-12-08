
# coding: utf-8
"""
LLM 消息构建模块

负责组装 LLM 请求的完整上下文，包括：
1. System Prompt（系统提示词）
2. 热词列表（RAG 检索）、hot-fix.txt 的纠错记录
3. 选中的文字（改写时）
4. 用户输入
5. 图片数据（可选）
"""

from __future__ import annotations

import json
from typing import List, Dict, Optional, Tuple, Any

from .llm_role_config import RoleConfig
from .llm_constants import estimate_tokens
from . import logger

# 「纠错」记下的普通词（hot-fix.txt）：不强制替换，只告诉 DeepSeek 用户以前这样改过，由它看上下文判断
FIX_NOTE_PREFIX = ('用户以前在别的句子里纠正过的语音识别错误（左边是当时认错的写法，右边是改对的词）。'
                   '这只是参考：左边本身也常是正确的词，只有在这句话里左边明显说不通、换成右边才通顺时才改，拿不准就保持原样：')

# 后台「设置」里写的整理风格：只接在后面写效果很弱（「保留原话」那条和例子会把它压回去），
# 所以换掉 LLM/default.py 里「保留原话和语气」那一条，用户消息开头再写一遍；那条被改掉了就退回接在最后
KEEP_LINE = '- 不改写、不润色文风、不扩写、不总结、不换成书面语，尽量保留用户的原话和语气'
KEEP_STYLED = ('- 不扩写、不总结、不加用户没说的意思，信息一点都不能少\n'
               '- 文风按用户的要求（下面的例子只示范怎么去口头禅、补标点，文风以这条为准）：{style}')
STYLE_HEAD = '\n\n# 用户要的风格（和上面「保留原话和语气」冲突时，以这条为准；意思和信息一点都不能变）\n'


class MessageBuilder:
    """LLM 消息构建器"""

    def __init__(self, app):
        """
        初始化消息构建器
        """
        self.app = app

    def build_messages(
        self,
        role_config: RoleConfig,
        user_content: str,
        image_data: Optional[str] = None,
        hotwords: Optional[List[Tuple[str, float]]] = None,
        selection_text: str = "",
        style: str = ""
    ) -> List[Dict]:
        """
        构建 LLM 请求消息

        Args:
            role_config: 角色配置
            user_content: 用户输入内容
            image_data: 图片数据（base64 编码）
            hotwords: 匹配的热词列表 [(热词, 分数), ...]
            selection_text: 用户选中的文字
            style: 用户自己写的整理风格（只有听写整理传）：接在 system prompt 后面，前面那段不变，缓存还能命中

        Returns:
            完整的消息列表
        """
        messages = []

        # 1. System Prompt
        if role_config.system_prompt:
            prompt = role_config.system_prompt
            if style:
                prompt = (prompt.replace(KEEP_LINE, KEEP_STYLED.format(style=style.strip())) if KEEP_LINE in prompt
                          else prompt.rstrip() + STYLE_HEAD + style.strip() + '\n')
            messages.append({
                "role": "system",
                "content": prompt
            })

        # 3. 用户内容构建 (集中式构建，方便管理格式)
        context_parts = []

        # 3.1 热词列表（混在里面的 FixNote 是 hot-fix.txt 的纠错记录，单独写一行，不当热词）
        if role_config.enable_hotwords and hotwords:
            try:
                # hotwords 结构为 [(source, match, score), ...]
                fixes = [item for item in hotwords if getattr(item, 'is_fix', False)]
                words = [item[1] for item in hotwords if not getattr(item, 'is_fix', False)]

                if words:
                    context_parts.append(f"{role_config.prompt_prefix_hotwords}[{', '.join(words)}]")
                    logger.debug(f"[消息构建] 已添加热词列表")
                if fixes:
                    notes = '；'.join(f'{old}→{new}' for old, new, _ in fixes)
                    context_parts.append(f"{FIX_NOTE_PREFIX}{notes}")
                    logger.debug(f"[消息构建] 已添加纠错记录 {notes}")
            except Exception as e:
                logger.error(f"[ERROR] Failed to process hotwords: {e}")
                logger.error(f"[ERROR] hotwords details: {[(type(hw), hw) for hw in hotwords[:5]]}")
                raise

        # 3.2 选中文字
        if selection_text:
             context_parts.append(f"{role_config.prompt_prefix_selection}{selection_text}")
             logger.debug(f"[消息构建] 已添加选中文字")

        # 3.3 整理风格：离要整理的字近一点，模型更听
        if style:
            context_parts.append(f"整理要求：{style.strip()}")

        # 3.4 最终组装
        context_str = "\n\n".join(context_parts)
        context_str = context_str + "\n\n" if context_str else ""

        user_content = f"{context_str}{role_config.prompt_prefix_input}{user_content}"

        # 构建最终用户消息
        final_user_msg = {"role": "user", "content": user_content}

        # 处理图片数据（注意：有图片时会将 content 改为列表格式）
        if image_data:
             final_user_msg["content"] = [
                 {"type": "text", "text": user_content},
                 {"type": "image_url", "image_url": {"url": image_data}}
             ]

        messages.append(final_user_msg)

        # 打印完整的上下文 JSON
        self._debug_print_messages(role_config.name, messages)

        return messages

    def _debug_print_messages(self, role_name: str, messages: List[Dict]):
        """日志：DEBUG 记 token 估算，INFO 记发出去的那条用户消息"""
        try:
            total_tokens = sum(estimate_tokens(m['content']) for m in messages if isinstance(m.get('content'), str))
            logger.debug(f"[LLM 请求] {role_name or '默认'}：约 {total_tokens} tokens")
            content = messages[-1].get('content', '')
            if isinstance(content, list):
                content = "\n".join(item.get('text', '') for item in content if item.get('type') == 'text')
            bar = '=' * 70
            logger.info(f"\n{bar}\n[LLM 请求] 角色: {role_name or '默认'}\n{content}\n{bar}\n")
        except Exception as e:
            logger.error(f"消息日志输出失败: {e}")

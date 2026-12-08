"""
读 LLM/default.py 里的大模型配置

文件改了（换模型、改提示词），下一次用的时候自动重新读，不用重启。
"""
import sys
from dataclasses import fields, replace
from pathlib import Path

from .llm_role_config import RoleConfig
from . import logger

MODULE = 'LLM.default'


class RoleLoader:
    def __init__(self):
        from config_client import BASE_DIR
        self.path = Path(BASE_DIR) / 'LLM' / 'default.py'
        self._mtime = None
        self._role = self._disabled()

    @staticmethod
    def _disabled():
        return RoleConfig(module_name='', enabled=False)

    def get_default_role(self) -> RoleConfig:
        """当前的大模型配置；读不到（文件没了、写错了）时返回一个未启用的配置"""
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            return self._disabled()
        if mtime != self._mtime:
            self._mtime = mtime
            self._role = self._load()
        return self._role

    def _load(self) -> RoleConfig:
        try:
            sys.modules.pop(MODULE, None)
            module = __import__(MODULE, fromlist=[''])
        except SyntaxError as e:
            logger.error(f"LLM/default.py 第 {e.lineno} 行写错了：{e.msg}，暂时不整理")
            return self._disabled()
        except Exception as e:
            logger.error(f"读取 LLM/default.py 失败：{e}，暂时不整理")
            return self._disabled()
        if not hasattr(module, 'provider') or not hasattr(module, 'model'):
            logger.error("LLM/default.py 里缺少 provider 或 model，暂时不整理")
            return self._disabled()
        config = {f.name: getattr(module, f.name) for f in fields(RoleConfig)
                  if f.name not in ('module_name', 'name') and hasattr(module, f.name)}
        role = RoleConfig(module_name=MODULE, **config)
        if role.enabled and not role.api_key and role.provider not in ('ollama', 'lmstudio'):
            # 没填 Key（比如刚拿到安装包的同事）：当成没开整理，直接上屏原文；不然每句都弹「API Key 无效」
            logger.info("没有大模型的 API Key（根目录 .env 里填 DEEPSEEK_API_KEY，填完重启），先不整理，直接上屏")
            role = replace(role, enabled=False)
        logger.info(f"大模型配置：{role.provider} / {role.model}" + ('' if role.enabled else '（未启用）'))
        return role

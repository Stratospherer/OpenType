"""
读 LLM/default.py 里的大模型配置；settings.json 里有 llm_api（后台填了豆包、元宝的 Key，或者自己写的别家），
就用它的 provider / api_url / model / Key 盖在上面（提示词、温度这些照用 default.py 的，见 llm_vendors.py）

文件改了（换模型、改提示词）、后台里换了 Key 或换了家，下一次用的时候自动重新读，不用重启。
"""
import json
import os
import re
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
        self._stamp = None
        self._role = self._disabled()

    @staticmethod
    def _disabled():
        return RoleConfig(module_name='', enabled=False)

    def get_default_role(self) -> RoleConfig:
        """当前的大模型配置；读不到（文件没了、写错了）时返回一个未启用的配置"""
        try:
            stamp = (self.path.stat().st_mtime, json.dumps(_api(), sort_keys=True),       # 后台「设置」里换了 Key、换了家也重读
                     tuple(sorted((k, v) for k, v in os.environ.items() if k.endswith('_API_KEY'))))
        except OSError:
            return self._disabled()
        if stamp != self._stamp:
            self._stamp = stamp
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
        api = _api()
        if api:
            role = replace(role, provider=api['provider'], api_url=api['api_url'], model=api['model'],
                           api_key=os.environ.get(api['key_env'], '') if api['key_env'] else '')
        if role.enabled and not role.api_key and role.provider not in ('ollama', 'lmstudio'):
            # 没填 Key（比如刚拿到安装包的同事）：当成没开整理，直接上屏原文；不然每句都弹「API Key 无效」
            logger.info("没有大模型的 API Key（后台「设置」里填），先不整理，直接上屏")
            role = replace(role, enabled=False)
        logger.info(f"大模型配置：{role.provider} / {role.model}" + ('' if role.enabled else '（未启用）'))
        return role


def _api():
    """settings.json 里的 llm_api（格式不对就当没有）"""
    from config_client import ClientConfig as Config
    from .llm_vendors import clean_api
    return clean_api(getattr(Config, 'llm_api', None))


def key_env() -> str:
    """现在的 Key 从哪个环境变量读：llm_api 里写的，不然看 default.py 里 api_key 那行（默认 DEEPSEEK_API_KEY）"""
    api = _api()
    if api:
        return api['key_env']
    from config_client import BASE_DIR
    try:
        text = (Path(BASE_DIR) / 'LLM' / 'default.py').read_text(encoding='utf-8')
    except OSError:
        text = ''
    m = re.search(r"""^api_key\s*=\s*os\.environ\.get\(\s*['"](\w+)['"]""", text, re.M)
    return m.group(1) if m else 'DEEPSEEK_API_KEY'

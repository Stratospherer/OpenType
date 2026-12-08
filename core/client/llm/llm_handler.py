"""
LLM 整理：把听写结果交给 DeepSeek 去口头禅、改口误、补标点，再上屏

配置在 LLM/default.py；改写选中的文字在 llm_edit.py（同一套接口和模型，换提示词）。
"""
from dataclasses import dataclass
from typing import Tuple, Optional

from .llm_role_loader import RoleLoader
from .llm_role_config import RoleConfig
from .llm_client_pool import ClientPool
from .llm_message_builder import MessageBuilder
from .llm_processor import LLMProcessor
from .llm_stop_monitor import StopMonitor
from . import logger


@dataclass
class LLMResult:
    """LLM 处理结果"""
    result: str                    # 上屏的文字
    role_name: Optional[str]       # '默认' / '改写'；没经过大模型为 None
    processed: bool                # 是否经过大模型
    token_count: int
    polish_time: float             # 总耗时（秒）
    input_text: str
    generation_time: float = 0.0   # 生成时间（秒，从第一个 token 开始）
    style_box: str = ''            # 按软件分的整理风格：用了哪个箱子；空 = 默认风格


def style_for(proc: str):
    """这句打进了哪个软件 → (箱子名, 整理风格)。软件在后台「整理风格」的哪个箱子里，就用那个箱子的；都不在 → ('', 默认风格)"""
    from config_client import ClientConfig as Config
    p = (proc or '').lower()
    for box in (getattr(Config, 'polish_profiles', None) or []) if p else []:
        if p in (box.get('apps') or ()):
            return box.get('name', ''), box.get('style', '') or ''
    return '', getattr(Config, 'polish_style', '') or ''


class LLMHandler:
    def __init__(self, app):
        logger.info("初始化 LLM 处理器")
        self.app = app
        self.role_loader = RoleLoader()
        self.client_pool = ClientPool()
        self.message_builder = MessageBuilder(app)
        self.processor = LLMProcessor(self.client_pool)
        self.monitor = StopMonitor()            # Esc 中断（按键在快捷键钩子里接，见 ShortcutManager）

    @property
    def default_role(self) -> RoleConfig:
        return self.role_loader.get_default_role()

    def start(self):
        self.default_role                       # 启动时先读一次，配置写错了早点在日志里看到

    def stop(self):
        pass

    def warmup(self):
        """
        录音结束时预热到 LLM 服务的连接（后台线程，不阻塞）

        空闲后第一次请求要重新做 TLS 握手，实测多出 1~2 秒；
        趁服务端识别的这段时间先连上，润色时直接复用连接。
        """
        import threading
        from config_client import ClientConfig as Config

        role = self.default_role
        if not Config.llm_enabled or not role.enabled or role.provider in ('ollama', 'lmstudio'):
            return

        def _ping():
            try:
                client = self.client_pool.get_client(role.provider, role.api_url, role.api_key)
                client.models.list()
            except Exception as e:
                logger.debug(f"LLM 连接预热失败（不影响使用）: {e}")

        threading.Thread(target=_ping, name='LLMWarmup', daemon=True).start()

    def process(self, role_config: RoleConfig, content: str, matched_hotwords=None, callback=None, style=None) -> Tuple[str, int, float]:
        """（在线程里调用）调大模型。style：这句用的整理风格，None = 默认的。返回 (处理后的文本, token 数, 生成时间秒)"""
        logger.debug(f"开始 LLM 处理 [{role_config.display_name}] [内容长度: {len(content)}]")
        from config_client import ClientConfig as Config
        messages = self.message_builder.build_messages(role_config, content, hotwords=matched_hotwords,
                                                       style=getattr(Config, 'polish_style', '') if style is None else style)
        return self.processor.process(role_config=role_config, messages=messages, callback=callback,
                                      should_stop_check=self.monitor.should_stop)

    async def process_and_output(self, text: str, paste: bool = None, matched_hotwords=None, task_id: str = None,
                                 app_name: str = '') -> Optional[LLMResult]:
        """
        整理听写结果并上屏

        Args:
            text: 识别结果（已做过热词替换）
            paste: 是否用粘贴上屏（None 则遵循配置）
            matched_hotwords: 可能的热词（含 hot-fix.txt 的纠错记录）
            task_id: 录音任务 ID（胶囊浮窗据此切换到「润色中」）
            app_name: 这句要打进的软件（进程名）：它在哪个整理风格的箱子里，就按那个箱子的风格整理
        """
        import time
        from .llm_output_typing import handle_typing_mode, output_text
        from core.client.output.text_output import count_semantic_units
        from core.client.capsule import get_capsule, settle
        from config_client import ClientConfig as Config

        start_time = time.time()
        self.monitor.reset()
        role = self.default_role

        # 短句（「好的」「OK」）没什么可整理的，直接上屏，省一次网络往返
        skip_short = getattr(Config, 'llm_skip_short', 0)
        if not role.enabled or (skip_short and count_semantic_units(text) <= skip_short):
            if role.enabled:
                logger.debug(f"短句跳过 LLM: {text}")
            await settle(task_id)
            await output_text(text, paste)
            self.app.state.set_output_text(text)
            return LLMResult(result=text, role_name=None, processed=False,
                             token_count=0, polish_time=0, input_text=text)

        get_capsule().polishing(task_id)
        box, style = style_for(app_name)
        if box:
            logger.debug(f"整理风格：{app_name} 在「{box}」里")
        result, token_count, gen_time = await handle_typing_mode(self, text, paste, matched_hotwords, role, text,
                                                                 task_id=task_id, style=style)
        if result:
            self.app.state.set_output_text(result)
        return LLMResult(result=result, role_name=role.display_name, processed=True, token_count=token_count,
                         polish_time=time.time() - start_time, input_text=text, generation_time=gen_time, style_box=box)

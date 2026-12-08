# coding: utf-8
"""
第 1 步：把识别结果整理干净（热词、规则、繁简、末尾标点），并看清楚这句话要上屏到哪个软件
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Optional

from config_client import ClientConfig as Config
from core.client.state import console
from core.client.output.text_output import TextOutput
from core.client.capsule import get_capsule
from core.tools.window_detector import get_active_window_info
from core.tools.zhconv import convert as zhconv_convert
from . import logger


@dataclass
class Utterance:
    """一句话在流水线里的样子"""
    message: object                 # 服务端发来的最终识别结果（core.protocol.RecognitionMessage）
    raw: str                        # 识别原文（去掉末尾标点）
    text: str                       # 热词、规则、繁简处理之后
    delay: float                    # 松开到识别完的时间（秒）
    app: str = ''                   # 当前在前台的软件（进程名）
    paste: bool = False             # 用粘贴上屏（否则模拟打字）
    hotwords: list = field(default_factory=list)   # 可能的热词，交给大模型参考

    @property
    def task_id(self) -> str:
        return self.message.task_id


def _correct(hotword, text: str):
    """热词替换 + 规则替换；返回 (替换后的字, 音素纠错结果)"""
    result = hotword.get_phoneme_corrector().correct(text, k=10)
    if Config.hot:
        text = result.text
    return result, text


def show_partial(hotword, task_id: str, text: str) -> None:
    """边说边认：中途结果做一遍热词替换（和最终结果一致，不会先闪一下错字），交给胶囊显示"""
    text = (text or '').strip()
    if not text:
        return
    try:
        _, text = _correct(hotword, text)
        text = hotword.get_rule_corrector().substitute(text)
    except Exception as e:
        logger.debug(f"中途结果热词替换失败: {e}")
    get_capsule().live_text(task_id, text.rstrip('，。,. '))


def clean(hotword, message, delay: float) -> Optional[Utterance]:
    """整理最终识别结果；什么都没认出来（含只有标点，如噪音被认成「.」）返回 None"""
    text = message.text
    if Config.traditional_convert:
        try:
            text = zhconv_convert(text, Config.traditional_locale)
        except Exception as e:
            logger.warning(f"繁体转换失败: {e}")

    t0 = time.monotonic()
    correction, text = _correct(hotword, text)
    text = TextOutput.strip_punc(text)
    text = hotword.get_rule_corrector().substitute(text)
    elapsed = time.monotonic() - t0
    if not re.sub(r'[\W_]+', '', text):
        return None
    if hotword.is_echo(message.text):
        logger.info(f"识别结果只是把热词表念了一遍（多半没人说话），当作没听清: {message.text[:60]}")
        return None

    raw = TextOutput.strip_punc(message.text)
    console.print(f'    转录时延：{delay:.2f}s' + (f'  热词时延: {elapsed:.2f}s' if Config.hot else ''))
    console.print(f'    识别结果：[green]{raw}')
    if raw != text:
        console.print(f'    热词替换：[cyan]{text}')
        logger.debug(f"热词替换后: {text[:50]}{'...' if len(text) > 50 else ''}")
    matched, similar = correction.matches, correction.similars
    if matched and Config.hot:
        console.print('    完全匹配：' + ', '.join(f"{origin}->[green4]{hw}[/]" for origin, hw, score in matched))
    if similar and Config.hot:
        replaced = {hw for _, hw, _ in matched}
        rest = [(o, hw, sc) for o, hw, sc in similar if hw not in replaced]
        if rest:
            logger.debug('潜在热词: ' + '; '.join(f"{o}->{hw}({sc:.2f})" for o, hw, sc in rest))

    app = get_active_window_info().get('process_name', '')
    logger.debug(f"当前活动窗口: {app}")
    paste = Config.paste or any(a.lower() == app.lower() for a in Config.paste_apps)
    return Utterance(message=message, raw=raw, text=text, delay=delay, app=app, paste=paste,
                     hotwords=list(similar or []))

# coding: utf-8
"""
一句话从识别完到上屏的流水线

    clean.clean()      整理识别结果：热词、规则、繁简、末尾标点；看清楚要上屏到哪个软件
    actions.dictate()  听写：DeepSeek 整理后上屏（选中了字就换掉它；要改写选中的字用预设圆圈，不在这里）
    archive.archive()  上屏以后：保存录音、记听写历史、盯输入框自动学词

ResultProcessor 收到最终结果后调用 handle_final()；中途结果调用 show_partial()。
"""
from __future__ import annotations

from core.client.capsule import get_capsule
from core.tools.asyncio_to_thread import to_thread
from core.client import logger

from .clean import Utterance, clean, show_partial
from . import actions
from .archive import archive

__all__ = ['handle_final', 'show_partial', 'Utterance']


async def handle_final(app, message, delay: float, session=None) -> None:
    """最终识别结果 → 整理 → 做事（上屏）→ 归档。session：这次录音的状态（开始时选中了什么字）"""
    capsule = get_capsule()
    u = clean(app.hotword, message, delay)
    if u is None:
        logger.info("识别结果为空，跳过")
        app.state.pop_audio_file(message.task_id)
        capsule.fail(message.task_id, '没听清', kind='info')
        return

    # 选中了字也照常听写：说的话就是要打的字（说「翻译成英文」就打出这几个字，不去执行），粘贴时换掉选中的字。
    # 要按要求改选中的字，录音时用方向键选预设圆圈（ShortcutManager._finish_with_circle），不开口
    if session:
        await to_thread(session.wait_selection, 1.0)   # 等读选区收尾：聊天软件里是模拟 Ctrl+C 读的，别和上屏抢剪贴板
    llm_result, pasted = await actions.dictate(app, u, session), True

    capsule.done(u.task_id)                       # 文字已上屏，立刻收起胶囊（后面的归档不必等）
    archive(app, u, llm_result, pasted)

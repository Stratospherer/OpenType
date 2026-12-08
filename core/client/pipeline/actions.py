# coding: utf-8
"""
第 2 步：上屏

听写：DeepSeek 整理后上屏（没开大模型就直接上屏）。选中了字也一样，粘贴时换掉选中的字；
改写选中的字只走预设圆圈（llm_edit.preset_edit / fix_words），说的话不当指令
"""
from __future__ import annotations

import asyncio

import sys

if sys.platform == 'win32':
    import keyboard
else:
    keyboard = None

from config_client import ClientConfig as Config
from core.client.capsule import settle
from . import logger


async def _auto_enter(delay: float) -> None:
    """延迟发送回车键（enter_apps 里的软件，如同花顺：输入股票名后要回车）"""
    await asyncio.sleep(delay)
    if keyboard is not None:
        keyboard.press_and_release('enter')
    else:                                          # Mac：用 pynput 发回车
        from pynput.keyboard import Controller, Key
        c = Controller()
        c.press(Key.enter)
        c.release(Key.enter)
    logger.debug(f"自动回车已发送 (延迟 {delay}s)")


async def dictate(app, u, session=None):
    """
    普通听写：DeepSeek 整理（带上热词和 hot-fix.txt 的纠错记录，风格看这句打进哪个软件）后上屏。返回 LLMResult（没开大模型为 None）
    说话时按 ← → 选了改写预设（或者默认就是上次选的那个）：不走整理，按预设改好再上屏（llm_edit.dictate_preset）
    """
    for name, delay in Config.enter_apps:
        if name.lower() == u.app.lower():
            asyncio.create_task(_auto_enter(delay))
    if not Config.llm_enabled:
        await settle(u.task_id)                   # 进度走满，再上屏
        await app.output.output(u.text, paste=u.paste)
        app.state.set_output_text(u.text)
        return None
    # 「纠错」记过的普通词：这句里出现了认错的写法，就提醒 DeepSeek，由它看上下文判断
    fix_notes = app.learner.fix_notes(u.text)
    if fix_notes:
        logger.debug(f"纠错记录: {'; '.join(f'{o}->{n}' for o, n, _ in fix_notes)}")
    choice = app.shortcut.say_choice(session, u.app) if getattr(app, 'shortcut', None) else None
    if choice:
        from core.client.llm.llm_edit import dictate_preset
        return await dictate_preset(app, u, choice[0], choice[1], u.hotwords + fix_notes)
    return await app.llm.process_and_output(u.text, paste=u.paste, matched_hotwords=u.hotwords + fix_notes,
                                            task_id=u.task_id, app_name=u.app)

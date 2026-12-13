# coding: utf-8
"""
第 3 步：上屏以后的事（不耽误上屏）：保存 / 清理录音、控制台打印整理结果、记听写历史、盯输入框自动学词
"""
from __future__ import annotations

from pathlib import Path

from config_client import ClientConfig as Config
from core.client.state import console
from core.client.audio.file_manager import AudioFileManager, prune_recordings
from . import logger


def _estimate_tokens(text: str) -> int:
    chinese = sum(1 for c in text if '一' <= c <= '鿿')
    return int(chinese / 1.5 + (len(text) - chinese) / 4)


def _format_llm_result(r) -> str:
    text = r.result.replace('\n', ' ').replace('\r', ' ')
    text = text[:50] + '...' if len(text) > 50 else text
    tokens = r.token_count or _estimate_tokens(text)
    speed = f'    {tokens / r.generation_time:.1f} tokens/s' if r.generation_time > 0 and tokens else ''
    return f"    模型结果{f'[{r.role_name}]' if r.role_name else ''}：[green]{text}[/green]{speed}"


def save_audio(app, u):
    """录音改名成识别结果开头几个字，只留最新几条；返回录音相对路径（后台播放用），没保存返回 None"""
    if not Config.save_audio:
        return None
    path = app.state.pop_audio_file(u.task_id)
    rel = None
    if path:
        fm = AudioFileManager()
        fm.file_path = path
        saved = fm.rename(u.text, u.message.time_start)
        try:
            rel = Path(saved).resolve().relative_to(app.base_dir.resolve()).as_posix() if saved else None
        except ValueError:
            rel = None
    prune_recordings(getattr(Config, 'audio_keep', 0))
    return rel


def archive(app, u, llm_result, pasted: bool) -> None:
    audio = save_audio(app, u)
    if Config.llm_enabled and llm_result and llm_result.processed:
        console.print(_format_llm_result(llm_result))
    tokens = llm_result.token_count if llm_result else 0
    tok_in, tok_out = getattr(tokens, 'prompt', 0), int(tokens or 0)
    processed = bool(llm_result and llm_result.processed and (tok_in or tok_out))   # 调用失败退回原文的不算整理
    final = (llm_result.result if llm_result else u.text) or ''
    box = getattr(llm_result, 'style_box', '') if processed else ''
    if final:
        app.history.record(**({'style': box} if box else {}),
            ts=u.message.time_start, dur=round(u.message.duration, 2), raw=u.raw, out=final,
            app=u.app, role=(llm_result.role_name if processed else ''),
            asr_t=round(u.delay, 2), llm_t=round(llm_result.polish_time, 2) if processed else 0,
            polished=processed, audio=audio,
            tok_in=tok_in, tok_out=tok_out, tok_cache=getattr(tokens, 'cached', 0),
            **({'model': tokens.model} if processed and getattr(tokens, 'model', '') else {}),   # 接口回复里说的模型名
        )
        # 盯着输入框：你把哪个词改掉了，就记进热词（识别原文留在内存里，「纠错」时用来找认错的样子）
        app.learner.watch(final if pasted else '', u.app, raw=u.raw)   # 结果在剪贴板里、没上屏的不用盯
    console.line()

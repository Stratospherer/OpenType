# coding: utf-8
"""
改写选中的文字：用户选中一段字，录音时用方向键选一个预设圆圈（或按住右 Ctrl + 数字键），
按预设的要求用默认角色的模型（DeepSeek）改写后替换选区。说的话不当指令（那是在听写）。

和听写整理是两件事，所以不走角色前缀检测，也不用默认角色的「不改写」提示词。
"""
from __future__ import annotations

import dataclasses
from typing import Optional, Tuple

from .llm_role_config import RoleConfig
from . import logger

ROLE_NAME = '改写'

EDIT_PROMPT = '''你是输入法里的改写助手。用户选中了一段文字，然后用语音说了一句话，你输出替换选中文字的新内容。
- 用户说的是对选中文字的修改要求（改语气、改正式、缩短、扩写、翻译、纠错、换掉某个词、改格式……）：按要求改写选中的文字
- 用户说的是一段要输入的内容，而不是修改要求：直接输出这段内容（整理掉口头禅和口误、补好标点），用它替换选中的文字
- 没提到的部分保持原样，不要顺手改别的；保持原文的语言、换行和格式，除非要求改变它们
- 用户是在就选中的文字提问（「这是什么意思」「这句话对吗」「这个怎么读」），不是要改它：不要改写，输出「答：」加上简短的回答
- 语音识别可能有同音错字，按上下文理解用户的要求
- 只输出替换后的文字本身，不加解释、引号或前缀'''

ANSWER_PREFIX = '答：'          # 结果以它开头 = 是回答，不替换选区，放进剪贴板

# 说话时选了预设：分不分点、怎么分段交给 DeepSeek 看意思判断（以前只认「第一第二」这些词，没说这些词的列举就分不出来）
LAYOUT = ('；用户说了第一第二、首先其次，或列举了几种、几类、几个要求或步骤（两样也算，一句话能说完也要分），就分点：总起句单独一行，每点单独占一行，用「1. 2. 3.」编号，'
          '能概括的写成「小标题：内容」；只说一件事就写一段，不编号；话长按话题分段，段间空一行；不加粗')


def edit_role(default: RoleConfig) -> Optional[RoleConfig]:
    """用默认角色的接口和模型，换上改写用的提示词；默认角色用不了时返回 None"""
    if not default.enabled or (not default.api_key and default.provider not in ('ollama', 'lmstudio')):
        return None
    return dataclasses.replace(
        default, name=ROLE_NAME, system_prompt=EDIT_PROMPT,
        temperature=0.3, max_tokens=max(default.max_tokens, 4096),
        prompt_prefix_selection='选中的文字：\n', prompt_prefix_input='用户说：',
    )


def _end_early(capsule, task_id, text, kind='info'):
    """还没开始改就结束：胶囊已经在处理中（选择条松开时）就收起并提示，否则只提示"""
    if task_id:
        capsule.fail(task_id, text, kind=kind)
    else:
        capsule.notice(text, kind=kind)


async def preset_edit(app, label: str, instruction: str, task_id: str = None, sel=None) -> None:
    """
    按住右 Ctrl + 数字键，或录音中选了预设圆圈：不用说话，按预设要求改写选中的文字（在客户端的事件循环里跑）
    task_id：选了圆圈时胶囊已经进了处理中，沿用它；数字键触发时为 None，读到选区才进处理中
    sel：录音开始时已经读到的选区（选了圆圈时），不用再读
    """
    import time
    import uuid
    from config_client import ClientConfig as Config
    from core.tools.asyncio_to_thread import to_thread
    from core.tools.window_detector import get_active_window_info
    from core.client.capsule import get_capsule, settle
    from core.client.clipboard import paste_text, safe_copy
    from core.client.selection import read_selection

    capsule = get_capsule()
    try:
        if not Config.llm_enabled:
            _end_early(capsule, task_id, '没开大模型，改不了', kind='warn')
            return
        app.learner.stop_watching()          # 接下来输入框的变化是改写造成的，不是在纠错
        name = sel.app if sel else (await to_thread(get_active_window_info)).get('process_name', '') or ''
        sel = sel or await to_thread(read_selection, name)
        if not sel:
            _end_early(capsule, task_id, '先选中要改写的文字')
            return
        if not task_id:
            task_id = f'edit-{uuid.uuid4().hex[:8]}'
            capsule.busy(task_id, f'{label}中…')
        logger.info(f"[改写·{label}] {name} 里选中了 {len(sel.text)} 个字")
        t0 = time.time()
        try:
            result, tokens, _ = await to_thread(run_edit, app.llm, sel.text, instruction)
        except Exception as e:
            logger.warning(f"[改写·{label}] 失败: {e}")
            capsule.fail(task_id, '改写失败，原文没动', kind='warn')
            return
        if not result:
            capsule.fail(task_id, '已取消改写', kind='info')
            return
        result = result[len(ANSWER_PREFIX):].strip() if result.startswith(ANSWER_PREFIX) else result
        if sel.editable:
            await settle(task_id)
            await paste_text(result, restore_clipboard=Config.restore_clip)
            capsule.done(task_id)
        else:
            safe_copy(result)
            capsule.fail(task_id, '这里不能直接改，结果已复制', kind='info')
        app.state.set_output_text(result)
        logger.info(f"[改写·{label}] {sel.text[:40]} → {result[:40]}")
        # 记一笔（只记改写结果和 token，选中的原文不落盘；不算进听写字数）
        app.history.record(ts=t0, dur=0, raw='', out=result, app=name, role=label, kind='edit',
                           asr_t=0, llm_t=round(time.time() - t0, 2), polished=True, audio=None,
                           tok_in=getattr(tokens, 'prompt', 0), tok_out=int(tokens or 0),
                           tok_cache=getattr(tokens, 'cached', 0), **({'model': tokens.model} if getattr(tokens, 'model', '') else {}))
    except Exception as e:
        logger.error(f"[改写·{label}] 出错: {e}", exc_info=True)
        if task_id:
            capsule.fail(task_id, '改写出错', kind='error')     # 别让胶囊一直转着


async def fix_words(app, task_id: str = None, sel=None) -> None:
    """
    「纠错」预设：选中改好的句子，和当初的识别结果对比，找出认错的词记下来（不改选中的字）
    人名、产品名、英文记进 hot.txt；普通词记进 hot-fix.txt（只提醒 DeepSeek，不强制替换）
    """
    import time
    import uuid
    from config_client import ClientConfig as Config
    from core.tools.asyncio_to_thread import to_thread
    from core.tools.window_detector import get_active_window_info
    from core.client.capsule import get_capsule, settle
    from core.client.selection import read_selection

    capsule = get_capsule()
    try:
        if not Config.llm_enabled:
            _end_early(capsule, task_id, '没开大模型，找不了改过的词', kind='warn')
            return
        app.learner.stop_watching()
        name = sel.app if sel else (await to_thread(get_active_window_info)).get('process_name', '') or ''
        sel = sel or await to_thread(read_selection, name)
        if not sel:
            _end_early(capsule, task_id, '先选中改好的句子')
            return
        if not task_id:
            task_id = f'edit-{uuid.uuid4().hex[:8]}'
            capsule.busy(task_id, '找你改过的词…')
        logger.info(f"[纠错] {name} 里选中了 {len(sel.text)} 个字")
        t0, usage = time.time(), {}
        status, saved = await to_thread(app.learner.learn_fix, sel.text, usage)
        words = [new for new, old, where, changed in saved]
        from core.client import live
        live.emit('fixed', status=status, words=words, new=any(c for *_, c in saved))
        if status == 'saved':
            text = '记住了：' + '、'.join(words) if any(c for *_, c in saved) else '这些词之前就记过了'
        else:
            text = {'nothing': '没看出改了哪个词', 'no_source': '没找到这句话的识别记录'}.get(status, '没记成')
        await settle(task_id)
        capsule.done(task_id)
        capsule.notice(text[:24] + ('…' if len(text) > 24 else ''), kind='info', seconds=2.4)
        if usage:
            # 只记 token 和记下的词（选中的句子不落盘）；不算进听写字数
            app.history.record(ts=t0, dur=0, raw='', out='；'.join(f'{n} ← {o}' if o else n for n, o, *_ in saved),
                               app=name, role='纠错', kind='edit', asr_t=0, llm_t=round(time.time() - t0, 2),
                               polished=True, audio=None, tok_in=usage.get('prompt', 0),
                               tok_out=usage.get('output', 0), tok_cache=usage.get('cached', 0))
    except Exception as e:
        logger.error(f"[纠错] 出错: {e}", exc_info=True)
        from core.client import live
        live.emit('fixed', status='error', words=[], new=False)
        if task_id:
            capsule.fail(task_id, '纠错出错', kind='error')


async def dictate_preset(app, u, label: str, instruction: str, hotwords=None):
    """
    说话时选了改写预设：说的话（识别结果）按预设改好再上屏，只调一次 DeepSeek（整理的提示词不肯翻译、不肯改语气，所以用改写的）。
    出错就照常上屏原文，绝不丢掉说的话。返回 LLMResult（role_name = 预设名，记进历史）
    """
    import time
    from core.tools.asyncio_to_thread import to_thread
    from core.client.capsule import get_capsule, settle
    from core.client.output.text_output import TextOutput
    from .llm_handler import LLMResult
    from .llm_output_typing import output_text, enumerated, tidy_list

    capsule = get_capsule()
    t0 = time.time()
    capsule.polishing(u.task_id)
    ask = f'{instruction}。（这段是语音识别出来的话：先去掉口头禅、改口和明显的识别错误，再按这个要求改，要求没涉及的说法尽量用原话{LAYOUT}'
    if enumerated(u.text):          # 明说了「第一第二」的再提醒一句（光靠上面那条，「精简」时常被压成一句话）
        ask += '；用户说话时自己分了点，改完一定分点列出'
    ask += '）'
    result, tokens, gen_time, ok = '', 0, 0.0, True
    try:
        result, tokens, gen_time = await to_thread(run_edit, app.llm, u.text, ask, hotwords)
    except Exception as e:
        logger.warning(f"[说话·{label}] 失败，上屏原文: {e}")
        capsule.notice(f'{label}失败，已输出原文', kind='warn')
        ok = False
    if ok and not result:                               # 按了 Esc
        return LLMResult(result='', role_name=label, processed=False, token_count=0, polish_time=0, input_text=u.text)
    result = result[len(ANSWER_PREFIX):].strip() if result.startswith(ANSWER_PREFIX) else result
    final = TextOutput.strip_punc(tidy_list(result) or u.text)
    await settle(u.task_id)
    await output_text(final, u.paste)
    app.state.set_output_text(final)
    logger.info(f"[说话·{label}] {u.text[:40]} → {final[:40]}")
    return LLMResult(result=final, role_name=label, processed=ok, token_count=tokens if ok else 0,
                     polish_time=time.time() - t0, input_text=u.text, generation_time=gen_time)


def run_edit(handler, selection: str, instruction: str, hotwords=None) -> Tuple[str, int, float]:
    """
    （在线程里调用）改写选中的文字。返回 (新内容, token 数, 生成用时)；按了 Esc 返回空字符串
    出错时抛异常，由调用方提示，选中的文字保持原样
    """
    role = edit_role(handler.default_role)
    if role is None:
        raise RuntimeError('没有可用的大模型（LLM/default.py）')
    handler.monitor.reset()
    messages = handler.message_builder.build_messages(role, instruction, hotwords=hotwords, selection_text=selection)
    text, tokens, gen_time = handler.processor.process(
        role_config=role, messages=messages, callback=None, should_stop_check=handler.monitor.should_stop)
    if handler.monitor.should_stop():
        logger.info("[改写] 已按 Esc 中断")
        return '', 0, 0.0
    return (text or '').strip(), tokens, gen_time

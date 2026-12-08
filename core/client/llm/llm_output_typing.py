"""
LLM Typing 输出模式

直接打字输出，根据 paste 参数或 Config.paste 选择：
- paste=True: 等流式输出完成后一次性粘贴
- paste=False: 实时流式 write，每个字都打出来
"""
import asyncio
import re
import sys

if sys.platform == 'win32':
    import keyboard                 # 流式打字；Mac 上这个库要 root、不可靠，统一等整理完一次粘贴
else:
    keyboard = None

from config_client import ClientConfig as Config
from core.tools.asyncio_to_thread import to_thread
from core.client.output.text_output import TextOutput
from core.client.clipboard import paste_text
from core.client.capsule import get_capsule, settle
from . import logger


async def handle_typing_mode(handler, text: str, paste: bool = None, matched_hotwords=None, role_config=None, content=None,
                             task_id=None, style=None) -> tuple:
    """打字输出模式：role_config 是 LLM/default.py 的配置，content 是要整理的识别结果，style 是这句用的整理风格（None = 默认的）"""
    content = text if content is None else content
    handler.monitor.reset()  # 重置停止标志

    try:
        if paste or keyboard is None:
            return await _process_paste(handler, role_config, content, matched_hotwords, task_id, style)
        else:
            return await _process_streaming(handler, role_config, content, matched_hotwords, style)

    except Exception as e:
        # 只是整理口述内容：任何失败都输出原文，绝不丢掉用户说的话
        logger.warning(f"润色失败，输出原文: {e}")
        get_capsule().notice(_fallback_notice(e), kind='warn')
        result_text = TextOutput.strip_punc(content)
        if result_text:
            await settle(task_id)
        await output_text(result_text, paste)
        return (result_text, 0, 0.0)


# ---------- 分点 ----------
# 分不分点由 DeepSeek 看意思判断（提示词里写了规则）；这里只有：说话时明说了「第一第二」的再提醒一句，和上屏前把排版收拾整齐
# 「第几」后面跟着这些字的是在数次数、天数，不是在分点（第2次、第一天）；「第一个 / 第二种 / 第三条」是分点
_ORDINAL = re.compile(r'第\s*([一二三四五六七八九十]|\d+)(?!\s*[次天年月日号遍名页章节位台场轮届期])')
_ORDINAL_RUN = re.compile(r'第\s*(?:[一二三四五六七八九十]|\d+)(?:\s*[、，,和与及跟]\s*第\s*(?:[一二三四五六七八九十]|\d+))+')   # 「第一、第二、第三」连着念：是在说这几个词，不是在分点
_LONE_ONE = re.compile(r'^(\s*)1[.、．]\s*', re.M)
_ANY_NUM = re.compile(r'^\s*\d+[.、．]', re.M)
_INLINE_NUM = re.compile(r'(?:^|(?<=[：:；;。，,！？!?]))\s*(\d{1,2})[.．、]\s*(?=[^\d\s])')     # 句中的「1. 」「2、」（1.5 倍不算）
_ORD_LINE = re.compile(r'^(\s*)第\s*([一二三四五六七八九十]|\d+)\s*[，,、：:.．]\s*')                  # 行首的「第一，」
_CN_NUM = '一二三四五六七八九十'


def enumerated(text: str) -> bool:
    """说话时明说了分点：说了两个以上不同的「第几」，或者「首先」之后又有「其次 / 再次 / 最后」"""
    t = _ORDINAL_RUN.sub('', text or '')
    if len(set(_ORDINAL.findall(t))) >= 2:
        return True
    i = t.find('首先')
    return i >= 0 and any(w in t[i:] for w in ('其次', '再次', '最后'))


def _split_inline(line: str) -> str:
    """一行里挤着「测试三点：1. 准度；2. 分点；3. 速度。」：拆成一点一行（编号从 1 连着往下数才拆）"""
    hits = list(_INLINE_NUM.finditer(line))
    if len(hits) < 2 or [int(m.group(1)) for m in hits] != list(range(1, len(hits) + 1)):
        return line
    head = line[:hits[0].start()].rstrip()
    items = [line[m.end():(hits[k + 1].start() if k + 1 < len(hits) else len(line))].strip() for k, m in enumerate(hits)]
    short = not any(re.search(r'[。！？!?]', it[:-1]) for it in items)     # 每点都是一句以内：句末的「；」「。」都去掉，几点一致
    items = [it.rstrip('；;，, ' + ('。' if short else '')) for it in items]
    return '\n'.join(([head] if head else []) + [f'{k + 1}. {it}' for k, it in enumerate(items)])


def _ord_lines(text: str) -> str:
    """几行连着以「第一，」「第二，」开头（分了行但没编号）：换成「1.」「2.」"""
    lines = text.split('\n')
    marks = [(k, m) for k, m in ((k, _ORD_LINE.match(l)) for k, l in enumerate(lines)) if m]
    nums = [int(m.group(2)) if m.group(2).isdigit() else _CN_NUM.index(m.group(2)) + 1 for _, m in marks]
    if len(marks) >= 2 and nums == list(range(1, len(marks) + 1)):
        for (k, m), n in zip(marks, nums):
            lines[k] = f'{m.group(1)}{n}. ' + lines[k][m.end():]
    return '\n'.join(lines)


def tidy_list(text: str) -> str:
    """
    上屏前收拾分点：挤在一行的「1. … 2. …」拆开、分了行的「第一，第二，」换成编号、
    只编了一个「1.」的不是分点（模型把一句话也编了号）去掉编号；行尾空格去掉
    """
    if not text:
        return text
    text = _ord_lines('\n'.join(_split_inline(l.rstrip()) for l in text.split('\n')))
    if len(_ANY_NUM.findall(text)) == 1 and _LONE_ONE.search(text):
        text = _LONE_ONE.sub(r'\1', text, count=1)
    return text


def _fallback_notice(error: Exception) -> str:
    """润色失败时胶囊里显示的简短提示"""
    from .llm_exceptions import AuthenticationErrorWrapper, ConnectionErrorWrapper, TimeoutErrorWrapper
    if isinstance(error, AuthenticationErrorWrapper):
        return 'API Key 无效，已输出原文'
    if isinstance(error, ConnectionErrorWrapper):
        return '连不上 DeepSeek，已输出原文'
    if isinstance(error, TimeoutErrorWrapper):
        return '润色超时，已输出原文'
    return '润色失败，已输出原文'


async def _process_paste(handler, role_config, content, matched_hotwords, task_id=None, style=None) -> tuple:
    """处理粘贴模式：获取全文后一次性粘贴"""
    polished_text, token_count, gen_time = await to_thread(
        handler.process, role_config, content, matched_hotwords, None, style
    )
    if handler.monitor.should_stop():
        return ("", 0, 0.0)

    # 只做最小整理：结果比原文长出一大截，多半是模型「回答」了内容，退回原文
    if polished_text and len(polished_text) > len(content) * 1.6 + 12:
        logger.warning(f"润色结果异常变长，退回原文: {polished_text[:60]}")
        polished_text = content

    final_text = TextOutput.strip_punc(tidy_list(polished_text) or content)
    await settle(task_id)                  # 进度走满，再上屏
    await paste_text(final_text, restore_clipboard=Config.restore_clip)
    return (final_text, token_count, gen_time)


async def _process_streaming(handler, role_config, content, matched_hotwords, style=None) -> tuple:
    """处理流式打字模式：边生成边模拟按键打字"""
    chunks = []
    pending_buffer = ""

    def stream_write_chunk(chunk: str):
        nonlocal pending_buffer
        if not chunk: return
        chunks.append(chunk)

        full_current = pending_buffer + chunk
        content_to_write = full_current
        trailing = ""
        
        # 从右向左寻找第一个非 trash 字符
        for i in range(len(full_current) - 1, -1, -1):
            char = full_current[i]
            if char == '\n' or char in Config.trash_punc:
                continue
            else:
                content_to_write = full_current[:i+1]
                trailing = full_current[i+1:]
                break
        else:
            content_to_write = ""
            trailing = full_current

        if content_to_write:
            logger.debug(f"output_text: keyboard.write '{content_to_write}'")
            keyboard.write(content_to_write)
            pending_buffer = trailing
        else:
            pending_buffer = trailing

    # 执行流式处理
    polished_text, token_count, gen_time = await to_thread(
        handler.process, role_config, content, matched_hotwords, stream_write_chunk, style
    )

    # 阻塞，直到正常结束，或用户按下 ESC
    if handler.monitor.should_stop():
        final_text = TextOutput.strip_punc(''.join(chunks) or content)
        return (final_text, 0, 0.0)

    # 如果模型没有任何输出，直接打出原文字
    if not chunks:
        final_text = TextOutput.strip_punc(content)
        logger.debug(f"output_text: keyboard.write '{final_text}' (降级)")
        keyboard.write(final_text)
        return (final_text, 0, 0.0)
    
    # 如果 LLM 只输出标点，会被拦截，就要做补偿输出
    full_output = ''.join(chunks).strip()
    if len(full_output) == 1 and full_output in Config.trash_punc:
        keyboard.write(full_output)
    
    return (TextOutput.strip_punc(polished_text), token_count, gen_time)


async def output_text(text: str, paste: bool = None):
    """输出文本（根据 paste 或 Config.paste 选择方式）"""
    if paste or keyboard is None:
        await paste_text(text, restore_clipboard=Config.restore_clip)
    else:
        logger.debug(f"output_text: keyboard.write '{text}'")
        keyboard.write(text)

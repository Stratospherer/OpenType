# coding: utf-8
"""
识别模型的「上下文」：把 hot.txt 里的词告诉识别模型（Qwen3-ASR / Fun-ASR-Nano 会把它放进提示词）

识别完再按拼音替换（hot.txt 原来的用法）对英文名常常对不上：Type Plus 和 Typeless 拼音差得远。
把常用词告诉模型，它一开始就能认对（实测 4 条专有名词从认对 1 条变成 4 条）。
代价：每段识别多花时间，和上下文长短成正比（约 0.06 秒 / 100 字）；所以词表里没人说的示例词最好删掉。
长句偶尔有一个虚字（于、了、还）不一样——系统提示词换成任何一句中性的话也会这样，不是热词造成的。

只放每行的第一个词（改对的写法）。认错的写法、自定义短语（手机号、邮箱、地址这种「说一句话展开成一段字」的）不放：
它们不是会被说出来的词，放进去反而可能让模型往那边猜。hot-fix.txt 里的普通词也不放（它们只提醒 DeepSeek，不强制）。
"""
from __future__ import annotations

import re

# 说法实测过两种：这种「只在读音对得上时才用」比「可能会提到这些词」多认对一个（千问三 → Qwen3），普通句子一样不乱改
PREFIX = '下面是用户常用的专有名词，只在读音确实对得上时用这些写法，其余照听到的原样转写：'
MAX_WORDS = 80               # 词太多会拖慢识别、也会分散模型的注意力
MAX_WORD_LEN = 24


def _speakable(word: str) -> bool:
    """会被说出来的词（不是手机号、邮箱、长地址这类自定义短语）"""
    if not word or len(word) > MAX_WORD_LEN or '@' in word:
        return False
    if re.fullmatch(r'[\d\s+\-()]+', word):
        return False
    if re.fullmatch(r'[一-鿿]+', word) and len(word) > 8:
        return False                          # 一长串汉字是地址这类短语，不是词
    return True


def context_words(hot_text: str) -> list:
    """hot.txt 的内容 → 要告诉识别模型的词（去重，保持文件里的顺序）"""
    words, seen = [], set()
    for line in hot_text.splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        word = line.split('~~~', 1)[0].split('|', 1)[0].strip()
        if _speakable(word) and word.lower() not in seen:
            seen.add(word.lower())
            words.append(word)
    return words[-MAX_WORDS:]                # 超过上限时留后面的（自动学到的词在文件末尾）


def looks_like_echo(text: str, words) -> bool:
    """
    识别结果是不是模型把上下文里的词表念了一遍（没人说话、只给了上下文时会这样）：
    出现了 3 个以上表里的词，去掉这些词和标点后几乎什么都不剩
    """
    if not text or not words:
        return False
    rest, hits = text, 0
    for w in sorted(words, key=len, reverse=True):          # 长的先去：Claude Code 不会被 Claude 拆开
        if w in rest:
            hits += 1
            rest = rest.replace(w, '')
    return hits >= 3 and len(re.sub(r'[\W_]+', '', rest)) < 4


def build_context(words, extra: str = '') -> str:
    """拼成发给识别引擎的上下文；extra 是 config_client.context 里你自己写的"""
    parts = [extra.strip()] if extra and extra.strip() else []
    if words:
        parts.append(PREFIX + '、'.join(words))
    return '\n'.join(parts)

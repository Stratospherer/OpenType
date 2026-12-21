# coding: utf-8
"""
识别模型把「上下文」里的热词表整张念了出来：怎么从上下文里拆出词、怎么认出这种情况。
客户端整理结果（core/client/hotword/context.py）和识别服务端（core/server/worker/pipeline.py）都用它。

2026-12-20 出过一次：说「GitHub 上找一个叫 Cumora 的产品」，中间「Cumora 的」那一段（3.75 秒）模型输出了整张热词表
（CapsWriter、Qwen3-ASR、…、Harness）。客户端只在整句上检查，整句里还有前面后面的话，没拦住，词表被拼进了结果。
"""
from __future__ import annotations

import re


def words_from_context(context: str) -> list:
    """上下文里会被念出来的词：热词那一行是「说明：词1、词2、…」（core/client/hotword/context.py 的 PREFIX），
    用户自己在 config_client.context 里写的「人名：张三、李四」也一样拆"""
    words = []
    for line in (context or '').splitlines():
        tail = re.split(r'[：:]', line)[-1]
        for w in tail.split('、'):
            w = w.strip()
            if w and w not in words:
                words.append(w)
    return words


def looks_like_echo(text: str, words) -> bool:
    """
    识别结果是不是模型把上下文里的词表念了一遍（没人说话、没听清时偶尔会这样）：
    出现了表里一半以上（至少 3 个）的词，去掉这些词和标点后几乎什么都不剩
    """
    if not text or not words:
        return False
    rest, hits = text, 0
    for w in sorted(words, key=len, reverse=True):          # 长的先去：Claude Code 不会被 Claude 拆开
        if w in rest:
            hits += 1
            rest = rest.replace(w, '')
    return hits >= 3 and hits * 2 >= len(words) and len(re.sub(r'[\W_]+', '', rest)) < 4

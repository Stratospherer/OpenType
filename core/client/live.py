# coding: utf-8
"""
客户端正在发生的事，给新手引导页面看：开始录音、放弃、结束、上屏 / 改写、纠错记下的词，还有麦克风的音量

只在内存里，最近几十件；页面通过后台服务的 /api/live 隔一会儿来取（带令牌）。
说的话本身不放进来：引导页自己的输入框里看得到上屏的字
"""
import math
import threading
import time
from collections import deque

DB_FLOOR, DB_CEIL = -52.0, -16.0       # 和胶囊浮窗一样的音量范围

_lock = threading.Lock()
_events = deque(maxlen=64)
_seq = 0
_level = 0.0


def emit(kind: str, /, **data) -> None:
    """kind 只能按位置传：data 里也叫 kind 的不会撞（撞了会抛错，胶囊提示那边一抛错就断开识别连接）"""
    global _seq
    with _lock:
        _seq += 1
        _events.append({**data, 'seq': _seq, 't': round(time.time(), 3), 'kind': kind})


def push_level(rms: float) -> None:
    """音频线程：一块音频的 RMS → 0~1"""
    global _level
    db = 20 * math.log10(max(rms, 1e-7))
    _level = max(0.0, min(1.0, (db - DB_FLOOR) / (DB_CEIL - DB_FLOOR)))


def since(seq: int):
    """seq 之后的事（页面第一次来取时 seq = -1：只拿现在的序号，不补发以前的）"""
    with _lock:
        if seq < 0:
            return _seq, []
        return _seq, [e for e in _events if e['seq'] > seq]


def level() -> float:
    return _level

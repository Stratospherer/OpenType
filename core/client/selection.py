# coding: utf-8
"""
读当前选中的文字（开始录音时由 session.Sessions 在后台调用；快捷改写、纠错时直接调用）

- 一般的软件（浏览器、Electron 应用、Office…）：用 UI Automation 读选区，不碰键盘和剪贴板
- 企业微信、微信这类读不到输入框的：模拟一次 Ctrl+C，看剪贴板有没有变，读完把剪贴板还原
  （只对白名单里的聊天软件这么做：终端里 Ctrl+C 会打断程序，VS Code 没选中时 Ctrl+C 会复制整行）

选中的字只在内存里，用完即丢。
"""
from __future__ import annotations

import ctypes
import sys
import time
from dataclasses import dataclass

from . import logger

COPY_APPS = ('wxwork.exe', 'weixin.exe', 'wechat.exe', 'dingtalk.exe', 'feishu.exe', 'lark.exe', 'qq.exe',
             'wechat.app', '微信.app', '企业微信.app', 'wecom.app', 'dingtalk.app', '钉钉.app', 'feishu.app', '飞书.app',
             'lark.app', 'qq.app')
MAX_CHARS = 4000            # 选中太多（比如全选了整篇文档）就不当改写，照常听写
COPY_WAIT = 0.35            # 模拟 Ctrl+C 后最多等剪贴板这么久
IS_MAC = sys.platform == 'darwin'


@dataclass
class Selection:
    text: str
    editable: bool          # False：网页正文、聊天记录这种改不了的，结果放进剪贴板
    app: str


def _clipboard_seq():
    if IS_MAC:
        from core.mac.pasteboard import change_count
        return change_count()
    return ctypes.windll.user32.GetClipboardSequenceNumber()


def _copy_selection():
    """模拟 Ctrl+C（Mac 是 ⌘C）取选中的字：剪贴板没变化就是没选中；取完把原来的剪贴板还原"""
    from .clipboard import safe_paste, safe_copy
    before = safe_paste()
    seq = _clipboard_seq()
    if IS_MAC:
        from core.mac.pasteboard import send_cmd
        send_cmd('c')
    else:
        import keyboard
        keyboard.press_and_release('ctrl+c')
    deadline = time.time() + COPY_WAIT
    while time.time() < deadline and _clipboard_seq() == seq:
        time.sleep(0.02)
    if _clipboard_seq() == seq:
        return ''
    time.sleep(0.03)                           # 有的软件分几次写剪贴板
    text = safe_paste()
    try:
        if before:
            safe_copy(before)
        elif not IS_MAC:
            import pyclip
            pyclip.copy('')                    # 原来是空的：放回空的（safe_copy 不写空字符串）
    except Exception as e:
        logger.debug(f"还原剪贴板失败: {e}")
    return text


def _uia_selection():
    """用 UI Automation 读焦点里的选区：(文字, 能不能改)；控件不开放 / 出错返回 None"""
    try:
        from .uia import Uia
        uia = Uia()
        try:
            el = uia.focused()
            if not el:
                return None
            try:
                return el.selection()
            finally:
                el.close()
        finally:
            uia.close()
    except Exception as e:                     # Windows 是 COM 的 OSError；Mac 的辅助功能接口也可能抛别的
        logger.debug(f"读选区失败: {e}")
        return None


def read_selection(app: str):
    """当前焦点里选中的字 → Selection；没选中返回 None"""
    text, editable = '', True
    got = _uia_selection()
    if got is not None:
        text, editable = got
    elif app.lower() in COPY_APPS:
        time.sleep(0.06)                       # 等右 Ctrl 的松开事件先送到软件里
        text = _copy_selection()
    text = (text or '').replace('\r\n', '\n')
    if not text.strip() or len(text) > MAX_CHARS:
        return None
    return Selection(text=text, editable=editable, app=app)

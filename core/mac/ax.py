# coding: utf-8
"""
读输入框文字和选区（macOS 辅助功能接口 AXUIElement）

和 Windows 版 core/client/uia.py 同样的接口（Uia / Element），读选区（selection.py）和
自动学词（learner.py）不用改：
- Uia().focused()        有键盘焦点的控件
- Uia().same(a, b)       是不是同一个控件
- Element.text()         控件里的全部文字（kAXValueAttribute）
- Element.selection()    选中的字和能不能改（kAXSelectedTextAttribute）；控件不开放选区返回 None

Electron 软件（VS Code、飞书、Slack……）默认不开放辅助功能树，第一次碰到时给它设 AXManualAccessibility。
需要「辅助功能」权限。
"""

from __future__ import annotations

import ApplicationServices as AS

TIMEOUT = 0.25  # 单次读控件最多等这么久（卡住的软件不能把我们也卡住）
EDITABLE_ROLES = {"AXTextField", "AXTextArea", "AXComboBox", "AXSearchField"}
_opened = set()  # 已经设过 AXManualAccessibility 的进程


def _attr(el, name):
    """读一个属性；读不到返回 None"""
    try:
        err, v = AS.AXUIElementCopyAttributeValue(el, name, None)
    except Exception:
        return None
    return v if err == 0 else None


def _open_electron(pid: int) -> None:
    if pid in _opened:
        return
    _opened.add(pid)
    try:
        app = AS.AXUIElementCreateApplication(pid)
        AS.AXUIElementSetAttributeValue(app, "AXManualAccessibility", True)
    except Exception:
        pass


class Element:
    def __init__(self, ref):
        self.ptr = ref

    def close(self):
        self.ptr = None

    def role(self) -> str:
        return str(_attr(self.ptr, AS.kAXRoleAttribute) or "")

    def text(self):
        """控件里的全部文字；读不到返回 None"""
        v = _attr(self.ptr, AS.kAXValueAttribute)
        if isinstance(v, str):
            return v
        try:
            return str(v) if v is not None and hasattr(v, "length") else None
        except Exception:
            return None

    def _editable(self) -> bool:
        try:
            err, ok = AS.AXUIElementIsAttributeSettable(
                self.ptr, AS.kAXValueAttribute, None
            )
            if err == 0 and ok:
                return True
        except Exception:
            pass
        return self.role() in EDITABLE_ROLES

    def selection(self):
        """选中的文字：(文字, 能不能改)；没选中 ('', True)；控件不开放选区返回 None"""
        err, names = AS.AXUIElementCopyAttributeNames(self.ptr, None)
        if err != 0 or not names or AS.kAXSelectedTextAttribute not in names:
            return None
        v = _attr(self.ptr, AS.kAXSelectedTextAttribute)
        if v is None:
            return "", True
        return str(v), self._editable()


class Uia:
    def __init__(self):
        self.sys = AS.AXUIElementCreateSystemWide()
        try:
            AS.AXUIElementSetMessagingTimeout(self.sys, TIMEOUT)
        except Exception:
            pass

    def focused(self):
        """有键盘焦点的控件；没有返回 None"""
        app = _attr(self.sys, AS.kAXFocusedApplicationAttribute)
        if app is None:                          # 系统那一层有时答不上来（-25204）：按前台软件的进程号去问它自己
            from core.mac.apps import focused_pid
            pid = focused_pid()
            if not pid:
                return None
            app = AS.AXUIElementCreateApplication(pid)
        try:
            err, pid = AS.AXUIElementGetPid(app, None)
            if err == 0:
                _open_electron(int(pid))
        except Exception:
            pass
        try:
            AS.AXUIElementSetMessagingTimeout(app, TIMEOUT)
        except Exception:
            pass
        el = _attr(app, AS.kAXFocusedUIElementAttribute)
        return Element(el) if el is not None else None

    def same(self, a, b) -> bool:
        try:
            from CoreFoundation import CFEqual

            return bool(CFEqual(a.ptr, b.ptr))
        except Exception:
            return a.ptr == b.ptr

    def find_all(self, root, control_type):
        return []

    def close(self):
        self.sys = None


def trusted(prompt: bool = False) -> bool:
    """有没有「辅助功能」权限；prompt=True 时没有就弹系统的授权提示"""
    try:
        if prompt:
            return bool(
                AS.AXIsProcessTrustedWithOptions({AS.kAXTrustedCheckOptionPrompt: True})
            )
        return bool(AS.AXIsProcessTrusted())
    except Exception:
        return False

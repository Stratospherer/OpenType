# coding: utf-8
"""
全局键盘 / 鼠标钩子（Quartz CGEventTap）

Windows 版用 pynput 的低层钩子，按 vkCode / 消息号判断；Mac 上自己开一个 CGEventTap：
- 把 Mac 的 keycode 换成 Windows 的虚拟键码 + 按键名（和 config 里写的 'alt_r'、'esc' 一样），
  快捷键管理器原来按 vkCode 判断的逻辑（方向键选圆圈、数字键选预设、回车）不用改
- 修饰键（Option / Ctrl / Shift / ⌘）在 Mac 上没有按下 / 松开事件，只有 flagsChanged：按对应那一侧的标志位判断
- 回调里调用 suppress_event() = 拦下这个键（不交给软件）
- 系统嫌回调太慢会把钩子关掉（kCGEventTapDisabledByTimeout），这里收到就马上重新打开

需要「辅助功能」和「输入监控」权限（开发时给终端授权，打包后给 OpenType.app）。
"""

from __future__ import annotations

import logging
import threading
from types import SimpleNamespace

import Quartz

logger = logging.getLogger("client.keytap")

# Windows 键盘 / 鼠标消息号（和 shortcut/key_mapper.py 里的一致）
WM_KEYDOWN, WM_KEYUP = 0x0100, 0x0101
WM_XBUTTONDOWN, WM_XBUTTONUP = 0x020B, 0x020C
XBUTTON1, XBUTTON2 = 0x0001, 0x0002

# Mac keycode → (Windows 虚拟键码, 按键名)
_KEYS = {
    0: (0x41, "a"),
    11: (0x42, "b"),
    8: (0x43, "c"),
    2: (0x44, "d"),
    14: (0x45, "e"),
    3: (0x46, "f"),
    5: (0x47, "g"),
    4: (0x48, "h"),
    34: (0x49, "i"),
    38: (0x4A, "j"),
    40: (0x4B, "k"),
    37: (0x4C, "l"),
    46: (0x4D, "m"),
    45: (0x4E, "n"),
    31: (0x4F, "o"),
    35: (0x50, "p"),
    12: (0x51, "q"),
    15: (0x52, "r"),
    1: (0x53, "s"),
    17: (0x54, "t"),
    32: (0x55, "u"),
    9: (0x56, "v"),
    13: (0x57, "w"),
    7: (0x58, "x"),
    16: (0x59, "y"),
    6: (0x5A, "z"),
    29: (0x30, "0"),
    18: (0x31, "1"),
    19: (0x32, "2"),
    20: (0x33, "3"),
    21: (0x34, "4"),
    23: (0x35, "5"),
    22: (0x36, "6"),
    26: (0x37, "7"),
    28: (0x38, "8"),
    25: (0x39, "9"),
    82: (0x60, "numpad0"),
    83: (0x61, "numpad1"),
    84: (0x62, "numpad2"),
    85: (0x63, "numpad3"),
    86: (0x64, "numpad4"),
    87: (0x65, "numpad5"),
    88: (0x66, "numpad6"),
    89: (0x67, "numpad7"),
    91: (0x68, "numpad8"),
    92: (0x69, "numpad9"),
    67: (0x6A, "numpad_multiply"),
    69: (0x6B, "numpad_add"),
    78: (0x6D, "numpad_subtract"),
    65: (0x6E, "numpad_decimal"),
    75: (0x6F, "numpad_divide"),
    76: (0x0D, "enter"),
    71: (0x0C, "clear"),
    81: (0xBB, "="),
    36: (0x0D, "enter"),
    48: (0x09, "tab"),
    49: (0x20, "space"),
    51: (0x08, "backspace"),
    117: (0x2E, "delete"),
    53: (0x1B, "esc"),
    114: (0x2D, "insert"),
    115: (0x24, "home"),
    119: (0x23, "end"),
    116: (0x21, "page_up"),
    121: (0x22, "page_down"),
    123: (0x25, "left"),
    126: (0x26, "up"),
    124: (0x27, "right"),
    125: (0x28, "down"),
    27: (0xBD, "-"),
    24: (0xBB, "="),
    33: (0xDB, "["),
    30: (0xDD, "]"),
    42: (0xDC, "\\"),
    41: (0xBA, ";"),
    39: (0xDE, "'"),
    43: (0xBC, ","),
    47: (0xBE, "."),
    44: (0xBF, "/"),
    50: (0xC0, "`"),
    122: (0x70, "f1"),
    120: (0x71, "f2"),
    99: (0x72, "f3"),
    118: (0x73, "f4"),
    96: (0x74, "f5"),
    97: (0x75, "f6"),
    98: (0x76, "f7"),
    100: (0x77, "f8"),
    101: (0x78, "f9"),
    109: (0x79, "f10"),
    103: (0x7A, "f11"),
    111: (0x7B, "f12"),
    105: (0x7C, "f13"),
    107: (0x7D, "f14"),
    113: (0x7E, "f15"),
    106: (0x7F, "f16"),
    64: (0x80, "f17"),
    79: (0x81, "f18"),
    80: (0x82, "f19"),
    90: (0x83, "f20"),
}

# 修饰键：keycode → (虚拟键码, 按键名, 这一侧的设备标志位)
_MODS = {
    56: (0xA0, "shift", 0x02),
    60: (0xA1, "shift_r", 0x04),
    59: (0xA2, "ctrl_l", 0x01),
    62: (0xA3, "ctrl_r", 0x2000),
    58: (0xA4, "alt_l", 0x20),
    61: (0xA5, "alt_r", 0x40),
    55: (0x5B, "cmd", 0x08),
    54: (0x5C, "cmd_r", 0x10),
    63: (0xFF, "fn", 0x800000),
}
CAPS_LOCK = 57

# 事件里的修饰键标志（判断「Shift / Ctrl / Option / ⌘ + 回车」）
FLAG_MODS = (
    Quartz.kCGEventFlagMaskShift
    | Quartz.kCGEventFlagMaskControl
    | Quartz.kCGEventFlagMaskAlternate
    | Quartz.kCGEventFlagMaskCommand
)

# 配置里 Windows 的写法 → Mac 上同一个键
ALIASES = {
    "alt_gr": "alt_r",
    "alt": "alt_l",
    "ctrl": "ctrl_l",
    "cmd_l": "cmd",
    "shift_l": "shift",
    "win": "cmd",
    "menu": "cmd_r",
}


def key_of(keycode: int):
    """Mac keycode → (虚拟键码, 按键名)；不认识的给 (0, 'mac_<keycode>')"""
    if keycode in _KEYS:
        return _KEYS[keycode]
    if keycode in _MODS:
        return _MODS[keycode][:2]
    if keycode == CAPS_LOCK:
        return 0x14, "caps_lock"
    return 0, f"mac_{keycode}"


class KeyTap:
    """
    一个 CGEventTap（自己的线程 + CFRunLoop）。

    on_key(msg, data) / on_mouse(msg, data)：和 Windows 版 pynput 的 win32_event_filter 同样的参数
    （data.vkCode / data.name / data.flags；鼠标是 data.mouseData），在回调里调用 suppress_event() 就拦下。
    on_click()：左 / 右键按下（判断「按住修饰键时点了鼠标」）。
    """

    def __init__(self, on_key=None, on_mouse=None, on_click=None):
        self.on_key, self.on_mouse, self.on_click = on_key, on_mouse, on_click
        self._tap = None
        self._loop = None
        self._thread = None
        self._suppress = False
        self._ready = threading.Event()
        self._mods_down = (
            set()
        )  # 正按着的修饰键 keycode（flagsChanged 只给新的标志，自己记谁按着）
        self._stopped = False

    # ---------- 和 pynput.Listener 一样的接口 ----------
    def start(self):
        self._thread = threading.Thread(target=self._run, name="KeyTap", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)

    def is_alive(self):
        return bool(self._thread and self._thread.is_alive())

    def stop(self):
        self._stopped = True
        if self._tap is not None:
            Quartz.CGEventTapEnable(self._tap, False)
        if self._loop is not None:
            Quartz.CFRunLoopStop(self._loop)
        self._tap = None

    def suppress_event(self):
        self._suppress = True

    @property
    def running(self):
        return self._tap is not None

    # ---------- 钩子线程 ----------
    def _run(self):
        mask = (
            Quartz.CGEventMaskBit(Quartz.kCGEventKeyDown)
            | Quartz.CGEventMaskBit(Quartz.kCGEventKeyUp)
            | Quartz.CGEventMaskBit(Quartz.kCGEventFlagsChanged)
        )
        if self.on_mouse or self.on_click:
            mask |= (
                Quartz.CGEventMaskBit(Quartz.kCGEventOtherMouseDown)
                | Quartz.CGEventMaskBit(Quartz.kCGEventOtherMouseUp)
                | Quartz.CGEventMaskBit(Quartz.kCGEventLeftMouseDown)
                | Quartz.CGEventMaskBit(Quartz.kCGEventRightMouseDown)
            )
        def create():
            return Quartz.CGEventTapCreate(
                Quartz.kCGSessionEventTap,
                Quartz.kCGHeadInsertEventTap,
                Quartz.kCGEventTapOptionDefault,
                mask,
                self._callback,
                None,
            )

        tap = create()
        if tap is None:
            # 没有权限：弹系统的授权提示（辅助功能、输入监控），胶囊里说一声；之后每 2 秒试一次，用户一打开开关就能用，不用重启
            logger.error(
                "开不了全局键盘钩子：系统设置 → 隐私与安全性 → 「辅助功能」和「输入监控」里要允许 OpenType"
            )
            self._ready.set()
            request_permissions()
            import time

            while tap is None and not self._stopped:
                time.sleep(2.0)
                tap = create()
            if tap is None:
                return
            logger.info("已经有权限了：全局键盘钩子已打开")
            try:
                from core.client.capsule import get_capsule

                get_capsule().notice("权限已打开，可以说话了", kind="info", seconds=2.5)
            except Exception:
                pass
        self._tap = tap
        src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        self._loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(self._loop, src, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        self._ready.set()
        Quartz.CFRunLoopRun()

    def _callback(self, proxy, etype, event, refcon):
        try:
            if etype in (
                Quartz.kCGEventTapDisabledByTimeout,
                Quartz.kCGEventTapDisabledByUserInput,
            ):
                if self._tap is not None:
                    Quartz.CGEventTapEnable(self._tap, True)  # 被系统关了：马上重新打开
                    logger.warning("全局键盘钩子被系统暂停，已重新打开")
                return event
            self._suppress = False
            if etype in (Quartz.kCGEventLeftMouseDown, Quartz.kCGEventRightMouseDown):
                if self.on_click:
                    self.on_click()
                return event
            if etype in (Quartz.kCGEventOtherMouseDown, Quartz.kCGEventOtherMouseUp):
                return self._mouse(etype, event)
            return self._key(etype, event)
        except Exception as e:  # 钩子里出错也不能把键吞了
            logger.debug(f"键盘钩子回调出错: {e}", exc_info=True)
            return event

    def _key(self, etype, event):
        if not self.on_key:
            return event
        code = Quartz.CGEventGetIntegerValueField(event, Quartz.kCGKeyboardEventKeycode)
        flags = Quartz.CGEventGetFlags(event)
        if etype == Quartz.kCGEventFlagsChanged:
            if code in _MODS:
                vk, name, bit = _MODS[code]
                down = bool(flags & bit)
                if down == (code in self._mods_down):
                    return event  # 标志没变（另一侧的同名键），不算这个键
                (self._mods_down.add if down else self._mods_down.discard)(code)
            elif code == CAPS_LOCK:
                vk, name = (
                    0x14,
                    "caps_lock",
                )  # CapsLock 只在切换时来一次：当成按下 + 松开
                self.on_key(
                    WM_KEYDOWN, SimpleNamespace(vkCode=vk, name=name, flags=flags)
                )
                self._suppress = False
                down = False
            else:
                return event
            msg = WM_KEYDOWN if down else WM_KEYUP
        else:
            vk, name = key_of(code)
            msg = WM_KEYDOWN if etype == Quartz.kCGEventKeyDown else WM_KEYUP
        self.on_key(
            msg,
            SimpleNamespace(
                vkCode=vk,
                name=name,
                flags=flags,
                repeat=bool(
                    Quartz.CGEventGetIntegerValueField(
                        event, Quartz.kCGKeyboardEventAutorepeat
                    )
                ),
            ),
        )
        return None if self._suppress else event

    def _mouse(self, etype, event):
        if not self.on_mouse:
            return event
        button = Quartz.CGEventGetIntegerValueField(
            event, Quartz.kCGMouseEventButtonNumber
        )
        if button not in (3, 4):  # 3 = 后退侧键（x1），4 = 前进侧键（x2）
            return event
        x = XBUTTON1 if button == 3 else XBUTTON2
        msg = WM_XBUTTONDOWN if etype == Quartz.kCGEventOtherMouseDown else WM_XBUTTONUP
        self.on_mouse(msg, SimpleNamespace(mouseData=x << 16))
        return None if self._suppress else event


def modifiers_down() -> bool:
    """现在有没有按着 Shift / Ctrl / Option / ⌘"""
    flags = Quartz.CGEventSourceFlagsState(
        Quartz.kCGEventSourceStateCombinedSessionState
    )
    return bool(flags & FLAG_MODS)


_asked = False


def request_permissions() -> None:
    """（只问一次）弹系统的授权提示：辅助功能（读选区、模拟粘贴）、输入监控（全局快捷键）；胶囊里也提醒一下"""
    global _asked
    if _asked:
        return
    _asked = True
    try:
        from core.mac.ax import trusted

        trusted(prompt=True)
    except Exception:
        pass
    for fn in ("CGRequestListenEventAccess", "CGRequestPostEventAccess"):
        try:
            getattr(Quartz, fn)()
        except Exception:
            pass
    try:
        from core.client.capsule import get_capsule

        get_capsule().notice("请在「系统设置 → 隐私与安全性」里允许 OpenType 使用辅助功能和输入监控", kind="warn", seconds=6)
    except Exception:
        pass

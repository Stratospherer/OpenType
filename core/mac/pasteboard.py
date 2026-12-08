# coding: utf-8
"""
剪贴板（NSPasteboard），接口和 pyclip 一样：copy(text) / paste() -> bytes

pyclip 在 Mac 上是调 pbcopy / pbpaste：每次起一个进程，而且从 OpenType.app 启动时没有 LANG，
中文会按错的编码进出剪贴板。这里直接用 NSPasteboard（线程安全，可在任意线程调用）。
"""

from AppKit import NSPasteboard, NSPasteboardTypeString


def _pb():
    return NSPasteboard.generalPasteboard()


def copy(text) -> None:
    if isinstance(text, bytes):
        text = text.decode("utf-8", errors="replace")
    pb = _pb()
    pb.clearContents()
    pb.setString_forType_(text or "", NSPasteboardTypeString)


def paste() -> bytes:
    s = _pb().stringForType_(NSPasteboardTypeString)
    return (s or "").encode("utf-8")


def change_count() -> int:
    """剪贴板每被写一次加一（相当于 Windows 的 GetClipboardSequenceNumber）"""
    return int(_pb().changeCount())


_KEYCODES = {'v': 9, 'c': 8, 'a': 0, 'x': 7, 'z': 6}


def send_cmd(letter: str) -> None:
    """发一次 ⌘+字母（粘贴 ⌘V、复制 ⌘C）：直接带着 ⌘ 标志发按键，不管用户这时按着什么修饰键，也不受输入法影响"""
    import Quartz
    code = _KEYCODES[letter]
    src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    for down in (True, False):
        ev = Quartz.CGEventCreateKeyboardEvent(src, code, down)
        Quartz.CGEventSetFlags(ev, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, ev)

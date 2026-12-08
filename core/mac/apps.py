# coding: utf-8
"""
Mac 上的「软件」：前台是哪个软件、正开着哪些、装了哪些、叫什么名字、图标

Windows 版按 exe 名（小写，如 weixin.exe）记软件；Mac 上用 .app 包的文件名（小写，如 wechat.app、
google chrome.app）。整理风格的箱子、后台「文字去了哪里」、paste_apps 这类配置都按它匹配。
没有 .app 包的进程（命令行程序）用进程名。
"""

from __future__ import annotations

import os
from pathlib import Path

SELF_IDS = {"opentype.app", "python", "python3", "python3.13"}


def app_id_of(path_or_name: str) -> str:
    """.app 路径 / 进程名 → 记软件用的名字（小写的 .app 文件名）"""
    s = (path_or_name or "").rstrip("/")
    if ".app" in s:
        s = s[
            : s.index(".app") + 4
        ]  # /Applications/Foo.app/Contents/MacOS/foo → Foo.app
    return os.path.basename(s).lower()


def _running(pid: int):
    from AppKit import NSRunningApplication

    return NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)


def _focused_pid() -> int:
    """有键盘焦点的软件的进程号：先问辅助功能接口；它有时答不上来（-25204），再看最前面的普通窗口是谁的"""
    try:
        import ApplicationServices as AS
        sw = AS.AXUIElementCreateSystemWide()
        err, app = AS.AXUIElementCopyAttributeValue(sw, AS.kAXFocusedApplicationAttribute, None)
        if err == 0 and app is not None:
            err, pid = AS.AXUIElementGetPid(app, None)
            if err == 0:
                return int(pid)
    except Exception:
        pass
    try:
        import Quartz
        me = os.getpid()
        wins = Quartz.CGWindowListCopyWindowInfo(Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements,
                                                 Quartz.kCGNullWindowID) or []
        for w in wins:                            # 从前往后排：第一个普通层（0）的窗口
            if w.get('kCGWindowLayer') == 0 and w.get('kCGWindowOwnerPID') != me and w.get('kCGWindowAlpha', 1) > 0:
                return int(w['kCGWindowOwnerPID'])
    except Exception:
        pass
    return 0


focused_pid = _focused_pid


def frontmost() -> dict:
    """前台软件：{'process_name': 'wechat.app', 'app_name': '微信', 'bundle_id', 'pid', 'path', 'title': '', 'class_name': ''}"""
    from AppKit import NSWorkspace

    pid = _focused_pid()
    app = _running(pid) if pid else None
    if app is None:
        app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if app is None:
        return {}
    url = app.bundleURL() or app.executableURL()
    path = url.path() if url is not None else ""
    name = str(app.localizedName() or "")
    return {
        "title": "",
        "class_name": "",
        "process_name": app_id_of(path) if path else name.lower(),
        "app_name": name,
        "bundle_id": str(app.bundleIdentifier() or ""),
        "pid": int(app.processIdentifier()),
        "path": str(path or ""),
    }


def running_apps() -> dict:
    """正开着的、有界面的软件：{名字: .app 路径}"""
    from AppKit import NSWorkspace, NSApplicationActivationPolicyRegular

    out = {}
    for app in NSWorkspace.sharedWorkspace().runningApplications():
        if app.activationPolicy() != NSApplicationActivationPolicyRegular:
            continue  # 菜单栏小工具、后台进程
        url = app.bundleURL()
        if url is None:
            continue
        out[app_id_of(url.path())] = str(url.path())
    return out


def installed_apps() -> dict:
    """装了的软件：/Applications、/Applications/Utilities、/System/Applications、~/Applications → {名字: (.app 路径, 显示名)}"""
    out = {}
    roots = [
        "/Applications",
        "/Applications/Utilities",
        "/System/Applications",
        "/System/Applications/Utilities",
        str(Path.home() / "Applications"),
    ]
    for root in roots:
        try:
            entries = os.listdir(root)
        except OSError:
            continue
        for e in entries:
            if e.lower().endswith(".app"):
                p = os.path.join(root, e)
                out.setdefault(app_id_of(p), (p, display_name(p)))
    return out


def display_name(path: str) -> str:
    """访达里显示的名字（跟着系统语言：WeChat.app 显示「微信」）"""
    try:
        from AppKit import NSFileManager

        name = NSFileManager.defaultManager().displayNameAtPath_(path)
        name = str(name or "")
        return name[:-4] if name.lower().endswith(".app") else name
    except Exception:
        return Path(path).stem


def app_path(app_id: str) -> str:
    """名字 → .app 路径（开着的优先，再找装了的）；找不到返回 ''"""
    p = running_apps().get(app_id)
    if p:
        return p
    hit = installed_apps().get(app_id)
    return hit[0] if hit else ""


def icon(path: str, px: int = 64):
    """软件图标 → PIL Image（RGBA，px×px）；拿不到返回 None"""
    try:
        from AppKit import (
            NSWorkspace,
            NSBitmapImageRep,
            NSGraphicsContext,
            NSImage,
            NSMakeRect,
            NSCompositingOperationCopy,
        )
        from PIL import Image

        img = NSWorkspace.sharedWorkspace().iconForFile_(path)
        if img is None:
            return None
        rep = NSBitmapImageRep.alloc().initWithBitmapDataPlanes_pixelsWide_pixelsHigh_bitsPerSample_samplesPerPixel_hasAlpha_isPlanar_colorSpaceName_bytesPerRow_bitsPerPixel_(
            None, px, px, 8, 4, True, False, "NSDeviceRGBColorSpace", 0, 0
        )
        ctx = NSGraphicsContext.graphicsContextWithBitmapImageRep_(rep)
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.setCurrentContext_(ctx)
        img.drawInRect_fromRect_operation_fraction_(
            NSMakeRect(0, 0, px, px),
            NSMakeRect(0, 0, 0, 0),
            NSCompositingOperationCopy,
            1.0,
        )
        NSGraphicsContext.restoreGraphicsState()
        data = rep.bitmapData()
        raw = (
            bytes(data[: px * px * 4])
            if not isinstance(data, bytes)
            else data[: px * px * 4]
        )
        im = Image.frombytes(
            "RGBa", (px, px), raw, "raw", "RGBa", rep.bytesPerRow()
        ).convert("RGBA")
        return im if im.getbbox() else None
    except Exception:
        return None

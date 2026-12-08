# coding: utf-8
"""
胶囊浮窗的 Mac 后端：和 window.py（Windows 分层窗口）同样的接口

- LayeredWindow：不抢焦点、置顶、所有桌面都在、鼠标穿透的 NSPanel；present() 把渲染线程画好的整帧
  （预乘 alpha 的 BGRA，和 Windows 一样）贴到窗口的图层上
- 坐标：和 Windows 一样用「像素」（全局坐标，左上角是主屏左上角，乘以屏幕的缩放），窗口内部换成 Cocoa 的点
- 毛玻璃：有「录屏」权限时和 Windows 一样截背后的画面、自己画玻璃（capture_screen）；
  没有就不截（不弹权限），胶囊后面放系统的毛玻璃（NSVisualEffectView），PIL 只画雾、高光、描边（glass.BACKDROP）

AppKit 只能在主线程上动：窗口的创建、移动、显示都投到主线程（core.mac.on_main）。
渲染线程只做 PIL 画图和生成 CGImage（线程安全）。
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import Quartz
from AppKit import (
    NSPanel,
    NSView,
    NSColor,
    NSScreen,
    NSEvent,
    NSVisualEffectView,
    NSMakeRect,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
    NSBackingStoreBuffered,
)
from Foundation import NSData

from core.mac import on_main, on_main_sync
from . import glass as G

_LEVEL = 101  # NSPopUpMenuWindowLevel：盖在普通窗口、全屏软件上面
_BEHAVIOR = (
    (1 << 0) | (1 << 4) | (1 << 8) | (1 << 6)
)  # 所有桌面 | 固定不动 | 全屏辅助 | 不进 ⌘` 切换
_windows = []  # 建过的窗口（第一个是胶囊：截背后画面时从它下面截）
_cur = SimpleNamespace(scale=2.0, h0=0.0)
_cs = Quartz.CGColorSpaceCreateWithName(Quartz.kCGColorSpaceSRGB)
_BITMAP = Quartz.kCGImageAlphaPremultipliedFirst | Quartz.kCGBitmapByteOrder32Little


def set_thread_dpi_aware() -> None:
    pass


def can_capture() -> bool:
    """有没有「录屏」权限（没有的话截出来只有桌面壁纸，不能用）"""
    try:
        return bool(Quartz.CGPreflightScreenCaptureAccess())
    except Exception:
        return False


def _screen():
    """胶囊放在哪块屏幕：有键盘焦点的那块（mainScreen），拿不到就是鼠标所在的"""
    scr = NSScreen.mainScreen()
    if scr is None:
        p = NSEvent.mouseLocation()
        for s in NSScreen.screens():
            f = s.frame()
            if (
                f.origin.x <= p.x < f.origin.x + f.size.width
                and f.origin.y <= p.y < f.origin.y + f.size.height
            ):
                return s
        scr = NSScreen.screens()[0]
    return scr


def _work_area():
    scr = _screen()
    s = float(scr.backingScaleFactor() or 2.0)
    h0 = float(NSScreen.screens()[0].frame().size.height)
    vf = scr.visibleFrame()  # 去掉菜单栏和程序坞
    _cur.scale, _cur.h0 = s, h0
    rect = SimpleNamespace(
        left=int(vf.origin.x * s),
        right=int((vf.origin.x + vf.size.width) * s),
        top=int((h0 - vf.origin.y - vf.size.height) * s),
        bottom=int((h0 - vf.origin.y) * s),
    )
    return rect, s


def find_work_area():
    """返回 (工作区, 缩放)：工作区是像素（左上角原点），缩放是屏幕的 backingScaleFactor"""
    got = on_main_sync(_work_area, timeout=2.0)
    if got is None:
        return SimpleNamespace(
            left=0, top=0, right=int(1440 * _cur.scale), bottom=int(900 * _cur.scale)
        ), _cur.scale
    return got


def capture_screen(x, y, width, height):
    """截屏幕上 (x, y, width, height) 像素这一块（不含胶囊和圆圈），返回 BGRX 字节（自上而下）；没有录屏权限返回 None"""
    if not can_capture():
        return None
    s = _cur.scale
    rect = Quartz.CGRectMake(x / s, y / s, width / s, height / s)
    cap = _windows[0] if _windows else None
    if cap is not None and cap.visible and cap.number:
        img = Quartz.CGWindowListCreateImage(
            rect,
            Quartz.kCGWindowListOptionOnScreenBelowWindow,
            cap.number,
            Quartz.kCGWindowImageBestResolution,
        )
    else:
        img = Quartz.CGWindowListCreateImage(
            rect,
            Quartz.kCGWindowListOptionOnScreenOnly,
            Quartz.kCGNullWindowID,
            Quartz.kCGWindowImageBestResolution,
        )
    if img is None:
        return None
    from PIL import Image

    w, h = Quartz.CGImageGetWidth(img), Quartz.CGImageGetHeight(img)
    data = Quartz.CGDataProviderCopyData(Quartz.CGImageGetDataProvider(img))
    shot = Image.frombuffer(
        "RGB", (w, h), bytes(data), "raw", "BGRX", Quartz.CGImageGetBytesPerRow(img), 1
    )
    if (w, h) != (width, height):
        shot = shot.resize((width, height), Image.BILINEAR)
    return shot.tobytes("raw", "BGRX")


def _make_image(bgra: bytes, w: int, h: int):
    provider = Quartz.CGDataProviderCreateWithCFData(
        NSData.dataWithBytes_length_(bgra, len(bgra))
    )
    return Quartz.CGImageCreate(
        w,
        h,
        8,
        32,
        w * 4,
        _cs,
        _BITMAP,
        provider,
        None,
        False,
        Quartz.kCGRenderingIntentDefault,
    )


class LayeredWindow:
    """透明、穿透、置顶、不抢焦点的浮窗，内容由 present() 整帧提交（接口同 Windows 版）"""

    def __init__(self):
        self.width = self.height = self.x = self.y = 0
        self.visible = False
        self.number = 0
        self._lock = threading.Lock()
        self._frame = None  # 最新一帧 (CGImage, 不透明度, 玻璃位置)：主线程来不及画的旧帧直接被盖掉
        self._queued = False
        self._glass = None
        self._shown = False
        self.panel = self.view = self.fx = None
        on_main_sync(self._create, timeout=5.0)
        _windows.append(self)

    # ---------- 主线程 ----------
    def _create(self):
        p = NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 10, 10),
            NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
            NSBackingStoreBuffered,
            False,
        )
        p.setOpaque_(False)
        p.setBackgroundColor_(NSColor.clearColor())
        p.setHasShadow_(False)
        p.setIgnoresMouseEvents_(True)
        p.setLevel_(_LEVEL)
        p.setCollectionBehavior_(_BEHAVIOR)
        p.setHidesOnDeactivate_(False)
        p.setReleasedWhenClosed_(False)
        p.setFloatingPanel_(True)
        p.setBecomesKeyOnlyIfNeeded_(True)
        root = p.contentView()
        root.setWantsLayer_(True)
        fx = NSVisualEffectView.alloc().initWithFrame_(NSMakeRect(0, 0, 1, 1))
        fx.setBlendingMode_(0)  # 透出窗口后面的画面
        fx.setState_(1)  # 一直是激活的样子（我们的程序不在前台）
        fx.setMaterial_(13)  # HUD：深浅色都跟着系统
        fx.setWantsLayer_(True)
        fx.layer().setMasksToBounds_(True)
        fx.setHidden_(True)
        root.addSubview_(fx)
        view = NSView.alloc().initWithFrame_(root.bounds())
        view.setWantsLayer_(True)
        view.setAutoresizingMask_(2 | 16)  # 跟着窗口变大小
        view.layer().setContentsGravity_(Quartz.kCAGravityResize)
        root.addSubview_(view)
        self.panel, self.view, self.fx = p, view, fx
        self.number = int(p.windowNumber())

    def _apply_frame(self):
        s, h0 = _cur.scale, _cur.h0
        w, h = self.width / s, self.height / s
        self.panel.setFrame_display_(
            NSMakeRect(self.x / s, h0 - self.y / s - h, w, h), False
        )
        self.view.layer().setContentsScale_(s)

    def _draw(self):
        with self._lock:
            got, self._frame, self._queued = self._frame, None, False
        if got is None or self.panel is None:
            return
        img, opacity, rect, place = got
        Quartz.CATransaction.begin()
        Quartz.CATransaction.setDisableActions_(
            True
        )  # 不要图层自带的渐变动画：我们一帧一帧地画
        if place:
            self._apply_frame()
        self.view.layer().setContents_(img)
        if rect is not None and G.BACKDROP:
            s = _cur.scale
            gx, gy, gw, gh = rect
            self.fx.setFrame_(
                NSMakeRect(gx / s, (self.height - gy - gh) / s, gw / s, gh / s)
            )
            self.fx.layer().setCornerRadius_(gh / s / 2)
            self.fx.setHidden_(False)
        elif not self.fx.isHidden():
            self.fx.setHidden_(True)
        Quartz.CATransaction.commit()
        self.panel.setAlphaValue_(max(0.0, min(1.0, opacity)))
        if not self._shown:
            self.panel.orderFrontRegardless()
            self._shown = True

    def _hide(self):
        if self.panel is not None:
            self.panel.orderOut_(None)
        self._shown = False

    def _close(self):
        if self.panel is not None:
            self.panel.orderOut_(None)
            self.panel.close()
            self.panel = None

    # ---------- 渲染线程 ----------
    def exclude_from_capture(self) -> bool:
        """能不能在显示时实时截背后的画面：有录屏权限就能（从胶囊窗口下面截，截不到自己）"""
        def hide_from_others():
            if self.panel is not None:
                self.panel.setSharingType_(0)    # NSWindowSharingNone：别人截图 / 录屏时看不到胶囊
        on_main(hide_from_others)                # 窗口只能在主线程上动
        return can_capture()

    def resize(self, x, y, width, height):
        self.x, self.y, self.width, self.height = x, y, width, height
        self._moved = True

    def set_glass(self, rect):
        """这一帧玻璃的位置（像素，窗口内）：系统毛玻璃放在这儿（只在没截背后画面时用）"""
        self._glass = rect

    def present(self, bgra: bytes, opacity: float) -> None:
        img = _make_image(bgra, self.width, self.height)
        with self._lock:
            place = getattr(self, "_moved", False) or (
                self._frame[3] if self._frame else False
            )
            self._moved = False
            self._frame = (img, opacity, self._glass, place)
            if self._queued:
                return
            self._queued = True
        self.visible = True
        on_main(self._draw)

    def hide(self):
        if self.visible:
            self.visible = False
            with self._lock:
                self._frame, self._queued = None, False
            on_main(self._hide)

    def pump(self):
        pass

    def destroy(self):
        self.hide()
        on_main(self._close)
        if self in _windows:
            _windows.remove(self)

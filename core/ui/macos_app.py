# coding: utf-8
"""
Mac 版的「壳」：主线程的 NSApplication、菜单栏图标、后台 / 新手引导窗口

- run(client, coro)：主线程跑 AppKit 的事件循环，客户端的 asyncio 事件循环（coro）放到后台线程；
  asyncio 那边结束（退出）了，AppKit 也跟着退出
- 菜单栏图标：左键点 = 打开后台；右键（或按住 Control 点）= 菜单：后台 / 新手引导 / 退出
- 后台、新手引导：用 WKWebView 开一个原生窗口加载客户端自带的本机服务（不依赖 Chrome / Edge）；
  已经开着就切到前面
"""

from __future__ import annotations

import io
import logging
import os
import threading

import objc
from AppKit import (
    NSApplication,
    NSApp,
    NSStatusBar,
    NSVariableStatusItemLength,
    NSMenu,
    NSMenuItem,
    NSImage,
    NSWindow,
    NSMakeRect,
    NSScreen,
    NSEvent,
    NSApplicationActivationPolicyAccessory,
    NSWindowStyleMaskTitled,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskResizable,
    NSWindowStyleMaskMiniaturizable,
    NSBackingStoreBuffered,
    NSTimer,
)
from Foundation import NSObject, NSURL, NSData, NSURLRequest
from PyObjCTools import AppHelper

from core.mac import on_main

logger = logging.getLogger("client.macos")

_tray = None
_windows = {}  # 标题 → (NSWindow, WKWebView)
_keep = []  # Objective-C 对象的 Python 引用（不留着会被回收）


# ======================================================================
# 菜单栏图标
# ======================================================================
def _template_image():
    """菜单栏用的单色模板图：圆角底板的轮廓 + 录音点 + 光标竖线（和 OpenType 的图标同一个样子），系统按深浅色自动着色"""
    from PIL import Image, ImageDraw

    S = 4
    px = 36  # 18pt @2x
    big = Image.new("RGBA", (px * S, px * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    m, r, lw = 3 * S, 9 * S, int(2.6 * S)
    d.rounded_rectangle(
        [m, m, px * S - m, px * S - m], radius=r, outline=(0, 0, 0, 255), width=lw
    )
    cy = px * S // 2
    d.ellipse([11 * S, cy - 4 * S, 19 * S, cy + 4 * S], fill=(0, 0, 0, 255))  # 录音点
    d.rounded_rectangle(
        [23 * S, cy - 7 * S, 25.6 * S, cy + 7 * S], radius=1.3 * S, fill=(0, 0, 0, 255)
    )  # 光标
    img = big.resize((px, px), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    data = NSData.dataWithBytes_length_(buf.getvalue(), len(buf.getvalue()))
    ns = NSImage.alloc().initWithData_(data)
    ns.setSize_((18, 18))
    ns.setTemplate_(True)
    return ns


class _TrayTarget(NSObject):
    def initWithTray_(self, tray):
        self = objc.super(_TrayTarget, self).init()
        if self is None:
            return None
        self.tray = tray
        return self

    def clicked_(self, sender):
        ev = NSApp.currentEvent()
        right = ev is not None and (
            ev.type() in (3, 4) or (ev.modifierFlags() & (1 << 18))
        )  # 右键 / Control+单击
        if right or not self.tray.left_click:
            self.tray.show_menu()
        else:
            self.tray.run(self.tray.left_click)

    def menuItem_(self, sender):
        cb = self.tray.items.get(int(sender.tag()))
        if cb:
            self.tray.run(cb)


class _Tray:
    def __init__(self, name, options, exit_callback):
        self.name = name
        self.items = {}
        self.left_click = None
        self.exit_callback = exit_callback
        self.options = options or []
        self.item = self.menu = self.target = None

    def run(self, cb):
        threading.Thread(
            target=cb, daemon=True
        ).start()  # 菜单的回调可能要等（导出数据、开窗口），别卡住主线程

    def setup(self):
        bar = NSStatusBar.systemStatusBar()
        self.item = bar.statusItemWithLength_(NSVariableStatusItemLength)
        self.target = _TrayTarget.alloc().initWithTray_(self)
        btn = self.item.button()
        btn.setImage_(_template_image())
        btn.setToolTip_(self.name)
        btn.setTarget_(self.target)
        btn.setAction_("clicked:")
        btn.sendActionOn_((1 << 2) | (1 << 4))  # 左键、右键松开
        self.menu = NSMenu.alloc().init()
        tag = 0
        for opt in self.options:
            label, cb = opt[0], opt[1]
            default = len(opt) > 2 and opt[2]
            tag += 1
            self.items[tag] = cb
            if default:
                self.left_click = cb
            mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                label, "menuItem:", ""
            )
            mi.setTarget_(self.target)
            mi.setTag_(tag)
            self.menu.addItem_(mi)
        self.menu.addItem_(NSMenuItem.separatorItem())
        tag += 1
        self.items[tag] = self._exit
        mi = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "退出", "menuItem:", ""
        )
        mi.setTarget_(self.target)
        mi.setTag_(tag)
        self.menu.addItem_(mi)

    def show_menu(self):
        # 临时把菜单挂到图标上再点一下：位置和样子跟系统其它菜单栏图标一样；关掉后摘下来，左键才还是「打开后台」
        self.item.setMenu_(self.menu)
        self.item.button().performClick_(None)
        self.item.setMenu_(None)

    def _exit(self):
        logger.info("菜单栏：退出")
        if self.exit_callback:
            self.exit_callback()

    def teardown(self):
        if self.item is not None:
            NSStatusBar.systemStatusBar().removeStatusItem_(self.item)
            self.item = None


def setup_tray(name, options, exit_callback):
    """菜单栏图标（可在任意线程调用）。options：[(名字, 回调, 是否是左键点的默认项), …]，最后自动加「退出」"""
    global _tray
    if _tray is not None:
        return
    _tray = _Tray(name, options, exit_callback)
    on_main(_tray.setup)


def stop_tray():
    global _tray
    t, _tray = _tray, None
    if t is not None:
        on_main(t.teardown)


# ======================================================================
# 后台 / 新手引导窗口（WKWebView）
# ======================================================================
class _WinDelegate(NSObject):
    def initWithTitle_(self, title):
        self = objc.super(_WinDelegate, self).init()
        if self is None:
            return None
        self.title = title
        return self

    def windowWillClose_(self, note):
        got = _windows.pop(self.title, None)
        if got:
            try:
                got[1].stopLoading()
            except Exception:
                pass


def _open_window(url, title, w, h, center):
    from WebKit import WKWebView, WKWebViewConfiguration

    got = _windows.get(title)
    NSApp.activateIgnoringOtherApps_(True)
    if got:
        win, view = got
        if win.isMiniaturized():
            win.deminiaturize_(None)
        win.makeKeyAndOrderFront_(None)
        return
    scr = NSScreen.mainScreen() or NSScreen.screens()[0]
    vf = scr.visibleFrame()
    h = min(h, vf.size.height - 40)
    x = vf.origin.x + (vf.size.width - w) / 2
    y = vf.origin.y + (vf.size.height - h) / 2
    style = (
        NSWindowStyleMaskTitled
        | NSWindowStyleMaskClosable
        | NSWindowStyleMaskResizable
        | NSWindowStyleMaskMiniaturizable
    )
    win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        NSMakeRect(x, y, w, h), style, NSBackingStoreBuffered, False
    )
    win.setTitle_(title)
    win.setReleasedWhenClosed_(False)
    win.setMinSize_((420, 360))
    if not center:
        win.setFrameAutosaveName_(title)  # 后台记住上次的大小和位置
    cfg = WKWebViewConfiguration.alloc().init()
    try:
        cfg.preferences().setValue_forKey_(True, "developerExtrasEnabled")
    except Exception:
        pass
    view = WKWebView.alloc().initWithFrame_configuration_(
        win.contentView().bounds(), cfg
    )
    view.setAutoresizingMask_(2 | 16)
    win.setContentView_(view)
    delegate = _WinDelegate.alloc().initWithTitle_(title)
    win.setDelegate_(delegate)
    _keep.append(delegate)
    view.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url)))
    _windows[title] = (win, view)
    win.makeKeyAndOrderFront_(None)


def open_window(
    url: str, title: str, w: int = 810, h: int = 680, center: bool = False
) -> None:
    """（任意线程）用原生窗口打开后台 / 新手引导；同样标题的已经开着就切到前面"""
    on_main(_open_window, url, title, w, h, center)


def focus_window(title: str) -> bool:
    """同样标题的窗口开着 → 切到前面，返回 True"""
    if title not in _windows:
        return False
    on_main(_open_window, "", title, 0, 0, False)
    return True


# ======================================================================
# 事件循环
# ======================================================================
class _Ticker(NSObject):
    def tick_(self, timer):
        pass  # 主线程隔一会儿跑一下 Python：Ctrl+C（SIGINT）的处理函数才有机会执行


def _edit_menu(app):
    """主菜单里放一个「编辑」：WKWebView 里的 ⌘V / ⌘C / ⌘A 靠它的快捷键才生效（后台里粘贴 Key、引导里的框）。
    只有菜单栏图标的程序不显示这个菜单，快捷键照样能用"""
    try:
        main = NSMenu.alloc().init()
        top = NSMenuItem.alloc().init()
        main.addItem_(top)
        edit = NSMenu.alloc().initWithTitle_("编辑")
        for title, sel, key in (
            ("撤销", "undo:", "z"),
            ("重做", "redo:", "Z"),  # 大写 = ⇧⌘Z
            ("剪切", "cut:", "x"),
            ("拷贝", "copy:", "c"),
            ("粘贴", "paste:", "v"),
            ("全选", "selectAll:", "a"),
        ):
            edit.addItemWithTitle_action_keyEquivalent_(title, sel, key)
        top.setSubmenu_(edit)
        app.setMainMenu_(main)
    except Exception as e:
        logger.warning(f"编辑菜单没建成（⌘V 可能粘不进后台的框）: {e}")


class _AppDelegate(NSObject):
    on_reopen = None

    def applicationShouldHandleReopen_hasVisibleWindows_(self, app, visible):
        # 已经开着的时候在访达 / 启动台里再点一次 OpenType：打开后台（和 Windows 上再双击图标一样）
        if self.on_reopen:
            threading.Thread(target=self.on_reopen, daemon=True).start()
        return False


def run(loop, coro, on_exit=None, on_reopen=None):
    """主线程：AppKit 事件循环；后台线程：asyncio 跑 coro。coro 结束（客户端退出）后 AppKit 也退出"""
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)  # 不在程序坞里显示，只有菜单栏图标
    delegate = _AppDelegate.alloc().init()
    delegate.on_reopen = on_reopen
    app.setDelegate_(delegate)
    _keep.append(delegate)
    _edit_menu(app)

    def bg():
        import asyncio

        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(coro)
        except RuntimeError:
            pass  # loop.stop() 让 run_until_complete 提前结束
        except Exception as e:
            logger.error(f"客户端异常退出: {e}", exc_info=True)
        finally:
            if on_exit:
                try:
                    on_exit()
                except Exception:
                    pass
            AppHelper.callAfter(AppHelper.stopEventLoop)

    threading.Thread(target=bg, name="ClientLoop", daemon=True).start()
    ticker = _Ticker.alloc().init()
    _keep.append(ticker)
    NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        0.3, ticker, "tick:", None, True
    )
    AppHelper.runEventLoop(installInterrupt=False)

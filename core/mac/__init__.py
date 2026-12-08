# coding: utf-8
"""
macOS 平台层

Windows 上用 Win32 / UIA 做的事（全局快捷键、胶囊浮窗、菜单栏、读选区、前台软件、应用图标、后台窗口），
在 Mac 上集中放在这里，客户端其它代码按 sys.platform 选用。

AppKit 的界面只能在主线程上动：主线程跑 NSApplication 的事件循环（macos_app.run），
客户端的 asyncio 事件循环在后台线程。别的线程要动界面，用 on_main() 投到主线程。
"""

import sys
import threading

IS_MAC = sys.platform == "darwin"


def on_main(fn, *args, **kwargs) -> None:
    """把 fn 投到主线程执行（不等它执行完）；本来就在主线程就直接执行"""
    if threading.current_thread() is threading.main_thread():
        fn(*args, **kwargs)
        return
    from PyObjCTools import AppHelper

    AppHelper.callAfter(fn, *args, **kwargs)


def on_main_sync(fn, *args, timeout: float = 2.0, **kwargs):
    """把 fn 投到主线程执行并等结果（最多 timeout 秒，超时返回 None）"""
    if threading.current_thread() is threading.main_thread():
        return fn(*args, **kwargs)
    done = threading.Event()
    box = {}

    def run():
        try:
            box["v"] = fn(*args, **kwargs)
        except Exception as e:  # 别让主线程的异常吞掉：带回调用方
            box["e"] = e
        finally:
            done.set()

    from PyObjCTools import AppHelper

    AppHelper.callAfter(run)
    if not done.wait(timeout):
        return None
    if "e" in box:
        raise box["e"]
    return box.get("v")

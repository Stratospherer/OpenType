# coding: utf-8
"""
启动时立刻藏起控制台窗口（语音输入不需要黑窗口，界面是胶囊 + 托盘 + 后台页面）

只在「这个控制台是专门为本程序开的」时才藏（双击图标 / 桌面快捷方式启动）；
从命令行里运行时，控制台还有别的程序在用，不动它。拖文件转录时需要看进度，也不藏。
"""
import ctypes
import os
import sys


def hide_own_console() -> None:
    if sys.platform != 'win32' or any(os.path.exists(a) for a in sys.argv[1:]):
        return
    try:
        k32, u32 = ctypes.WinDLL('kernel32'), ctypes.WinDLL('user32')
        k32.GetConsoleWindow.restype = ctypes.c_void_p
        u32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        hwnd = k32.GetConsoleWindow()
        procs = (ctypes.c_uint32 * 4)()
        if hwnd and k32.GetConsoleProcessList(procs, 4) <= 1:
            u32.ShowWindow(hwnd, 0)     # SW_HIDE
    except Exception:
        pass

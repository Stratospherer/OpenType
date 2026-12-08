# coding: utf-8
"""
后台窗口在任务栏上的图标

Edge 的应用窗口拿网页的 16 像素小图标放大了当任务栏图标，会糊。这里直接给后台窗口设图标：
按任务栏要的大小（100% 缩放 24、125% 30、150% 36……）从 icon.ico 里取正好那一帧。
Edge 刷新页面时会把图标换回去，所以每隔两秒看一眼，被换了就再设一次。退出时把图标还给 Edge。
"""
from __future__ import annotations

import os
import sys
import threading

from . import logger

WM_GETICON, WM_SETICON = 0x7F, 0x80
ICON_SMALL, ICON_BIG = 0, 1


class DashIcon:
    def __init__(self, ico_path: str, title: str):
        self.ico, self.title = ico_path, title
        self._stop = threading.Event()
        self._icons = {}             # 像素 → HICON（同一个尺寸只加载一次）
        self._mine = set()           # 设过图标的窗口
        self.u = None

    def start(self) -> None:
        if sys.platform != 'win32' or not os.path.exists(self.ico):
            return
        import ctypes
        from ctypes import wintypes as wt
        u = ctypes.WinDLL('user32')
        u.FindWindowExW.restype = wt.HWND
        u.FindWindowExW.argtypes = [wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR]
        u.LoadImageW.restype = wt.HANDLE
        u.LoadImageW.argtypes = [wt.HINSTANCE, wt.LPCWSTR, wt.UINT, ctypes.c_int, ctypes.c_int, wt.UINT]
        u.SendMessageTimeoutW.restype = ctypes.c_void_p
        u.SendMessageTimeoutW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, ctypes.c_void_p, wt.UINT, wt.UINT, ctypes.POINTER(ctypes.c_size_t)]
        u.IsWindowVisible.argtypes = [wt.HWND]
        u.IsWindow.argtypes = [wt.HWND]
        u.GetDpiForWindow.argtypes = [wt.HWND]
        self.u, self.ct = u, ctypes
        threading.Thread(target=self._loop, name='DashIcon', daemon=True).start()

    def stop(self) -> None:
        """退出：图标还给 Edge（我们的图标跟着这个进程一起没了，留着的话任务栏上会是空的）"""
        self._stop.set()
        if self.u:
            for hwnd in list(self._mine):
                if self.u.IsWindow(hwnd):
                    self._send(hwnd, WM_SETICON, ICON_BIG, None)
                    self._send(hwnd, WM_SETICON, ICON_SMALL, None)

    def _send(self, hwnd, msg, wp, lp):
        out = self.ct.c_size_t(0)
        ok = self.u.SendMessageTimeoutW(hwnd, msg, wp, lp, 0x2, 300, self.ct.byref(out))   # SMTO_ABORTIFHUNG
        return out.value if ok else None

    def _icon(self, px: int):
        if px not in self._icons:
            self._icons[px] = self.u.LoadImageW(None, self.ico, 1, px, px, 0x10)   # IMAGE_ICON, LR_LOADFROMFILE
        return self._icons[px]

    def _windows(self):
        hwnd = None
        while True:
            hwnd = self.u.FindWindowExW(None, hwnd, 'Chrome_WidgetWin_1', self.title)
            if not hwnd:
                return
            if self.u.IsWindowVisible(hwnd):
                yield hwnd

    def _tick(self) -> None:
        seen = set()
        for hwnd in self._windows():
            seen.add(hwnd)
            scale = (self.u.GetDpiForWindow(hwnd) or 96) / 96
            big, small = self._icon(round(24 * scale)), self._icon(round(16 * scale))
            if not big:
                continue
            if self._send(hwnd, WM_GETICON, ICON_BIG, None) != big:
                self._send(hwnd, WM_SETICON, ICON_BIG, big)
                self._send(hwnd, WM_SETICON, ICON_SMALL, small)
                if hwnd not in self._mine:
                    logger.debug(f'后台窗口任务栏图标：用 icon.ico 里 {round(24 * scale)}px 的那帧')
        self._mine = {h for h in self._mine | seen if self.u.IsWindow(h)}

    def _loop(self) -> None:
        while True:
            try:
                self._tick()
            except Exception as e:
                logger.debug(f'设后台窗口图标失败: {e}')
            if self._stop.wait(2):
                return

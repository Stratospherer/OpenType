# coding: utf-8
"""
分层窗口（UpdateLayeredWindow）：逐像素透明、鼠标穿透、置顶、不抢焦点

以及屏幕截取、DPI、工作区查询等工具函数。
"""
import ctypes
from ctypes import wintypes as wt

from . import win32 as w

CLASS_NAME = 'CapsWriterCapsule'

# 直接用 DefWindowProcW 的原生地址作窗口过程，消息处理不经过 Python
_WNDPROC = w.WNDPROC(ctypes.cast(w.DefWindowProcW, ctypes.c_void_p).value)


def set_thread_dpi_aware() -> None:
    """当前线程按每显示器 DPI 感知：坐标、尺寸都是物理像素，高分屏不发糊"""
    try:
        func = w.user32.SetThreadDpiAwarenessContext
        func.restype = ctypes.c_void_p
        func.argtypes = [ctypes.c_void_p]
        func(ctypes.c_void_p(-4))  # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
    except Exception:
        pass  # Win10 1703 之前没有这个 API，沿用进程级 DPI 设置


def _monitor_scale(hmonitor) -> float:
    try:
        func = ctypes.WinDLL('shcore').GetDpiForMonitor
        func.argtypes = [wt.HMONITOR, ctypes.c_int, ctypes.POINTER(wt.UINT), ctypes.POINTER(wt.UINT)]
        func.restype = ctypes.c_long
        x, y = wt.UINT(), wt.UINT()
        if func(hmonitor, 0, ctypes.byref(x), ctypes.byref(y)) == 0:
            return x.value / 96
    except Exception:
        pass
    return 1.0


def find_work_area():
    """返回 (工作区 RECT, DPI 缩放)：优先前台窗口所在的屏幕，否则鼠标所在的屏幕"""
    hwnd = w.GetForegroundWindow()
    if hwnd:
        mon = w.MonitorFromWindow(hwnd, w.MONITOR_DEFAULTTONEAREST)
    else:
        pt = wt.POINT()
        w.GetCursorPos(ctypes.byref(pt))
        mon = w.MonitorFromPoint(pt, w.MONITOR_DEFAULTTONEAREST)
    info = w.MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    w.GetMonitorInfoW(mon, ctypes.byref(info))
    return info.rcWork, _monitor_scale(mon)


def _bitmap_info(width, height):
    bmi = w.BITMAPINFO()
    h = bmi.bmiHeader
    h.biSize = ctypes.sizeof(w.BITMAPINFOHEADER)
    h.biWidth, h.biHeight = width, -height   # 负高度：自上而下
    h.biPlanes, h.biBitCount, h.biCompression = 1, 32, 0
    return bmi


def capture_screen(x, y, width, height):
    """截取屏幕区域，返回 BGRX 字节（自上而下）；失败返回 None"""
    hdc_screen = w.GetDC(None)
    hdc_mem = w.CreateCompatibleDC(hdc_screen)
    bits = ctypes.c_void_p()
    hbmp = w.CreateDIBSection(hdc_screen, ctypes.byref(_bitmap_info(width, height)),
                              w.DIB_RGB_COLORS, ctypes.byref(bits), None, 0)
    try:
        if not hbmp or not bits.value:
            return None
        old = w.SelectObject(hdc_mem, hbmp)
        # 注意：DWM 下截图会包含可见的分层窗口；胶囊设了 exclude_from_capture 才能在显示时截
        ok = w.BitBlt(hdc_mem, 0, 0, width, height, hdc_screen, x, y, w.SRCCOPY)
        w.GdiFlush()
        data = ctypes.string_at(bits.value, width * height * 4) if ok else None
        w.SelectObject(hdc_mem, old)
        return data
    finally:
        if hbmp:
            w.DeleteObject(hbmp)
        w.DeleteDC(hdc_mem)
        w.ReleaseDC(None, hdc_screen)


class LayeredWindow:
    """透明、穿透、置顶、不抢焦点的分层窗口，内容由 present() 整帧提交"""

    def __init__(self):
        self.hinst = w.GetModuleHandleW(None)
        wc = w.WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(wc)
        wc.lpfnWndProc = _WNDPROC
        wc.hInstance = self.hinst
        wc.lpszClassName = CLASS_NAME
        if not w.RegisterClassExW(ctypes.byref(wc)):
            if ctypes.get_last_error() != w.ERROR_CLASS_ALREADY_EXISTS:
                raise ctypes.WinError(ctypes.get_last_error())
        ex = w.WS_EX_LAYERED | w.WS_EX_TRANSPARENT | w.WS_EX_TOPMOST | w.WS_EX_TOOLWINDOW | w.WS_EX_NOACTIVATE
        self.hwnd = w.CreateWindowExW(ex, CLASS_NAME, 'CapsWriter Capsule', w.WS_POPUP,
                                      0, 0, 1, 1, None, None, self.hinst, None)
        if not self.hwnd:
            raise ctypes.WinError(ctypes.get_last_error())
        self.hdc_mem = w.CreateCompatibleDC(None)
        self.hbmp = self._old_bmp = None
        self.bits = ctypes.c_void_p()
        self.width = self.height = self.x = self.y = 0
        self.visible = False

    def exclude_from_capture(self) -> bool:
        """让截图 / 录屏看不到本窗口，这样才能实时截取背后的画面做玻璃（旧系统不支持则返回 False）"""
        return bool(w.SetWindowDisplayAffinity(self.hwnd, w.WDA_EXCLUDEFROMCAPTURE))

    def resize(self, x, y, width, height):
        self.x, self.y = x, y
        if self.hbmp and (width, height) == (self.width, self.height):
            return
        self._free_bitmap()
        self.hbmp = w.CreateDIBSection(self.hdc_mem, ctypes.byref(_bitmap_info(width, height)),
                                       w.DIB_RGB_COLORS, ctypes.byref(self.bits), None, 0)
        if not self.hbmp:
            raise ctypes.WinError(ctypes.get_last_error())
        self._old_bmp = w.SelectObject(self.hdc_mem, self.hbmp)
        self.width, self.height = width, height

    def present(self, bgra: bytes, opacity: float) -> None:
        """提交一帧（预乘 alpha 的 BGRA），opacity 为整体不透明度 0~1"""
        ctypes.memmove(self.bits, bgra, len(bgra))
        blend = w.BLENDFUNCTION(w.AC_SRC_OVER, 0, max(0, min(255, int(opacity * 255))), w.AC_SRC_ALPHA)
        w.UpdateLayeredWindow(self.hwnd, None, ctypes.byref(wt.POINT(self.x, self.y)),
                              ctypes.byref(wt.SIZE(self.width, self.height)), self.hdc_mem,
                              ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), w.ULW_ALPHA)
        if not self.visible:
            w.ShowWindow(self.hwnd, w.SW_SHOWNOACTIVATE)
            w.SetWindowPos(self.hwnd, w.HWND_TOPMOST, 0, 0, 0, 0,
                           w.SWP_NOMOVE | w.SWP_NOSIZE | w.SWP_NOACTIVATE)
            self.visible = True

    def hide(self):
        if self.visible:
            w.ShowWindow(self.hwnd, w.SW_HIDE)
            self.visible = False

    def pump(self):
        """处理本线程的窗口消息（分层窗口无需重绘，只保持消息队列通畅）"""
        msg = wt.MSG()
        while w.PeekMessageW(ctypes.byref(msg), None, 0, 0, w.PM_REMOVE):
            w.TranslateMessage(ctypes.byref(msg))
            w.DispatchMessageW(ctypes.byref(msg))

    def _free_bitmap(self):
        if self.hbmp:
            w.SelectObject(self.hdc_mem, self._old_bmp)
            w.DeleteObject(self.hbmp)
            self.hbmp = None

    def destroy(self):
        self.hide()
        self._free_bitmap()
        if self.hdc_mem:
            w.DeleteDC(self.hdc_mem)
            self.hdc_mem = None
        if self.hwnd:
            w.DestroyWindow(self.hwnd)
            self.hwnd = None

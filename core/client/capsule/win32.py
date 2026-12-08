# coding: utf-8
"""
胶囊浮窗用到的 Win32 API（ctypes 声明）

使用独立的 WinDLL 实例，避免给全局 ctypes.windll 设置 argtypes 影响其它模块。
"""
import ctypes
from ctypes import wintypes as wt

user32 = ctypes.WinDLL('user32', use_last_error=True)
gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

# 窗口样式
WS_POPUP = 0x80000000
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020   # 鼠标穿透
WS_EX_TOPMOST = 0x00000008
WS_EX_TOOLWINDOW = 0x00000080    # 不进任务栏、不进 Alt+Tab
WS_EX_NOACTIVATE = 0x08000000    # 永不抢焦点
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
HWND_TOPMOST = wt.HWND(-1)
ULW_ALPHA = 0x00000002
AC_SRC_OVER, AC_SRC_ALPHA = 0x00, 0x01
SRCCOPY = 0x00CC0020
DIB_RGB_COLORS = 0
MONITOR_DEFAULTTONEAREST = 2
PM_REMOVE = 0x0001
ERROR_CLASS_ALREADY_EXISTS = 1410


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ('cbSize', wt.UINT), ('style', wt.UINT), ('lpfnWndProc', WNDPROC),
        ('cbClsExtra', ctypes.c_int), ('cbWndExtra', ctypes.c_int),
        ('hInstance', wt.HINSTANCE), ('hIcon', wt.HICON), ('hCursor', wt.HANDLE),
        ('hbrBackground', wt.HBRUSH), ('lpszMenuName', wt.LPCWSTR),
        ('lpszClassName', wt.LPCWSTR), ('hIconSm', wt.HICON),
    ]


class BLENDFUNCTION(ctypes.Structure):
    _fields_ = [('BlendOp', ctypes.c_ubyte), ('BlendFlags', ctypes.c_ubyte),
                ('SourceConstantAlpha', ctypes.c_ubyte), ('AlphaFormat', ctypes.c_ubyte)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG),
        ('biPlanes', wt.WORD), ('biBitCount', wt.WORD), ('biCompression', wt.DWORD),
        ('biSizeImage', wt.DWORD), ('biXPelsPerMeter', wt.LONG), ('biYPelsPerMeter', wt.LONG),
        ('biClrUsed', wt.DWORD), ('biClrImportant', wt.DWORD),
    ]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', wt.DWORD * 3)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [('cbSize', wt.DWORD), ('rcMonitor', wt.RECT), ('rcWork', wt.RECT), ('dwFlags', wt.DWORD)]


def _proto(dll, name, restype, *argtypes):
    func = getattr(dll, name)
    func.restype = restype
    func.argtypes = argtypes
    return func


DefWindowProcW = _proto(user32, 'DefWindowProcW', LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
RegisterClassExW = _proto(user32, 'RegisterClassExW', wt.ATOM, ctypes.POINTER(WNDCLASSEXW))
CreateWindowExW = _proto(user32, 'CreateWindowExW', wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
                         ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                         wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
DestroyWindow = _proto(user32, 'DestroyWindow', wt.BOOL, wt.HWND)
ShowWindow = _proto(user32, 'ShowWindow', wt.BOOL, wt.HWND, ctypes.c_int)
SetWindowPos = _proto(user32, 'SetWindowPos', wt.BOOL, wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int,
                      ctypes.c_int, ctypes.c_int, wt.UINT)
UpdateLayeredWindow = _proto(user32, 'UpdateLayeredWindow', wt.BOOL, wt.HWND, wt.HDC,
                             ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
                             ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD)
PeekMessageW = _proto(user32, 'PeekMessageW', wt.BOOL, ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT, wt.UINT)
TranslateMessage = _proto(user32, 'TranslateMessage', wt.BOOL, ctypes.POINTER(wt.MSG))
DispatchMessageW = _proto(user32, 'DispatchMessageW', LRESULT, ctypes.POINTER(wt.MSG))
GetDC = _proto(user32, 'GetDC', wt.HDC, wt.HWND)
ReleaseDC = _proto(user32, 'ReleaseDC', ctypes.c_int, wt.HWND, wt.HDC)
GetForegroundWindow = _proto(user32, 'GetForegroundWindow', wt.HWND)
GetCursorPos = _proto(user32, 'GetCursorPos', wt.BOOL, ctypes.POINTER(wt.POINT))
MonitorFromWindow = _proto(user32, 'MonitorFromWindow', wt.HMONITOR, wt.HWND, wt.DWORD)
MonitorFromPoint = _proto(user32, 'MonitorFromPoint', wt.HMONITOR, wt.POINT, wt.DWORD)
GetMonitorInfoW = _proto(user32, 'GetMonitorInfoW', wt.BOOL, wt.HMONITOR, ctypes.POINTER(MONITORINFO))
SetWindowDisplayAffinity = _proto(user32, 'SetWindowDisplayAffinity', wt.BOOL, wt.HWND, wt.DWORD)
WDA_EXCLUDEFROMCAPTURE = 0x00000011   # Win10 2004+：截图、录屏都看不到这个窗口

CreateCompatibleDC = _proto(gdi32, 'CreateCompatibleDC', wt.HDC, wt.HDC)
DeleteDC = _proto(gdi32, 'DeleteDC', wt.BOOL, wt.HDC)
SelectObject = _proto(gdi32, 'SelectObject', wt.HGDIOBJ, wt.HDC, wt.HGDIOBJ)
DeleteObject = _proto(gdi32, 'DeleteObject', wt.BOOL, wt.HGDIOBJ)
CreateDIBSection = _proto(gdi32, 'CreateDIBSection', wt.HBITMAP, wt.HDC, ctypes.POINTER(BITMAPINFO), wt.UINT,
                          ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD)
BitBlt = _proto(gdi32, 'BitBlt', wt.BOOL, wt.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wt.HDC, ctypes.c_int, ctypes.c_int, wt.DWORD)
GdiFlush = _proto(gdi32, 'GdiFlush', wt.BOOL)
GetModuleHandleW = _proto(kernel32, 'GetModuleHandleW', wt.HMODULE, wt.LPCWSTR)

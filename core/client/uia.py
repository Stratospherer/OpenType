# coding: utf-8
"""
读取输入框文字（Windows UI Automation，读屏软件用的同一套接口）

用 ctypes 直接调 COM 虚函数表，不依赖 comtypes / pywinauto。
UIA 对象只能在创建它的线程里用：每个线程各建一个 Uia()。
"""
import sys

_WIN = sys.platform == 'win32'      # Mac：同样的 Uia / Element 接口用辅助功能接口（AXUIElement）实现，在文件最后换掉

import ctypes
from ctypes import wintypes as wt

if _WIN:
    _ole = ctypes.WinDLL('ole32')
    _oleaut = ctypes.WinDLL('oleaut32')
    _ole.CoInitializeEx.argtypes = [ctypes.c_void_p, wt.DWORD]
    _ole.CoCreateInstance.argtypes = [ctypes.c_void_p, ctypes.c_void_p, wt.DWORD, ctypes.c_void_p, ctypes.c_void_p]
    _oleaut.SysStringLen.argtypes = [ctypes.c_void_p]
    _oleaut.SysStringLen.restype = wt.UINT
    _oleaut.SysFreeString.argtypes = [ctypes.c_void_p]
    _oleaut.VariantClear.argtypes = [ctypes.c_void_p]


class GUID(ctypes.Structure):
    _fields_ = [('a', wt.DWORD), ('b', wt.WORD), ('c', wt.WORD), ('d', ctypes.c_ubyte * 8)]

    def __init__(self, s):
        import uuid
        u = uuid.UUID(s)
        super().__init__(u.time_low, u.time_mid, u.time_hi_version, (ctypes.c_ubyte * 8)(*u.bytes[8:]))


class VARIANT(ctypes.Structure):
    _fields_ = [('vt', wt.USHORT), ('r1', wt.WORD), ('r2', wt.WORD), ('r3', wt.WORD),
                ('val', ctypes.c_uint64), ('val2', ctypes.c_uint64)]


CLSID_CUIAutomation = GUID('ff48dba4-60ef-4201-aa87-54103eef594e')
IID_IUIAutomation = GUID('30cbe57d-d9d0-452a-ab13-7ac5ac4825ee')
VT_I4, VT_BSTR, VT_BOOL = 3, 8, 11
UIA_ControlTypePropertyId, UIA_NamePropertyId, UIA_ClassNamePropertyId = 30003, 30005, 30012
UIA_ProcessIdPropertyId, UIA_FrameworkIdPropertyId = 30002, 30024
UIA_ValueValuePropertyId, UIA_ValueIsReadOnlyPropertyId = 30045, 30046
UIA_IsValuePatternAvailablePropertyId, UIA_IsTextPatternAvailablePropertyId = 30043, 30040
UIA_TextPatternId = 10014
UIA_IsReadOnlyAttributeId = 40015
EDIT, DOCUMENT = 50004, 50030


def _range_text(rng):
    """ITextRange → (文字, 是否只读：True / False / None 不知道)"""
    s = ctypes.c_void_p()
    _call(rng, 12, -1, ctypes.byref(s), argtypes=(ctypes.c_int, ctypes.c_void_p))         # GetText
    text = _bstr(s.value)
    v = VARIANT()
    try:
        _call(rng, 9, UIA_IsReadOnlyAttributeId, ctypes.byref(v), argtypes=(ctypes.c_int, ctypes.c_void_p))  # GetAttributeValue
        readonly = ((v.val & 0xFFFF) != 0) if v.vt == VT_BOOL else None    # 不支持 / 混合时不是布尔
    except OSError:
        readonly = None
    finally:
        _oleaut.VariantClear(ctypes.byref(v))
    return text, readonly


def _call(ptr, index, *args, argtypes=()):
    """调用 COM 接口第 index 个虚函数，失败抛 OSError"""
    vtbl = ctypes.cast(ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    fn = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *argtypes)(vtbl[index])
    return fn(ptr, *args)


def _release(ptr):
    if ptr:
        _call(ptr, 2)


def _bstr(p):
    if not p:
        return ''
    try:
        return ctypes.wstring_at(p, _oleaut.SysStringLen(p))
    finally:
        _oleaut.SysFreeString(p)


class Element:
    """IUIAutomationElement 的薄封装（用完 close）"""

    def __init__(self, ptr):
        self.ptr = ptr

    def close(self):
        _release(self.ptr)
        self.ptr = None

    def prop(self, pid):
        v = VARIANT()
        _call(self.ptr, 10, pid, ctypes.byref(v), argtypes=(ctypes.c_int, ctypes.c_void_p))  # GetCurrentPropertyValue
        try:
            if v.vt == VT_BSTR:
                return ctypes.wstring_at(v.val, _oleaut.SysStringLen(v.val)) if v.val else ''
            if v.vt == VT_I4:
                return ctypes.c_int32(v.val & 0xFFFFFFFF).value
            if v.vt == VT_BOOL:
                return (v.val & 0xFFFF) != 0
            return None
        finally:
            _oleaut.VariantClear(ctypes.byref(v))

    def info(self):
        p = self.prop
        return {'type': p(UIA_ControlTypePropertyId), 'class': p(UIA_ClassNamePropertyId), 'framework': p(UIA_FrameworkIdPropertyId),
                'pid': p(UIA_ProcessIdPropertyId), 'value': bool(p(UIA_IsValuePatternAvailablePropertyId)),
                'textpattern': bool(p(UIA_IsTextPatternAvailablePropertyId))}

    def text(self):
        """读出控件里的全部文字：优先 ValuePattern，其次 TextPattern；读不到返回 None"""
        if self.prop(UIA_IsValuePatternAvailablePropertyId):
            v = self.prop(UIA_ValueValuePropertyId)
            if v:
                return v
        if self.prop(UIA_IsTextPatternAvailablePropertyId):
            pat = ctypes.c_void_p()
            _call(self.ptr, 16, UIA_TextPatternId, ctypes.byref(pat), argtypes=(ctypes.c_int, ctypes.c_void_p))  # GetCurrentPattern
            if pat.value:
                try:
                    rng = ctypes.c_void_p()
                    _call(pat.value, 7, ctypes.byref(rng), argtypes=(ctypes.c_void_p,))           # ITextPattern.get_DocumentRange
                    try:
                        s = ctypes.c_void_p()
                        _call(rng.value, 12, -1, ctypes.byref(s), argtypes=(ctypes.c_int, ctypes.c_void_p))  # ITextRange.GetText
                        return _bstr(s.value)
                    finally:
                        _release(rng.value)
                finally:
                    _release(pat.value)
        return None

    def selection(self):
        """
        选中的文字：返回 (文字, 能不能改)；没选中返回 ('', True)
        控件不开放 TextPattern（读不到选区）返回 None
        """
        if not self.prop(UIA_IsTextPatternAvailablePropertyId):
            return None
        pat = ctypes.c_void_p()
        _call(self.ptr, 16, UIA_TextPatternId, ctypes.byref(pat), argtypes=(ctypes.c_int, ctypes.c_void_p))  # GetCurrentPattern
        if not pat.value:
            return None
        try:
            arr = ctypes.c_void_p()
            _call(pat.value, 5, ctypes.byref(arr), argtypes=(ctypes.c_void_p,))                  # ITextPattern.GetSelection
            if not arr.value:
                return '', True
            try:
                n = ctypes.c_int()
                _call(arr.value, 3, ctypes.byref(n), argtypes=(ctypes.c_void_p,))               # get_Length
                parts, readonly = [], None
                for i in range(n.value):
                    rng = ctypes.c_void_p()
                    _call(arr.value, 4, i, ctypes.byref(rng), argtypes=(ctypes.c_int, ctypes.c_void_p))  # GetElement
                    if not rng.value:
                        continue
                    try:
                        text, ro = _range_text(rng.value)
                    finally:
                        _release(rng.value)
                    parts.append(text)
                    readonly = readonly or ro
            finally:
                _release(arr.value)
        finally:
            _release(pat.value)
        text = ''.join(parts)
        # 以选区自己的「只读」属性为准（网页正文、聊天记录是只读）；它说不清时，才看控件的 ValuePattern
        # （没有 ValuePattern 的控件，ValueIsReadOnly 默认就是 True，网页里的富文本编辑框会被误判）
        if readonly is None and self.prop(UIA_IsValuePatternAvailablePropertyId):
            readonly = self.prop(UIA_ValueIsReadOnlyPropertyId) is True
        return text, not readonly


class Uia:
    def __init__(self):
        _ole.CoInitializeEx(None, 0x0)          # COINIT_MULTITHREADED
        self.ptr = ctypes.c_void_p()
        hr = _ole.CoCreateInstance(ctypes.byref(CLSID_CUIAutomation), None, 1, ctypes.byref(IID_IUIAutomation), ctypes.byref(self.ptr))
        if hr != 0 or not self.ptr.value:
            raise OSError(f'创建 UI Automation 失败: {hr & 0xFFFFFFFF:#x}')

    def focused(self):
        """当前有键盘焦点的控件；没有返回 None"""
        el = ctypes.c_void_p()
        _call(self.ptr, 8, ctypes.byref(el), argtypes=(ctypes.c_void_p,))                        # GetFocusedElement
        return Element(el.value) if el.value else None

    def from_hwnd(self, hwnd):
        el = ctypes.c_void_p()
        _call(self.ptr, 6, ctypes.c_void_p(hwnd), ctypes.byref(el), argtypes=(ctypes.c_void_p, ctypes.c_void_p))  # ElementFromHandle
        return Element(el.value) if el.value else None

    def same(self, a, b):
        same = wt.BOOL()
        _call(self.ptr, 3, a.ptr, b.ptr, ctypes.byref(same), argtypes=(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p))  # CompareElements
        return bool(same.value)

    def find_all(self, root, control_type):
        """root 下所有某类控件（如 EDIT），返回 Element 列表"""
        v = VARIANT(); v.vt = VT_I4; v.val = control_type
        cond = ctypes.c_void_p()
        _call(self.ptr, 23, UIA_ControlTypePropertyId, v, ctypes.byref(cond), argtypes=(ctypes.c_int, VARIANT, ctypes.c_void_p))  # CreatePropertyCondition
        arr = ctypes.c_void_p()
        try:
            _call(root.ptr, 6, 4, cond.value, ctypes.byref(arr), argtypes=(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p))  # FindAll(Descendants)
        finally:
            _release(cond.value)
        out = []
        if arr.value:
            n = ctypes.c_int()
            _call(arr.value, 3, ctypes.byref(n), argtypes=(ctypes.c_void_p,))                                         # get_Length
            for i in range(n.value):
                el = ctypes.c_void_p()
                _call(arr.value, 4, i, ctypes.byref(el), argtypes=(ctypes.c_int, ctypes.c_void_p))                     # GetElement
                out.append(Element(el.value))
            _release(arr.value)
        return out

    def close(self):
        _release(self.ptr.value)
        self.ptr = ctypes.c_void_p()


if sys.platform == "darwin":
    from core.mac.ax import Uia, Element      # noqa: F811  上面是 Windows 的实现，Mac 用辅助功能接口那一套

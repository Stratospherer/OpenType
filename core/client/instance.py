# coding: utf-8
"""单实例：同一时间只运行一个语音输入（避免两套快捷键、重复上屏）"""
import ctypes
import sys
import time
from ctypes import wintypes as wt

NAME = 'Local\\CapsWriterVoiceInput'
ERROR_ALREADY_EXISTS = 183
_handle = None      # 持有到进程结束，系统自动释放


def acquire(wait: float = 0.0) -> bool:
    """
    拿到单实例锁返回 True；已有实例在运行返回 False

    Args:
        wait: 最多等这么久（秒）。托盘「重启」时新进程要等旧进程退出
    """
    global _handle
    if _handle:
        return True
    if sys.platform == 'darwin':
        return _acquire_flock(wait)
    if sys.platform != 'win32':
        return True
    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.CreateMutexW.restype = wt.HANDLE
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    k32.CloseHandle.argtypes = [wt.HANDLE]
    deadline = time.time() + wait
    while True:
        ctypes.set_last_error(0)
        h = k32.CreateMutexW(None, False, NAME)
        if h and ctypes.get_last_error() != ERROR_ALREADY_EXISTS:
            _handle = h
            return True
        if h:
            k32.CloseHandle(h)
        if time.time() >= deadline:
            return False
        time.sleep(0.2)


def _acquire_flock(wait: float) -> bool:
    """Mac：用文件锁（进程没了系统自动释放），锁文件放在数据目录的 logs/ 里"""
    global _handle
    import fcntl
    import os
    from config_client import BASE_DIR
    path = os.path.join(BASE_DIR, 'logs', 'opentype.lock')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    f = open(path, 'a+')
    deadline = time.time() + wait
    while True:
        try:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            _handle = f
            return True
        except OSError:
            if time.time() >= deadline:
                f.close()
                return False
            time.sleep(0.2)

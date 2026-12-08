# coding: utf-8
"""
玻璃胶囊浮窗（单例）

用法：get_capsule().recording_started() 等。
未启用或非 Windows 时返回空实现，调用方无需判断。
"""
import logging
import sys


class _NullCapsule:
    """空实现：所有方法都什么也不做"""

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


_capsule = _NullCapsule()


def get_capsule():
    return _capsule


def start_capsule(blur=True, margin=72, hide_from_capture=True):
    """启动胶囊浮窗（重复调用无副作用）"""
    global _capsule
    if sys.platform not in ('win32', 'darwin') or not isinstance(_capsule, _NullCapsule):
        return _capsule
    try:
        from .overlay import Capsule
        capsule = Capsule(blur=blur, margin=margin, hide_from_capture=hide_from_capture)
        capsule.start()
        _capsule = capsule
    except Exception as e:
        logging.getLogger('client.capsule').warning(f'胶囊浮窗启动失败: {e}')
    return _capsule


async def settle(task_id=None):
    """上屏前调用：让胶囊的进度走满，等它走完再把字放上去"""
    wait = get_capsule().complete(task_id)
    if wait:
        import asyncio
        await asyncio.sleep(wait)


def stop_capsule():
    global _capsule
    capsule, _capsule = _capsule, _NullCapsule()
    capsule.stop()

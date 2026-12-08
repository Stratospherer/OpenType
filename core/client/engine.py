# coding: utf-8
"""
识别引擎（服务端）托管

客户端连不上本机的识别引擎时，就在后台把它拉起来：
- 不显示窗口、不显示托盘图标（环境变量 CAPSWRITER_MANAGED=1 告诉服务端）
- 放进 Windows 作业对象（KILL_ON_JOB_CLOSE）：客户端退出——哪怕是崩溃——
  引擎和它的子进程都会被系统一起结束，不会留下孤儿进程
如果是你自己手动开的服务端，客户端只连接、不接管，退出时也不会关它。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
if sys.platform == 'win32':
    from ctypes import wintypes as wt
from pathlib import Path

from config_client import ClientConfig as Config
from . import logger

CREATE_NO_WINDOW = 0x08000000
RETRY_AFTER = 20.0      # 引擎运行超过这么久才退出，算一次新的失败（否则算连续失败）
MAX_FAILS = 3           # 连续启动失败这么多次就不再尝试

if sys.platform == 'win32':
    _k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    _k32.CreateJobObjectW.restype = wt.HANDLE
    _k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
    _k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
    _k32.OpenProcess.restype = wt.HANDLE
    _k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
    _k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
    _k32.CloseHandle.argtypes = [wt.HANDLE]


if sys.platform == 'win32':
    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64),
            ('LimitFlags', wt.DWORD), ('MinimumWorkingSetSize', ctypes.c_size_t),
            ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wt.DWORD),
            ('Affinity', ctypes.c_size_t), ('PriorityClass', wt.DWORD), ('SchedulingClass', wt.DWORD),
        ]

    class _ExtLimits(ctypes.Structure):
        _fields_ = [('Basic', _BasicLimits), ('Io', ctypes.c_uint64 * 6), ('ProcessMemoryLimit', ctypes.c_size_t),
                    ('JobMemoryLimit', ctypes.c_size_t), ('PeakProcessMemoryUsed', ctypes.c_size_t),
                    ('PeakJobMemoryUsed', ctypes.c_size_t)]


def job_for(pid: int):
    """把进程放进「句柄关闭即结束全部成员」的作业对象，返回作业句柄；失败返回 None"""
    try:
        job = _k32.CreateJobObjectW(None, None)
        if not job:
            return None
        info = _ExtLimits()
        info.Basic.LimitFlags = 0x2000                          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        proc = _k32.OpenProcess(0x0001 | 0x0100, False, pid)    # PROCESS_TERMINATE | PROCESS_SET_QUOTA
        ok = (_k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
              and proc and _k32.AssignProcessToJobObject(job, proc))
        if proc:
            _k32.CloseHandle(proc)
        if not ok:
            _k32.CloseHandle(job)
            return None
        return job
    except Exception as e:
        logger.debug(f"创建作业对象失败: {e}")
        return None


class EngineManager:
    def __init__(self, base_dir: Path):
        self.base = Path(base_dir)
        self.proc = None
        self._job = None
        self._out = None
        self._started = 0.0
        self._fails = 0
        self.enabled = (sys.platform in ('win32', 'darwin') and getattr(Config, 'manage_engine', True)
                        and Config.addr in ('127.0.0.1', 'localhost'))

    @property
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def status(self) -> str:
        """连不上时给用户看的说明"""
        if not self.enabled:
            return '服务端未连接'
        if self._fails >= MAX_FAILS:
            return '识别引擎启动失败'
        return '识别引擎启动中…' if self.alive else '识别引擎未连接'

    def on_connect_failed(self) -> None:
        """连不上识别引擎时调用：需要的话在后台把它拉起来"""
        if not self.enabled or self.alive or self._fails >= MAX_FAILS:
            return
        if self.proc is not None:                               # 我们拉起的引擎自己退出了
            quick = time.time() - self._started < RETRY_AFTER
            self._fails = self._fails + 1 if quick else 1
            logger.warning(f"识别引擎已退出（代码 {self.proc.returncode}），详情见 logs/engine_console.log")
            self._release()
            if self._fails >= MAX_FAILS:
                from .capsule import get_capsule
                get_capsule().notice('识别引擎启动失败，详见 logs 文件夹', kind='error', seconds=4)
                return
        self._start()

    def _command(self):
        if sys.platform == 'darwin':
            if getattr(sys, 'frozen', False):
                return [sys.executable, '--server']           # OpenType.app：同一个程序带 --server 就是识别引擎
            script = Path(__file__).parents[2] / 'start_server.py'
            return [sys.executable, str(script)] if script.exists() else None
        exe = self.base / 'start_server.exe'
        if exe.exists():
            return [str(exe)]
        script = self.base / 'start_server.py'
        if script.exists() and not getattr(sys, 'frozen', False):
            return [sys.executable, str(script)]
        return None

    def _start(self) -> None:
        cmd = self._command()
        if not cmd:
            logger.warning("找不到 start_server，无法自动启动识别引擎")
            self.enabled = False
            return
        env = dict(os.environ, CAPSWRITER_MANAGED='1')
        if sys.platform != 'win32':
            env['OPENTYPE_PARENT_PID'] = str(os.getpid())       # Mac：引擎盯着它，客户端没了就退出（Windows 靠作业对象）
        try:
            (self.base / 'logs').mkdir(exist_ok=True)
            # 引擎往这里写的是系统默认编码（中文 Windows 为 GBK）；这个文件只在引擎起不来时用来查原因
            self._out = open(self.base / 'logs' / 'engine_console.log', 'wb')
            if sys.platform == 'win32':
                self.proc = subprocess.Popen(cmd, cwd=str(self.base), env=env, creationflags=CREATE_NO_WINDOW,
                                             stdin=subprocess.DEVNULL, stdout=self._out, stderr=subprocess.STDOUT)
            else:   # Mac：引擎自己盯着 OPENTYPE_PARENT_PID，客户端没了（哪怕崩溃）它也退出（core/server/app.py）
                self.proc = subprocess.Popen(cmd, cwd=str(self.base), env=env, start_new_session=True,
                                             stdin=subprocess.DEVNULL, stdout=self._out, stderr=subprocess.STDOUT)
        except OSError as e:
            logger.error(f"启动识别引擎失败: {e}")
            self._fails += 1
            self._release()
            return
        self._started = time.time()
        self._job = job_for(self.proc.pid) if sys.platform == 'win32' else None
        logger.info(f"已在后台启动识别引擎 (PID {self.proc.pid})" + ('' if self._job or sys.platform != 'win32' else '，退出时将用 taskkill 结束'))

    def _release(self) -> None:
        if self._job and sys.platform == 'win32':
            _k32.CloseHandle(self._job)                         # KILL_ON_JOB_CLOSE：整棵进程树一起结束
            self._job = None
        if self._out:
            self._out.close()
            self._out = None
        self.proc = None

    def stop(self) -> None:
        """客户端退出时调用：结束我们拉起的引擎（连同它的子进程）"""
        self.enabled = False                                    # 退出中：连接断开后别再拉起新的
        if self.proc is None:
            return
        proc, had_job = self.proc, bool(self._job)
        if sys.platform != 'win32' and proc.poll() is None:
            import signal
            try:
                os.killpg(proc.pid, signal.SIGTERM)             # 整个进程组（引擎和它的识别子进程）
            except OSError:
                proc.terminate()
        elif not had_job and proc.poll() is None:
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], creationflags=CREATE_NO_WINDOW,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self._release()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            if sys.platform != 'win32':
                import signal
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
        logger.info("识别引擎已随语音输入一起退出")

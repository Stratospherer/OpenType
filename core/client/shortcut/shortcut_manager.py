# coding: utf-8
"""
快捷键管理器（重构版）

统一管理多个快捷键，处理键盘和鼠标事件，支持：
1. 多快捷键并发处理
2. 防止不同按键互相干扰
3. restore 功能的防自捕获逻辑
4. hold_mode 和 click_mode 支持
"""
from __future__ import annotations
import ctypes
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Dict, List, Optional

from pynput import keyboard, mouse

from . import logger
from core.client.shortcut.key_mapper import *
from core.client.shortcut.key_mapper import KeyMapper
from core.client.shortcut.emulator import ShortcutEmulator
from core.client.shortcut.event_handler import ShortcutEventHandler
from core.client.shortcut.task import ShortcutTask
from core.client import live

if TYPE_CHECKING:
    from core.client.shortcut.shortcut_config import Shortcut
    from core.client.state import ClientState
    from core.client.app import CapsWriterClient

# 方向键：圆圈出来以后切换选中的预设（←↑ 往前，→↓ 往后）
VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN = 0x25, 0x26, 0x27, 0x28
ARROW_STEP = {VK_LEFT: -1, VK_UP: -1, VK_RIGHT: 1, VK_DOWN: 1}


def _short(instruction, limit=14) -> str:
    """没写说明的预设：取要求的第一句当说明（胶囊里放得下）"""
    import re
    head = re.split(r'[，。；;,]', instruction or '')[0].strip()
    return head if len(head) <= limit else head[:limit - 1] + '…'



class ShortcutManager:
    """
    快捷键管理器

    统一管理多个快捷键，使用 pynput 监听键盘和鼠标事件。
    所有事件处理都在 win32_event_filter 中完成，确保高性能和低延迟。
    """

    def __init__(self, app: CapsWriterClient, shortcuts: List[Shortcut]):
        """
        初始化快捷键管理器

        Args:
            app: 客户端 App 实例
            shortcuts: 快捷键配置列表
        """
        self.app = app
        self.shortcuts = shortcuts

        # 监听器
        self.keyboard_listener: Optional[keyboard.Listener] = None
        self.mouse_listener: Optional[mouse.Listener] = None

        # 快捷键任务映射（key -> ShortcutTask）
        self.tasks: Dict[str, ShortcutTask] = {}

        # 线程池
        self._pool = ThreadPoolExecutor(max_workers=4)

        # 按键模拟器
        self._emulator = ShortcutEmulator()

        # 按键恢复状态追踪
        self._restoring_keys = set()

        # 事件处理器
        self._event_handler = ShortcutEventHandler(self.tasks, self._pool, self._emulator)

        # 录音中按下即放弃的按键
        from config_client import ClientConfig as Config
        self._cancel_key = (getattr(Config, 'cancel_key', 'esc') or '').lower().strip()
        # 中断大模型输出的按键（原来单独装了一个全局热键钩子，现在合进这一个钩子）
        self._llm_stop_key = (getattr(Config, 'llm_stop_key', 'esc') or '').lower().strip().strip('<>')

        # 按住单击键 + 数字键 = 按预设改写选中的文字（第 1 个预设是数字 1）
        # 要求为 None 的预设不改字，而是「纠错」：找出你改过的词记下来
        self._presets = self._load_presets()
        self._preset_down = set()        # 已经触发、还没松开的数字键（拦下它的自动重复和松开）
        # 选中文字后单击右 Ctrl 开始说话：胶囊上方浮出预设圆圈，方向键切换；再单击右 Ctrl 结束
        # （选了圆圈就执行圆圈，说的话不管；没选就照常听写，换掉选中的字）。圆圈的状态在这次录音的 Session 里
        self._pick_down = set()          # 拦下来的方向键（松开时也拦）
        # 没选中文字时说话：← → 在「不改 + 改写预设（不含纠错）」里换，说完按它改好再上屏（见 _say_key / say_choice）
        self._say_down = set()

        # 后台里改键：下一次按下的键 / 鼠标侧键交给后台，不触发录音（见 capture）
        self._capture: Optional[dict] = None
        self._capture_lock = threading.Lock()
        self._swallow = set()            # 捕获时拦下的键，它松开的那一下也拦掉
        self._enter_busy = False         # 拦下了回车，正等自动学词读完输入框再补发
        self._enter_up = False           # 拦下的那个回车松开时也要拦（补发时按下、松开一起发）

        # 初始化快捷键任务
        self._init_tasks()
        self._event_handler.finish_hook = self._finish_with_circle
        if self._presets:
            app.sessions.on_selection = self._show_circles
        app.sessions.on_app = self._session_app

    @staticmethod
    def _load_presets():
        from config_client import ClientConfig as Config
        if not getattr(Config, 'voice_edit', True):
            return []
        return [(str(p[0]), None if p[1] is None else str(p[1]), str(p[2]) if len(p) > 2 and p[2] else '')
                for p in (getattr(Config, 'edit_presets', None) or []) if len(p) >= 2][:9]

    def reload_presets(self) -> None:
        """后台改了预设：马上换上（下一次选中文字说话时就是新的圆圈）"""
        self._presets = self._load_presets()
        self.app.sessions.on_selection = self._show_circles if self._presets else None
        logger.info(f"预设已更新：{'、'.join(p[0] for p in self._presets) or '（没有）'}")

    def apply_shortcuts(self, shortcuts: List[Shortcut]) -> None:
        """后台改了开始 / 结束键：不重启，直接换掉监听的键。正在录音时不换"""
        from config_client import ClientConfig as Config
        with self._capture_lock:
            if any(t.is_recording for t in self.tasks.values()):
                raise RuntimeError('正在录音，录完再换')
            self.shortcuts = shortcuts
            self.tasks.clear()                    # 同一个 dict：事件处理器手里拿的也是它
            self._init_tasks()
            self._cancel_key = (getattr(Config, 'cancel_key', 'esc') or '').lower().strip()
            self._sync_listeners()
        for sc in shortcuts:
            logger.info(f"快捷键已更新：[{sc.key}] {'长按' if sc.hold_mode else '单击'}模式, 阻塞:{sc.suppress}")

    def capture(self, timeout: float = 10) -> Optional[dict]:
        """等你按下一个键或鼠标侧键（拦下来，不交给软件、不触发录音），返回 {'key', 'type'}；超时 / 取消返回 None"""
        if any(t.is_recording for t in self.tasks.values()):
            raise RuntimeError('正在录音，录完再换')
        cap = {'done': threading.Event(), 'result': None}
        with self._capture_lock:
            if self._capture:
                self._capture['done'].set()       # 前一个还在等：让它结束
            self._capture = cap
            self._start_listener('keyboard')
            self._start_listener('mouse')
        try:
            cap['done'].wait(timeout)
        finally:
            with self._capture_lock:
                if self._capture is cap:
                    self._capture = None
                self._sync_listeners()
        return cap['result']

    def cancel_capture(self) -> None:
        cap = self._capture
        if cap:
            cap['done'].set()

    def _captured(self, name: str, kind: str) -> bool:
        """（钩子线程）捕获中：记下这个键，返回 True = 拦下"""
        cap = self._capture
        if not cap or cap['done'].is_set():
            return False
        cap['result'] = {'key': name, 'type': kind}
        self._swallow.add(name)
        cap['done'].set()
        return True

    @property
    def state(self) -> ClientState:
        """快捷访问状态单例"""
        return self.app.state

    @staticmethod
    def _is_tap(task) -> bool:
        """键盘单击模式：松开时判定，组合键安全"""
        return task.shortcut.type == 'keyboard' and not task.shortcut.hold_mode

    def _init_tasks(self) -> None:
        """初始化所有快捷键任务"""
        from config_client import ClientConfig as Config

        for shortcut in self.shortcuts:
            if not shortcut.enabled:
                continue

            task = ShortcutTask(self.app, shortcut)
            task._manager_ref = lambda: self  # 弱引用，用于回调
            task.pool = self._pool
            task.threshold = shortcut.get_threshold(Config.threshold)
            self.tasks[shortcut.key] = task

    # ========== 监听器创建 ==========

    def create_keyboard_filter(self):
        """创建键盘事件过滤器"""
        def win32_event_filter(msg, data):
            # 只处理 KEYDOWN 和 KEYUP 消息
            if msg not in KEYBOARD_MESSAGES:
                return True

            key_name = getattr(data, 'name', None) or KeyMapper.vk_to_name(data.vkCode)   # Mac 的钩子直接给出按键名

            # 防自捕获检查
            if self._check_emulating(key_name, msg):
                return True
            if self._check_restoring(key_name, msg):
                return True

            # 后台在等你按新键：这一下交给后台，按下和松开都不交给软件
            if (msg in KEY_DOWN_MESSAGES and self._captured(key_name, 'keyboard')) or \
                    (msg in KEY_UP_MESSAGES and key_name in self._swallow):
                if msg in KEY_UP_MESSAGES:
                    self._swallow.discard(key_name)
                if self.keyboard_listener:
                    self.keyboard_listener.suppress_event()
                return True

            # 录音中、胶囊上方有预设圆圈时：方向键切换圆圈，不交给软件（免得光标一动，选中的字没了）
            if key_name not in self.tasks and self._pick_key(data.vkCode, msg):
                if self.keyboard_listener:
                    self.keyboard_listener.suppress_event()
                return True

            # 录音中、没有圆圈时的 ← →：换这次说话用的改写预设（声波变成预设名字），不交给软件
            if key_name not in self.tasks and self._say_key(data.vkCode, msg):
                if self.keyboard_listener:
                    self.keyboard_listener.suppress_event()
                return True

            # 按住单击键（右 Ctrl）+ 数字键：按预设改写选中的文字，这个数字键不交给软件
            if key_name not in self.tasks and self._preset_key(data.vkCode, msg):
                if self.keyboard_listener:
                    self.keyboard_listener.suppress_event()
                return True

            # 拦下过的回车：松开也拦（补发的时候按下、松开一起发）
            if key_name == 'enter' and msg in KEY_UP_MESSAGES and self._enter_up:
                self._enter_up = False
                if self.keyboard_listener:
                    self.keyboard_listener.suppress_event()
                return True

            # 查找匹配的快捷键
            if key_name not in self.tasks:
                if msg in KEY_DOWN_MESSAGES:
                    # 按住单击键时按了别的键 → 是组合键，不是单击
                    self._event_handler.mark_combo()
                    # 自动学词正盯着输入框时单按回车（多半是发送）：先拦一下，读完输入框再补发，改完马上发出去也算数
                    if key_name == 'enter' and self._hold_enter():
                        if self.keyboard_listener:
                            self.keyboard_listener.suppress_event()
                        return True
                    # 中断键（Esc）→ 停掉正在进行的整理 / 改写（不拦，照常交给软件）
                    if key_name == self._llm_stop_key:
                        self.app.llm.monitor.on_stop_pressed()
                    # 录音中按放弃键 → 丢弃本次录音，并拦下这次按键
                    if key_name == self._cancel_key and self._event_handler.cancel_recording():
                        if self.keyboard_listener:
                            self.keyboard_listener.suppress_event()
                return True

            task = self.tasks[key_name]

            # 处理按键事件
            if self._is_tap(task):
                if msg in KEY_DOWN_MESSAGES:
                    self._event_handler.mark_combo(exclude=task)  # 两个单击键同时按也算组合
                    self._event_handler.handle_tap_keydown(key_name, task)
                elif msg in KEY_UP_MESSAGES:
                    self._event_handler.handle_tap_keyup(key_name, task)
            elif msg in KEY_DOWN_MESSAGES:
                self._event_handler.handle_keydown(key_name, task)
            elif msg in KEY_UP_MESSAGES:
                self._event_handler.handle_keyup(key_name, task)

            # 阻塞事件
            if task.shortcut.suppress and self.keyboard_listener:
                self.keyboard_listener.suppress_event()

            return True

        return win32_event_filter

    def create_mouse_filter(self):
        """创建鼠标事件过滤器"""
        def win32_event_filter(msg, data):
            # 只处理 XBUTTON 消息
            if msg not in MOUSE_MESSAGES:
                return True

            # 获取按键标识
            xbutton = (data.mouseData >> 16) & 0xFFFF
            button_name = 'x1' if xbutton == XBUTTON1 else 'x2'

            # 防自捕获检查
            if self._check_emulating(button_name, msg, is_mouse=True):
                return True

            # 后台在等你按新键
            if (msg == WM_XBUTTONDOWN and self._captured(button_name, 'mouse')) or \
                    (msg == WM_XBUTTONUP and button_name in self._swallow):
                if msg == WM_XBUTTONUP:
                    self._swallow.discard(button_name)
                if self.mouse_listener:
                    self.mouse_listener.suppress_event()
                return True

            # 查找匹配的快捷键
            if button_name not in self.tasks:
                return True

            task = self.tasks[button_name]

            # 处理鼠标事件
            if msg == WM_XBUTTONDOWN:
                self._event_handler.handle_keydown(button_name, task)
            elif msg == WM_XBUTTONUP:
                self._handle_mouse_keyup(button_name, task)

            # 阻塞事件
            if task.shortcut.suppress and self.mouse_listener:
                self.mouse_listener.suppress_event()

            return True

        return win32_event_filter

    def _handle_mouse_keyup(self, button_name: str, task) -> None:
        """处理鼠标按键释放事件"""
        # 单击模式
        if not task.shortcut.hold_mode:
            if task.pressed:
                task.pressed = False
                task.released = True
                task.event.set()
            return

        # 长按模式
        if not task.is_recording:
            return

        duration = time.time() - task.recording_start_time
        logger.debug(f"[{button_name}] 松开按键，持续时间: {duration:.3f}s")

        if duration < task.threshold:
            task.cancel()
            if task.shortcut.suppress:
                logger.debug(f"[{button_name}] 安排异步补发鼠标按键")
                self._pool.submit(self._emulator.emulate_mouse_click, button_name)
        else:
            task.finish()

    # ========== 快捷键改写（按住右 Ctrl + 数字键） ==========

    def _held_tap_task(self):
        """正被按住的单击键任务（如右 Ctrl）；没有返回 None"""
        return next((t for t in self.tasks.values() if self._is_tap(t) and t.tap_down_time), None)

    def _preset_key(self, vk: int, msg: int) -> bool:
        """（钩子线程里调用，要快）是不是改写预设的数字键；是的话按下时触发改写，返回 True 表示拦下这个键"""
        if vk in self._preset_down:
            if msg in KEY_UP_MESSAGES:
                self._preset_down.discard(vk)
                return True
            if self._held_tap_task():
                return True                                  # 按住不放的自动重复，不再触发
            self._preset_down.discard(vk)                    # 漏掉了松开事件：当普通按键处理
        if msg not in KEY_DOWN_MESSAGES or not self._presets:
            return False
        idx = vk - 0x31 if 0x31 <= vk <= 0x39 else vk - 0x61 if 0x61 <= vk <= 0x69 else -1   # 1~9（大键盘 / 小键盘）
        if not 0 <= idx < len(self._presets):
            return False
        task = self._held_tap_task()
        if task is None or any(t.is_recording for t in self.tasks.values()):
            return False                                     # 没按住右 Ctrl，或者正在录音：不管
        task.tap_dirty = True                                # 松开右 Ctrl 时别开始录音
        self._preset_down.add(vk)
        logger.info(f"[{task.shortcut.key}+{idx + 1}] 快捷改写：{self._presets[idx][0]}")
        self._run_preset(idx)
        return True

    def _run_preset(self, idx: int, task_id: str = None, sel=None) -> None:
        """
        在客户端的事件循环里执行第 idx 个预设
        task_id 已给：胶囊已经进了处理中；sel 已给：录音开始时读到的选区，不用再读
        """
        import asyncio
        from core.client.llm.llm_edit import preset_edit, fix_words
        label, instruction, _ = self._presets[idx]
        coro = (fix_words(self.app, task_id, sel) if instruction is None
                else preset_edit(self.app, label, instruction, task_id, sel))
        asyncio.run_coroutine_threadsafe(coro, self.app.loop)

    @staticmethod
    def _capsule():
        from core.client.capsule import get_capsule
        return get_capsule()

    # ========== 预设圆圈（选中文字后单击右 Ctrl 开始说话时） ==========

    def _show_circles(self, session) -> None:
        """（读选区的线程）这次录音开始时选中了文字：胶囊上方浮出圆圈，方向键可以切换"""
        if not any(t.is_recording and t.task_id == session.id for t in self.tasks.values()):
            return                                           # 读到选区时录音已经结束了
        session.circles, session.pick = True, -1
        texts = [desc or _short(instr) for _, instr, desc in self._presets]
        self._capsule().pick_open(session.id, [p[0] for p in self._presets], texts)
        live.emit('circles', names=[p[0] for p in self._presets])

    def _circle_session(self, task=None):
        """正在录音、而且浮出了圆圈的那次录音的 Session；没有返回 None"""
        task = task or next((t for t in self.tasks.values() if t.is_recording), None)
        if task is None or not task.is_recording:
            return None
        s = self.app.sessions.get(task.task_id)
        return s if s is not None and s.circles else None

    # ========== 说话时（没选中文字）按 ← → 换改写预设 ==========

    @property
    def _say(self):
        """说话时能换的预设：要求不为空的那些（「纠错」是改已经打出来的字，说话时用不上）"""
        return [(label, instr) for label, instr, _ in self._presets if instr]

    @staticmethod
    def _boxed(app_name: str) -> bool:
        from core.client.llm.llm_handler import style_for
        return bool(style_for(app_name)[0])

    def _default_say(self, session) -> int:
        """这次说话默认用第几个预设（-1 = 不改）：软件在箱子里 → 箱子的风格（不改）；不在 → 上次选的（所有软件共用）"""
        from config_client import ClientConfig as Config
        if session is not None and session.boxed:
            return -1
        names = [label for label, _ in self._say]
        return names.index(Config.dictate_preset) if Config.dictate_preset in names else -1

    @staticmethod
    def _is_translate(label: str, instr: str) -> bool:
        return '翻译' in label or '翻译' in (instr or '')

    def _session_app(self, session) -> None:
        """（读选区的线程）知道了这次在哪个软件里说话：记下在不在箱子里；默认是「翻译」就亮一下名字提醒（其它预设不亮）"""
        try:
            session.boxed = self._boxed(session.app)
            if session.say is not None:
                return                                   # 已经按过 ← → 了
            i = self._default_say(session)
            if i >= 0 and self._is_translate(*self._say[i]):
                self._capsule().tag(session.id, self._say[i][0])
                logger.debug(f"[说话·预设] 这次默认是「{self._say[i][0]}」：亮一下名字提醒")
        except Exception as e:
            logger.debug(f"看这次用哪个预设时出错（不影响听写）: {e}")

    def _say_key(self, vk: int, msg: int) -> bool:
        """（钩子线程里调用，要快）录音中、没有圆圈时的 ← →：换这次说话用的预设，返回 True 表示拦下这个键"""
        from config_client import ClientConfig as Config
        if vk not in (VK_LEFT, VK_RIGHT):
            return False
        if vk in self._say_down and msg in KEY_UP_MESSAGES:
            self._say_down.discard(vk)
            return True
        if msg not in KEY_DOWN_MESSAGES or not Config.llm_enabled:
            return False
        say = self._say
        task = next((t for t in self.tasks.values() if t.is_recording), None)
        session = self.app.sessions.get(task.task_id) if task else None
        if not say or session is None or session.circles:
            return False                                 # 没在录音 / 圆圈出来了（交给 _pick_key）：照常给软件
        self._say_down.add(vk)
        cur = session.say if session.say is not None else self._default_say(session)
        new = (cur + 1 + ARROW_STEP[vk]) % (len(say) + 1) - 1          # 转圈：不改 → 第一个 → … → 最后一个 → 不改
        session.say = new
        label = say[new][0] if new >= 0 else '不改'
        self._capsule().tag(session.id, label)
        live.emit('say', name=label)
        logger.info(f"[说话·预设] 换成「{label}」")
        threading.Thread(target=self._remember_say, args=(session, label if new >= 0 else ''), daemon=True).start()
        return True

    def _remember_say(self, session, name: str) -> None:
        """不在箱子里的软件：记住这次选的，下次说话（在哪个软件都一样）默认还是它；在箱子里的不记（下次回到箱子）"""
        from config_client import ClientConfig as Config
        try:
            boxed = session.boxed
            if boxed is None:
                from core.tools.window_detector import get_active_window_info
                boxed = self._boxed(get_active_window_info().get('process_name', '') or '')
            if boxed or Config.dictate_preset == name:
                return
            Config.dictate_preset = name
            from core.client.settings import save_settings
            save_settings()
        except Exception as e:
            logger.warning(f"记住说话用的预设失败: {e}")

    def say_choice(self, session, app_name: str):
        """说完了：这句按哪个预设改，返回 (名字, 要求)；不改返回 None"""
        from config_client import ClientConfig as Config
        say = self._say
        if not say or not Config.llm_enabled:
            return None
        if session is not None and session.say is not None:
            i = session.say
        else:
            if session is not None and session.boxed is None:
                session.boxed = self._boxed(app_name)
            i = -1 if (session is None and self._boxed(app_name)) else self._default_say(session)
        return say[i] if 0 <= i < len(say) else None

    def _pick_key(self, vk: int, msg: int) -> bool:
        """（钩子线程里调用，要快）方向键是不是给圆圈的；是的话返回 True 表示拦下这个键（到头了接着转回「都不选」）"""
        step = ARROW_STEP.get(vk)
        if step is None:
            return False
        if vk in self._pick_down and msg in KEY_UP_MESSAGES:
            self._pick_down.discard(vk)
            return True
        session = self._circle_session() if msg in KEY_DOWN_MESSAGES else None
        if session is None:
            return False                                     # 没有圆圈：方向键照常给软件
        self._pick_down.add(vk)
        # 转圈：都不选 → 第一个 → … → 最后一个 → 都不选（照常听写）→ …；← 反过来
        n = len(self._presets)
        new = (session.pick + 1 + step) % (n + 1) - 1
        session.pick = new
        self._capsule().pick_move(new)
        live.emit('pick', i=new)
        logger.info(f"[圆圈] 选中「{self._presets[new][0]}」" if new >= 0 else "[圆圈] 都不选（照常听写）")
        return True

    def _finish_with_circle(self, task) -> bool:
        """
        （钩子线程）单击右 Ctrl 结束录音前：选了圆圈就执行圆圈，说的话不要了（多半是选圆圈时的杂音）
        返回 True 表示已经处理，不再照常结束录音
        """
        import uuid
        session = self._circle_session(task)
        if session is None or session.pick < 0 or session.selection is None:
            return False                                     # 没选圆圈：照常结束录音、听写
        idx, sel = session.pick, session.selection           # 圆圈是读到选区后才出来的，这里一定已经有了
        label, instruction, _ = self._presets[idx]
        edit_id = f'edit-{uuid.uuid4().hex[:8]}'
        capsule = self._capsule()
        capsule.busy(edit_id, '找你改过的词…' if instruction is None else f'{label}中…')
        capsule.pick_close(confirm=True)
        live.emit('preset', name=label)                      # 先说「用了预设」，引导页面就不会把下面的取消当成放弃
        task.cancel()                                        # 录音直接丢掉，不送去识别
        logger.info(f"[圆圈] 执行「{label}」，说的话不要了")
        self._run_preset(idx, edit_id, sel)
        return True

    # ========== 按键恢复管理 ==========

    def schedule_restore(self, key: str) -> None:
        """
        安排按键恢复（延迟执行，避免在事件处理中阻塞）

        Args:
            key: 要恢复的按键

        注意：标志清除只在按键释放事件中处理（_check_restoring），
        避免在线程中提前清除导致主线程收到重复消息。
        """
        from pynput import keyboard

        self._restoring_keys.add(key)

        def do_restore():
            import time
            time.sleep(0.05)  # 延迟 50ms
            if key == 'caps_lock':
                controller = keyboard.Controller()
                controller.press(keyboard.Key.caps_lock)
                controller.release(keyboard.Key.caps_lock)

        self._pool.submit(do_restore)

    def is_restoring(self, key: str) -> bool:
        """检查是否正在恢复指定按键"""
        return key in self._restoring_keys

    def clear_restoring_flag(self, key: str) -> None:
        """清除恢复标志"""
        self._restoring_keys.discard(key)

    # ========== 防自捕获检查 ==========

    # ========== 回车：自动学词读完输入框再放 ==========

    ENTER_WAIT = 0.15           # 最多等这么久（读输入框一般十几毫秒）

    def _hold_enter(self) -> bool:
        """
        （钩子线程里调用，要快）自动学词正盯着输入框时按了回车：返回 True = 先拦下，另起线程等读完输入框再补发。
        Shift / Ctrl / Alt / Win + 回车照常放（换行、别的快捷键）；正在补发时又按下的（长按回车的自动重复）也拦掉
        """
        if self._enter_busy:
            return True
        learner = getattr(self.app, 'learner', None)
        if learner is None or not learner.watching():
            return False
        if sys.platform == 'darwin':
            from core.mac.keytap import modifiers_down
            if modifiers_down():                                                  # Shift / Ctrl / Option / ⌘ + 回车
                return False
        else:
            state = ctypes.windll.user32.GetAsyncKeyState
            if any(state(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C)):    # Shift Ctrl Alt 左Win 右Win
                return False
        self._enter_busy = self._enter_up = True
        threading.Thread(target=self._release_enter, args=(learner,), name='HoldEnter', daemon=True).start()
        return True

    def _release_enter(self, learner) -> None:
        try:
            learner.flush(self.ENTER_WAIT)
        except Exception as e:
            logger.debug(f'回车前读输入框出错（照常发回车）: {e}')
        finally:
            self._enter_busy = False
            self._emulator.emulate_key('enter')        # 补发（带着「正在模拟」的标记，钩子会放过它）

    def _check_emulating(self, key_name: str, msg: int, is_mouse: bool = False) -> bool:
        """检查是否正在模拟按键"""
        if not self._emulator.is_emulating(key_name):
            return False

        # 松开时清除标志
        if is_mouse:
            if msg == WM_XBUTTONUP:
                self._emulator.clear_emulating_flag(key_name)
        else:
            if msg in (WM_KEYUP, WM_SYSKEYUP):
                self._emulator.clear_emulating_flag(key_name)

        return True  # 放行

    def _check_restoring(self, key_name: str, msg: int) -> bool:
        """检查是否正在恢复按键"""
        if not self.is_restoring(key_name):
            return False

        if msg in (WM_KEYUP, WM_SYSKEYUP):
            self.clear_restoring_flag(key_name)

        return True  # 放行

    # ========== 公共接口 ==========

    def _start_listener(self, kind: str) -> None:
        if kind == 'keyboard':
            if self.keyboard_listener and self.keyboard_listener.is_alive():
                return
            if sys.platform == 'darwin':
                from core.mac.keytap import KeyTap
                from core.client.shortcut.event_handler import note_click
                self.keyboard_listener = KeyTap(on_key=self.create_keyboard_filter(), on_click=note_click)
            else:
                self.keyboard_listener = keyboard.Listener(win32_event_filter=self.create_keyboard_filter())
            self.keyboard_listener.start()
            logger.info("键盘监听器已启动")
        else:
            if self.mouse_listener and self.mouse_listener.is_alive():
                return
            if sys.platform == 'darwin':
                from core.mac.keytap import KeyTap
                self.mouse_listener = KeyTap(on_mouse=self.create_mouse_filter())
            else:
                self.mouse_listener = mouse.Listener(win32_event_filter=self.create_mouse_filter())
            self.mouse_listener.start()
            logger.info("鼠标监听器已启动")

    def _stop_listener(self, kind: str) -> None:
        attr = 'keyboard_listener' if kind == 'keyboard' else 'mouse_listener'
        listener = getattr(self, attr)
        if listener:
            try:
                listener.stop()
                logger.debug(f"{'键盘' if kind == 'keyboard' else '鼠标'}监听器已停止")
            except Exception:
                pass
            finally:
                setattr(self, attr, None)

    def _sync_listeners(self) -> None:
        """用到哪种键就开哪个监听器，用不到的关掉（后台捕获新键时两个都开着）"""
        for kind in ('keyboard', 'mouse'):
            if self._capture or any(s.type == kind for s in self.shortcuts if s.enabled):
                self._start_listener(kind)
            else:
                self._stop_listener(kind)

    def start(self) -> None:
        """启动所有监听器"""
        self._sync_listeners()

        # 打印所有启用的快捷键
        for shortcut in self.shortcuts:
            if shortcut.enabled:
                mode = "长按" if shortcut.hold_mode else "单击"
                toggle = "可恢复" if shortcut.is_toggle_key() else "普通键"
                logger.info(f"  [{shortcut.key}] {mode}模式, 阻塞:{shortcut.suppress}, {toggle}")

    def stop(self) -> None:
        """停止所有监听器和清理资源"""
        self.cancel_capture()
        self._stop_listener('keyboard')
        self._stop_listener('mouse')

        # 取消所有任务
        for task in self.tasks.values():
            if task.is_recording:
                task.cancel()

        # 关闭线程池
        self._pool.shutdown(wait=False)
        logger.debug("快捷键管理器线程池已关闭")

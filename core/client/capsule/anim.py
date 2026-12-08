# coding: utf-8
"""胶囊的动画状态：每帧向目标值平滑逼近（与帧率无关）"""
import math


def approach(cur, target, speed, dt):
    return target + (cur - target) * math.exp(-speed * dt)


class Anim:
    def __init__(self):
        self.t = 0.0
        self.opacity = 0.0       # 整体不透明度（交给 UpdateLayeredWindow）
        self.rise = 0.0          # 0=在下方，1=到位
        self.content = 0.0       # 内容不透明度，比玻璃稍慢出现
        self.scale_x = self.scale_y = 1.0
        self._vx = 0.0           # 横向缩放的弹簧速度
        self.width = 0.0
        self.mix_listen = self.mix_busy = self.mix_msg = 0.0
        self.polish = 0.0        # 0=识别配色，1=润色配色
        self.level = 0.0         # 平滑后的音量 0~1
        self.bar_gain = 1.0      # 收起时把条压扁
        self.timer_alpha = 0.0
        self.elapsed = 0.0
        self.ink = 1.0           # 内容颜色：0 深色（背景亮），1 白色（背景暗）
        self.progress = 0.0      # 处理进度 0~1：识别中慢慢涨到一半，润色中涨到九成多，结果到了才走满
        self._phase, self._phase_t, self._phase_p = '', 0.0, 0.0
        self.msg_text, self.msg_kind = '', 'info'
        # 边说边认的字：live_text 是目标，live_draw 是正在画的（清空时留着它淡出）
        self.live_text = self.live_draw = ''
        self.live_hint = False   # 画的是提示语（更淡），不是认出来的字
        self.live_keep = 0       # live_draw 里开头这么多字和上一版一样；后面的是新认出来的，淡入
        self.live_t = 9.0        # 距离上次文字变化多久了（秒）
        self.live_mix = 0.0      # 有字时 1，没字时 0（投在上面的字淡入淡出）
        # 按 ← → 换预设：声波收成一条线、变成预设名字，停 TAG_HOLD 秒再散回声波
        self.tag_text, self.tag_t, self.tag_mix = '', 9.0, 0.0

    TAG_HOLD = 0.9

    def set_tag(self, text):
        self.tag_text, self.tag_t = text, 0.0

    def set_live(self, text, is_hint=False):
        if text == self.live_text and is_hint == self.live_hint:
            return
        if text:
            old = '' if self.live_hint != is_hint else self.live_draw
            keep = 0
            while keep < min(len(old), len(text)) and old[keep] == text[keep]:
                keep += 1
            self.live_draw, self.live_keep, self.live_t = text, keep, 0.0
        self.live_text, self.live_hint = text, is_hint

    def reset(self, mode, width):
        """从隐藏到出现：从略窄、略低、透明开始"""
        self.opacity = self.rise = self.content = 0.0
        self.scale_x, self._vx, self.scale_y = 0.62, 0.0, 0.86
        self.width = width
        self.mix_listen = float(mode == 'listen')
        self.mix_busy = float(mode == 'busy')
        self.mix_msg = float(mode == 'msg')
        self.bar_gain, self.timer_alpha, self.level = 1.0, 0.0, 0.0
        self.progress, self._phase = 0.0, ''
        self.live_mix = float(bool(self.live_text))     # 上次留下的字不带到这一次
        if not self.live_text:
            self.live_draw = ''
        self.live_keep, self.live_t = 0, 0.0
        self.tag_mix, self.tag_t = 0.0, 9.0

    def step(self, dt, mode, target_width, phase, level, elapsed, ink_target=None):
        a = approach
        showing = mode != 'hidden'
        self.t += dt
        if ink_target is not None:
            self.ink = a(self.ink, ink_target, 6, dt)    # 背景变了，内容颜色缓慢跟随
        self.opacity = a(self.opacity, 1.0 if showing else 0.0, 14 if showing else 16, dt)
        self.rise = a(self.rise, 1.0 if showing else 0.4, 11, dt)
        self.content = a(self.content, 1.0 if showing else 0.0, 9 if showing else 20, dt)
        # 横向缩放用带一点回弹的弹簧：出现时轻轻弹开，收起时向中间收拢
        target_sx = 1.0 if showing else 0.72
        self._vx += (260 * (target_sx - self.scale_x) - 24 * self._vx) * dt
        self.scale_x += self._vx * dt
        self.scale_y = a(self.scale_y, 1.0 if showing else 0.9, 12, dt)
        self.bar_gain = a(self.bar_gain, 1.0 if showing else 0.0, 10, dt)
        if showing:
            self.width = a(self.width, target_width, 13, dt)
            self.mix_listen = a(self.mix_listen, float(mode == 'listen'), 10, dt)
            self.mix_busy = a(self.mix_busy, float(mode == 'busy'), 10, dt)
            self.mix_msg = a(self.mix_msg, float(mode == 'msg'), 12, dt)
            self.polish = a(self.polish, float(phase == 'polish'), 5, dt)
        self._step_progress(dt, mode, phase)
        self.live_t += dt
        self.live_mix = a(self.live_mix, float(bool(self.live_text)), 10, dt)
        self.tag_t += dt
        self.tag_mix = a(self.tag_mix, float(showing and self.tag_t < self.TAG_HOLD), 16 if self.tag_t < self.TAG_HOLD else 9, dt)
        target_level = level if mode == 'listen' else 0.0
        self.level = a(self.level, target_level, 24 if target_level > self.level else 9, dt)  # 起得快、落得慢
        if mode == 'listen':
            self.elapsed = elapsed
        self.timer_alpha = a(self.timer_alpha, float(mode == 'listen' and elapsed > 3), 6, dt)

    # 每个阶段的（上限, 速度）：不知道要等多久，所以越接近上限涨得越慢，永远停不到头
    # 识别阶段涨得慢一些：Qwen3-ASR 一句要几秒，太快涨到上限会停在那里看着像卡住
    _CAPS = {'asr': (0.55, 0.9), 'polish': (0.93, 1.3), 'done': (1.0, 15.0)}

    def _step_progress(self, dt, mode, phase):
        entering = mode == 'busy' and getattr(self, '_last_mode', '') != 'busy'
        self._last_mode = mode
        if mode != 'busy':
            return                                         # 收起时停在原处（走满的样子跟着淡出）
        if entering:
            self.progress, self._phase = 0.0, ''           # 新一句：从头开始
        if phase != self._phase:
            self._phase, self._phase_t, self._phase_p = phase, 0.0, self.progress
        self._phase_t += dt
        cap, k = self._CAPS.get(phase, self._CAPS['asr'])
        p0 = min(self._phase_p, cap)
        self.progress = max(self.progress, cap - (cap - p0) * math.exp(-k * self._phase_t))

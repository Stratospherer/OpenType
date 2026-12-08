# coding: utf-8
"""
停顿即切：说完一句、停一下，就让服务端先把这一句识别出来

对发给服务端的音频逐块判断：
- 说话累计够 min_speech 秒以后，安静了 pause 秒 → 这一块标为切点，服务端立刻识别攒着的音频
- 切过之后的安静不再发给服务端（引擎不白算，也不会把静音认成「。」）；
  一旦又出声，把安静里最后 pre_roll 秒补发出去，开头的字不会被吞掉
- 只要音量够得上「出声」就一定发出去：宁可多发，不能吞字

底噪取最近几秒里的最低音量，能适应不同麦克风和环境；
有的麦克风驱动自带降噪，安静时直接是 0，也一样能用。
"""
from collections import deque


class PauseCutter:
    FLOOR_WINDOW = 8.0                   # 用最近多少秒里的最低音量当底噪
    SPEECH_ABOVE = 12.0                  # 比底噪高这么多 dB 算在说话（判断停顿用）
    WAKE_ABOVE = 5.0                     # 切过之后，比底噪高这么多就恢复发送
    FLOOR_MIN, FLOOR_MAX = -62.0, -45.0  # 底噪的取值范围：太安静的麦克风按 -62 算，太吵也不超过 -45

    def __init__(self, pause=0.6, min_speech=0.5, pre_roll=0.4):
        self.pause, self.min_speech, self.pre_roll = pause, min_speech, pre_roll
        self._levels, self._levels_sec = deque(), 0.0   # 最近 FLOOR_WINDOW 秒的 (时长, dB)
        self._held, self._held_sec = deque(), 0.0       # 切过之后攒着没发的安静块（只留最后 pre_roll 秒）
        self._speech = 0.0           # 上次切段以来累计说话时长
        self._quiet = 0.0            # 当前连续安静时长
        self._gated = False          # 切过之后还没再出声：先不发
        self._cut_once = False       # 这次录音切过段（之前没见过停顿，底噪估计不可靠，不拦）

    def _floor(self, db, seconds):
        self._levels.append((seconds, db))
        self._levels_sec += seconds
        while self._levels_sec - self._levels[0][0] >= self.FLOOR_WINDOW:
            self._levels_sec -= self._levels.popleft()[0]
        lo = min(d for _, d in self._levels)
        return max(self.FLOOR_MIN, min(self.FLOOR_MAX, lo))

    def push(self, block, db, seconds):
        """
        送进一块音频（block 原样转交，不看内容）及其音量 dBFS、时长

        Returns:
            (这次要发给服务端的块列表, 发完后是否在此切段)
        """
        floor = self._floor(db, seconds)
        out = [block]
        if self._gated:
            if db < floor + self.WAKE_ABOVE:
                self._held.append((block, seconds))
                self._held_sec += seconds
                while self._held_sec - self._held[0][1] >= self.pre_roll:
                    self._held_sec -= self._held.popleft()[1]
                return [], False
            out = [b for b, _ in self._held] + out          # 又出声了：带上前面一小段一起发
            self._held.clear()
            self._held_sec = 0.0
            self._gated = False

        if db >= floor + self.SPEECH_ABOVE:
            self._speech += seconds
            self._quiet = 0.0
        else:
            self._quiet += seconds

        if self._quiet >= self.pause:
            if self._speech >= self.min_speech:
                self._speech = 0.0
                self._gated = self._cut_once = True
                return out, True
            if self._cut_once:
                self._gated = True       # 切过以后只冒了一点声（咳嗽、碰桌子）又安静了：接着不发
        return out, False

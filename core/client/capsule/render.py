# coding: utf-8
"""
胶囊浮窗整帧绘制（纯 Pillow）：投影 + 透明玻璃 + 内容

输出预乘 alpha 的 BGRA 字节，直接交给 UpdateLayeredWindow。
"""
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import glass as G
from .content import draw_content, draw_projection, message_width, tag_reserved

HEIGHT = 42                      # 胶囊高度（逻辑像素，下同，实际乘以 DPI 缩放）
LISTEN_W = 148                   # 录音 / 处理时的宽度：认出来的字不放进胶囊（投在上面），胶囊就一直这么短
MSG_MIN_W, MSG_MAX_W = 140, 440  # 提示文字时的宽度范围
PAD = 34                         # 窗口四周留给投影、折射取样的边距
RISE = 10                        # 出现时向上浮起的距离
PROJ = 48                        # 胶囊上方投字的那一层有多高（字浮在上半，下半是从胶囊顶上投上去的光）
PROJ_MAX_W = 380                 # 投出来的字最宽多宽（再长只留结尾，左边淡出）


def _font(names, size):
    for name in names:
        if sys.platform == 'darwin':                 # Mac：微软雅黑 / Segoe UI 换成苹方 / 系统字体
            from core.mac.fonts import truetype
            f = truetype(name, size)
            if f is not None:
                return f
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


class Renderer:
    """根据动画状态画出整窗"""

    def __init__(self):
        self.scale = 0.0
        self.bg = None               # 窗口背后屏幕的磨砂底图（RGB），None 表示用纯色
        self.bg_version = 0
        self.ink_target = 1.0        # 当前玻璃下的内容颜色目标（0 深色，1 白色）
        self._glass_key = self._glass = None
        self._decor, self._shadows = {}, {}
        self.set_scale(1.0)

    def set_scale(self, scale):
        if abs(scale - self.scale) < 1e-3:
            return
        self.scale = scale
        px = lambda v: max(1, int(round(v * scale)))
        self.h, self.listen_w = px(HEIGHT), px(LISTEN_W)
        self.msg_min_w, self.msg_max_w = px(MSG_MIN_W), px(MSG_MAX_W)
        self.pad, self.rise, self.proj, self.proj_max_w = px(PAD), px(RISE), px(PROJ), px(PROJ_MAX_W)
        self.top = self.proj + self.pad          # 玻璃到窗口顶的距离：上面是投字的那一层，再上面留给投影
        self.win_w = self.msg_max_w + self.pad * 2
        self.win_h = self.h + self.pad * 2 + self.rise + self.proj
        self.fonts = {
            'msg': _font(('msyhbd.ttc', 'msyh.ttc', 'segoeui.ttf'), px(14)),
            'timer': _font(('seguisb.ttf', 'segoeui.ttf', 'msyh.ttc'), px(12)),
            'live': _font(('msyh.ttc', 'segoeui.ttf'), px(14)),
            'tag': _font(('msyh.ttc', 'segoeui.ttf'), px(15)),            # 预设名字用常规体：粗体在 14 像素下「翻译」「精简」笔画糊成一团
        }
        self.proj_ink = None
        self.clear_background()
        self._decor.clear()
        self._shadows.clear()

    def message_width(self, text):
        return int(min(self.msg_max_w, max(self.msg_min_w, message_width(text, self.fonts['msg'], self.h))))

    def live_width(self, text='', tag=''):
        """录音 / 处理时的宽度：一直是短的（字投在上面）；声波变成预设名字时，名字放不下才临时变宽"""
        if not tag:
            return self.listen_w
        want = self.fonts['tag'].getlength(tag) + tag_reserved(self.h)
        return int(min(self.msg_max_w, max(self.listen_w, want)))

    # ---------- 背景 ----------
    def set_background(self, bgrx):
        """窗口区域的屏幕截图（BGRX）→ 磨砂底图"""
        img = Image.frombytes('RGB', (self.win_w, self.win_h), bgrx, 'raw', 'BGRX')
        self.apply_background(G.prepare_background(img, self.scale))

    def prep_fn(self):
        """给后台截屏线程用的磨砂函数（按现在的缩放）"""
        scale = self.scale
        return lambda img: G.prepare_background(img, scale)

    def apply_background(self, bg):
        """用后台线程磨砂好的底图；尺寸对不上（这期间缩放变了）就不要"""
        if bg.size != (self.win_w, self.win_h):
            return
        self.bg = bg
        self.bg_version += 1

    def clear_background(self):
        self.bg = None
        self.bg_version += 1

    def estimate_ink(self):
        """胶囊停在原位时，背后画面对应的内容颜色（出现前用来定初值）"""
        if self.bg is None:
            lum = G.backdrop_lum()                  # 没截屏（Mac 用系统的毛玻璃）：按系统深浅色算
        else:
            x, y = (self.win_w - self.listen_w) // 2, self.top
            lum = G.luminance(self.bg.crop((x, y, x + self.listen_w, y + self.h)))
        self.ink_target = G.ink_for(lum)   # 新一次出现，不沿用上次的滞回状态
        self.proj_ink = None
        return self.ink_target

    # ---------- 缓存 ----------
    def _get_decor(self, w, h):
        d = self._decor.get((w, h))
        if d is None:
            if len(self._decor) > 48:
                self._decor.clear()
            d = self._decor[(w, h)] = G.decor(w, h, self.scale)
        return d

    def _get_shadow(self, w, h, ink):
        level = round((1 - ink) * 4)                     # 背景越亮，投影越明显
        key = (w, h, level)
        s = self._shadows.get(key)
        if s is None:
            if len(self._shadows) > 96:
                self._shadows.clear()
            alpha = G.shadow(self._get_decor(w, h)['mask'], self.pad, self.scale)
            k = 0.45 + 0.55 * level / 4
            s = self._shadows[key] = G._layer((8, 12, 28), alpha.point(lambda v: int(v * k)))
        return s

    # ---------- 整帧 ----------
    def frame(self, st):
        """按动画状态 st 画出整窗，返回预乘 alpha 的 BGRA 字节"""
        w = max(self.h, min(self.msg_max_w, int(st.width * st.scale_x)))
        h = max(4, int(self.h * st.scale_y))
        x = (self.win_w - w) // 2
        y = self.top + int(self.rise * (1 - st.rise)) + (self.h - h) // 2
        key = (w, h, x, y, self.bg_version)
        if key != self._glass_key:
            self._glass, self.ink_target = G.glass(self.bg, x, y, w, h, self.scale, self._get_decor(w, h),
                                                   self.ink_target)
            self._glass_key = key
        canvas = Image.new('RGBA', (self.win_w, self.win_h), (0, 0, 0, 0))
        canvas.alpha_composite(self._get_shadow(w, h, st.ink), (x - self.pad, y - self.pad))
        if self.bg is None and G.BACKDROP:      # Mac 的系统毛玻璃透得过玻璃：玻璃底下的投影挖掉，免得把玻璃压暗
            canvas.paste(Image.new('RGBA', (w, h), (0, 0, 0, 0)), (x, y), self._get_decor(w, h)['mask'])
        card = self._glass.copy()
        draw_content(card, st, self.fonts, self.scale)
        canvas.alpha_composite(card, (x, y))
        self._project(canvas, st, x, y, w)
        return canvas.convert('RGBa').tobytes('raw', 'BGRa')

    def glass_rect(self, st):
        """这一帧玻璃在窗口里的位置 (x, y, w, h)：Mac 把系统的毛玻璃放在这儿（和 frame() 算法一样）"""
        w = max(self.h, min(self.msg_max_w, int(st.width * st.scale_x)))
        h = max(4, int(self.h * st.scale_y))
        return (self.win_w - w) // 2, self.top + int(self.rise * (1 - st.rise)) + (self.h - h) // 2, w, h

    # ---------- 投在胶囊上方的字 ----------
    def _project(self, canvas, st, x, y, w):
        """认出来的字从胶囊顶上投出来：一道很淡的光，字浮在光的上端；字的颜色跟着背后画面的明暗走，外面一圈反色的晕，压在什么上面都看得清"""
        a = st.content * st.live_mix
        if a <= 0.01 or not st.live_draw:
            return
        cy = y - int(self.proj * 0.64)                          # 字的中线：浮在投影层的上半，和胶囊之间空出一段给光
        if self.bg is not None:
            lum = G.luminance(self.bg.crop((x, cy - self.proj // 2, x + w, cy + self.proj // 2)))
            self.proj_ink = G.ink_for(lum, self.proj_ink)
        ink = self.proj_ink if self.proj_ink is not None else st.ink
        if self.bg is not None:                                 # 字后面的画面磨砂一下（边缘羽化，没有框）：压在别的字上也看得清
            tw = min(self.fonts['live'].getlength(st.live_draw), self.proj_max_w)
            fw, fh = int(tw + self.proj * 1.0), int(self.proj * 0.72)
            fx, fy = self.win_w // 2 - fw // 2, cy - fh // 2
            if (fw, fh) != getattr(self, '_frost_size', None):     # 羽化的形状只跟大小有关（字变长才重算）
                m = Image.new('L', (fw, fh), 0)
                ImageDraw.Draw(m).rounded_rectangle([fh * .22, fh * .2, fw - fh * .22, fh * .8], radius=fh * .3, fill=255)
                self._frost_mask = m.filter(ImageFilter.GaussianBlur(fh * .16)).point(lambda v: int(min(255, v * 1.15) * 0.97))
                self._frost_size = (fw, fh)
            key = (fw, fh, round(a, 2), ink < 0.5, self.bg_version, fx, fy)
            if key != getattr(self, '_frost_key', None):           # 背后画面本来就是磨砂过的（prepare_background），不用再模糊
                frost = self.bg.crop((fx, fy, fx + fw, fy + fh)).convert('RGBA')
                frost.alpha_composite(Image.new('RGBA', (fw, fh), ((250, 251, 253) if ink < 0.5 else (22, 24, 30)) + (int(255 * .3),)))
                frost.putalpha(self._frost_mask if a >= 0.99 else self._frost_mask.point(lambda v: int(v * a)))
                self._frost, self._frost_key = frost, key
            canvas.alpha_composite(self._frost, (fx, fy))
        draw_projection(canvas, st, self.fonts['live'], self.scale, (self.win_w // 2, cy), self.proj_max_w,
                        (x, y, w), ink, a)

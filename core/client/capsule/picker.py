# coding: utf-8
"""
预设圆圈：选中文字后按右 Ctrl 开始说话时，浮在胶囊上方的一排玻璃珠（方向键切换）

一开始都不选（= 照常听写，换掉选中的字）。没选中的预设是小圆珠，选中的那颗横向展开成两端圆头的长条，里面写着名字。
材质和胶囊一样（透明液态玻璃），一排共用一个内容颜色；选中的那颗薄雾更浓、投影更高，像被提起来。
选了圆圈后再按右 Ctrl：选中的那颗落进胶囊，其它的往下沉着淡出；没选就结束 / 按 Esc：整排一起沉下去淡出。

在胶囊的渲染线程里画，用独立的分层窗口（不动胶囊本身的画布，平时不多花一点开销）。
"""
import math

from PIL import Image, ImageDraw, ImageFilter

from . import glass as G
from .render import _font

BEAD = 28            # 圆珠直径 = 长条高度（逻辑像素，下同）
GAP = 8              # 珠子之间的间距
LABEL_PAD = 15       # 长条里文字两边的留白
LIFT = 12            # 一排珠子的底边到胶囊顶边的距离
ROW_PAD = 16         # 窗口四周留给投影、折射取样的边距
RISE = 8             # 出现时从下往上浮起的距离
DROP = LIFT + 20     # 确认时选中的那颗往下落的距离：落到胶囊顶边以下的部分裁掉，像沉进胶囊里
STAGGER = 0.028      # 出现时离选中项每远一格，晚这么久（秒）
GLYPH = False        # 没选中的圆珠里要不要写一个淡淡的首字


def _smooth(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def _spring(x, v, target, k, c, dt):
    v += (k * (target - x) - c * v) * dt
    return x + v * dt, v


class PickAnim:
    """选择条的动画状态（每帧 step）"""

    def __init__(self):
        self.n, self.sel = 0, 0
        self.t = 0.0
        self.closing = ''        # '' / 'cancel' / 'confirm'
        self.finished = True     # 收起动画走完了，可以藏窗口
        self.ink = 1.0
        self.items = []

    def reset(self, n, sel, ink):
        self.n, self.sel = n, sel
        self.t, self.closing, self.finished = 0.0, '', False
        self.ink = ink
        # 每颗：出现进度 show、缩放弹簧 pop、展开程度 open（0 圆珠 → 1 长条）、横向晃动 nudge、下落 drop
        # 从选中的那颗（都没选就从中间）往两边依次出现
        origin = sel if sel >= 0 else (n - 1) / 2
        self.items = [{'delay': abs(i - origin) * STAGGER, 'show': 0.0, 'pop': 0.0, 'vpop': 0.0,
                       'open': 0.0, 'vopen': 0.0, 'nudge': 0.0, 'vnudge': 0.0, 'drop': 0.0}
                      for i in range(n)]

    def select(self, sel):
        self.sel = max(-1, min(self.n - 1, sel))          # -1 = 都不选

    def bump(self, direction):
        """到头了还在按：选中的那颗往那个方向轻轻顶一下再弹回来"""
        if 0 <= self.sel < self.n:
            self.items[self.sel]['vnudge'] += 95 * direction      # 约 4 像素，回弹一次

    def close(self, kind):
        if not self.closing:
            self.closing = kind

    def step(self, dt, ink_target):
        self.t += dt
        self.ink += (ink_target - self.ink) * (1 - math.exp(-6 * dt))
        done = True
        for i, it in enumerate(self.items):
            chosen = i == self.sel
            if not self.closing:
                on = self.t >= it['delay']
                it['show'] += ((1.0 if on else 0.0) - it['show']) * (1 - math.exp(-16 * dt))
                it['pop'], it['vpop'] = _spring(it['pop'], it['vpop'], 1.0 if on else 0.0, 380, 26, dt)
                # 选中的那颗先以圆珠出现，稍后再展开
                want = 1.0 if chosen and self.t >= it['delay'] + 0.05 else 0.0
                it['open'], it['vopen'] = _spring(it['open'], it['vopen'], want, 560, 36, dt)
                done = False
            elif self.closing == 'confirm' and chosen:
                it['drop'] += (1.0 - it['drop']) * (1 - math.exp(-9 * dt))
                it['open'], it['vopen'] = _spring(it['open'], it['vopen'], 1.0, 420, 31, dt)
                done = done and it['drop'] > 0.97
            else:
                speed = 22 if self.closing == 'cancel' else 26
                it['show'] += (0.0 - it['show']) * (1 - math.exp(-speed * dt))
                it['pop'] += (0.8 - it['pop']) * (1 - math.exp(-speed * dt))
                it['open'], it['vopen'] = _spring(it['open'], it['vopen'], it['open'], 420, 31, dt)
                done = done and it['show'] < 0.02
            it['nudge'], it['vnudge'] = _spring(it['nudge'], it['vnudge'], 0.0, 520, 20, dt)
        self.finished = bool(self.closing) and done


class PickRenderer:
    """按 PickAnim 画出整窗（预乘 alpha 的 BGRA 字节）"""

    def __init__(self):
        self.scale = 0.0
        self.labels = []
        self.bg = None
        self.bg_version = 0
        self.ink_target = 1.0
        self._decor, self._shadows, self._cards, self._labels = {}, {}, {}, {}
        self.set_scale(1.0)

    def set_scale(self, scale):
        if abs(scale - self.scale) < 1e-3:
            return
        self.scale = scale
        px = lambda v: max(1, int(round(v * scale)))
        self.bead, self.gap, self.label_pad = px(BEAD), px(GAP), px(LABEL_PAD)
        self.lift, self.row_pad, self.rise, self.drop = px(LIFT), px(ROW_PAD), px(RISE), px(DROP)
        self.font = _font(('msyhbd.ttc', 'msyh.ttc', 'segoeui.ttf'), px(13))
        self.glyph_font = _font(('msyh.ttc', 'segoeui.ttf'), px(11))
        self._decor.clear(); self._shadows.clear(); self._cards.clear(); self._labels.clear()
        self.set_labels(self.labels)

    def set_labels(self, labels):
        self.labels = list(labels)
        self.pill_w = [max(self.bead, int(self.font.getlength(t)) + self.label_pad * 2) for t in self.labels]
        widest = max(self.pill_w, default=self.bead)
        row = self.bead * max(0, len(self.labels) - 1) + widest + self.gap * max(0, len(self.labels) - 1)
        self.win_w = row + self.row_pad * 2 + self.bead            # 多留一颗珠子宽：展开 / 收起交替时会略超
        self.win_h = self.row_pad + self.bead + self.lift + self.row_pad
        self.clip_y = self.row_pad + self.bead + self.lift        # 胶囊玻璃的顶边（窗口内坐标）
        self._cards.clear(); self._labels.clear()

    def origin(self, cap_x, cap_w, cap_glass_y):
        """窗口左上角：横向和胶囊居中对齐，一排珠子的底边在胶囊顶边上方 LIFT"""
        return cap_x + (cap_w - self.win_w) // 2, cap_glass_y - self.lift - self.bead - self.row_pad

    # ---------- 背景 ----------
    def set_background(self, bgrx):
        img = Image.frombytes('RGB', (self.win_w, self.win_h), bgrx, 'raw', 'BGRX')
        self.apply_background(G.prepare_background(img, self.scale))

    def prep_fn(self):
        scale = self.scale
        return lambda img: G.prepare_background(img, scale)

    def apply_background(self, bg):
        if bg.size != (self.win_w, self.win_h):
            return
        self.bg = bg
        self.bg_version += 1
        self._update_ink()

    def clear_background(self):
        self.bg = None
        self.bg_version += 1
        self._update_ink()

    def _update_ink(self, fresh=False):
        """整排共用一个内容颜色：看一排珠子背后的平均亮度（带滞回）"""
        if self.bg is None:
            lum = G.backdrop_lum()
        else:
            y = self.row_pad
            lum = G.luminance(self.bg.crop((self.row_pad, y, self.win_w - self.row_pad, y + self.bead)))
        self.ink_target = G.ink_for(lum, None if fresh else self.ink_target)

    def estimate_ink(self):
        self._update_ink(fresh=True)
        return self.ink_target

    # ---------- 缓存 ----------
    def _get_decor(self, w, h):
        d = self._decor.get((w, h))
        if d is None:
            if len(self._decor) > 64:
                self._decor.clear()
            d = self._decor[(w, h)] = G.decor(w, h, self.scale)
        return d

    def _get_shadow(self, w, h, lift):
        """小珠子用的投影：比胶囊的更近、更轻；选中的那颗更深、离得更远（像被提起来）"""
        key = (w, h, lift)
        s = self._shadows.get(key)
        if s is None:
            if len(self._shadows) > 96:
                self._shadows.clear()
            k = lift / 4
            mask = self._get_decor(w, h)['mask']
            pad = self.row_pad
            soft = Image.new('L', (w + pad * 2, h + pad * 2), 0)
            soft.paste(mask.point(lambda v: int(v * (0.20 + 0.16 * k))), (pad, pad + round((2.5 + 2.5 * k) * self.scale)))
            soft = soft.filter(ImageFilter.GaussianBlur((4.5 + 2.5 * k) * self.scale))
            tight = Image.new('L', soft.size, 0)
            tight.paste(mask.point(lambda v: int(v * 0.16)), (pad, pad + round(1 * self.scale)))
            tight = tight.filter(ImageFilter.GaussianBlur(1.4 * self.scale))
            s = self._shadows[key] = G._layer((8, 12, 28), G._add(soft, tight))
        return s

    # ---------- 整帧 ----------
    def _layout(self, st):
        """每颗的宽度和横向位置：按「展开程度」在圆珠和长条之间插值，整排居中"""
        widths = [self.bead + (self.pill_w[i] - self.bead) * max(0.0, it['open']) for i, it in enumerate(st.items)]
        total = sum(widths) + self.gap * max(0, len(widths) - 1)
        x = (self.win_w - total) / 2
        xs = []
        for w in widths:
            xs.append(x)
            x += w + self.gap
        return widths, xs

    def frame(self, st):
        canvas = Image.new('RGBA', (self.win_w, self.win_h), (0, 0, 0, 0))
        widths, xs = self._layout(st)
        ink = 1.0 if self.ink_target >= 0.5 else 0.0
        ink_color = tuple(int(round(a + (b - a) * st.ink)) for a, b in zip((28, 32, 44), (246, 247, 251)))
        cards = []
        for i, it in enumerate(st.items):
            sel_mix = max(0.0, min(1.0, it['open']))
            drop = it['drop']
            alpha = it['show'] if not drop else 1.0 - drop ** 2.2
            if alpha <= 0.01:
                continue
            pop = max(0.0, it['pop'])
            sy = (0.72 + 0.28 * pop) * (1 - 0.35 * drop)
            sx = (0.72 + 0.28 * pop) * (1 - 0.2 * drop)
            w = max(4, int(round(widths[i] * sx / 2) * 2))
            h = max(4, int(round(self.bead * sy / 2) * 2))
            cx = xs[i] + widths[i] / 2 + it['nudge'] * self.scale
            x = int(round(cx - w / 2))
            y = self.row_pad + int(self.rise * (1 - it['show']) if not drop else self.drop * drop) + (self.bead - h) // 2
            boost = round((0.14 * sel_mix - 0.03 * (1 - sel_mix)) * 20) / 20
            label_a = round(_smooth(0.55, 0.95, sel_mix) * 16)
            key = (i, w, h, x, y, self.bg_version, ink, boost, label_a, round(st.ink * 10))
            card = self._cards.get(key)
            if card is None:
                if len(self._cards) > 80:
                    self._cards.clear()
                card, _ = G.glass(self.bg, x, y, w, h, self.scale, self._get_decor(w, h), ink=ink, boost=boost)
                self._draw_label(card, i, sel_mix, ink_color)
                self._cards[key] = card
            shadow = self._get_shadow(w, h, round(sel_mix * 4))
            if drop:
                if y >= self.clip_y:
                    continue
                if y + h > self.clip_y:                   # 落到胶囊顶边以下的部分不画
                    card = card.crop((0, 0, w, self.clip_y - y))
                shadow = _alpha(shadow, (1 - drop) ** 2)
            cards.append((card, x, y, alpha, shadow))
        for card, x, y, alpha, shadow in cards:          # 投影全画在下面，别压到旁边的珠子上
            _blit(canvas, _alpha(shadow, alpha), x - self.row_pad, y - self.row_pad)
        for card, x, y, alpha, shadow in cards:
            _blit(canvas, _alpha(card, alpha), x, y)
        return canvas.convert('RGBa').tobytes('raw', 'BGRa')

    def _draw_label(self, card, i, sel_mix, color):
        """长条里的名字：展开到八九成才显现，收起时先淡掉（文字不会跑出玻璃）"""
        w, h = card.size
        a = _smooth(0.55, 0.95, sel_mix)
        m = Image.new('L', (w, h), 0)
        d = ImageDraw.Draw(m)
        if a > 0.01:
            d.text((w / 2, h / 2), self.labels[i], font=self.font, fill=int(255 * a), anchor='mm')
        if GLYPH and sel_mix < 0.6:
            d.text((w / 2, h / 2), self.labels[i][:1], font=self.glyph_font,
                   fill=int(255 * 0.42 * (1 - sel_mix / 0.6)), anchor='mm')
        if a <= 0.01 and not GLYPH:
            return
        m = Image.composite(m, Image.new('L', (w, h), 0), card.getchannel('A'))
        layer = Image.new('RGBA', (w, h), color + (0,))
        layer.putalpha(m)
        card.alpha_composite(layer)


_luts = {}


def _alpha(img, a):
    """整张图的 alpha 乘上 a"""
    if a >= 0.995:
        return img
    q = round(a * 64)
    lut = _luts.get(q)
    if lut is None:
        lut = _luts[q] = [int(v * q / 64) for v in range(256)]
    out = img.copy()
    out.putalpha(img.getchannel('A').point(lut))
    return out


def _blit(dst, src, x, y):
    """alpha_composite 不接受负坐标：先把出界的部分裁掉"""
    sx, sy = max(0, -x), max(0, -y)
    if sx >= src.width or sy >= src.height:
        return
    if sx or sy:
        src = src.crop((sx, sy, src.width, src.height))
    dst.alpha_composite(src, (max(0, x), max(0, y)))

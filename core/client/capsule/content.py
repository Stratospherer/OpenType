# coding: utf-8
"""
胶囊内容绘制：音量条 / 处理中的流动波浪、左侧指示点、计时、提示文字

形状都先画在 SS 倍超采样的灰度蒙版上，再缩小上色，边缘平滑。
"""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

SS = 4                           # 超采样倍数
N_BARS = 9
BAR_W, BAR_GAP = 3, 3            # 逻辑像素
BAR_MIN, BAR_MAX = 3, 22
BARS_LEFT, BARS_RIGHT = 0.92, 1.08   # 录音时音量条摆在红点和计时中间（× 胶囊高度）
TAG_TEXT_X = 0.92                    # 声波变成预设名字时，字的位置和音量条一样

# 每组颜色都是（浅色玻璃上用的深色版, 深色玻璃上用的亮色版），按 st.ink 过渡
INK = ((28, 32, 44), (246, 247, 251))
LISTEN_DOT = ((236, 64, 72), (255, 98, 98))   # 录音中的红点：唯一的彩色
MSG_COLORS = {
    'info': ((24, 120, 240), (150, 200, 255)),
    'warn': ((214, 128, 0), (255, 196, 92)),
    'error': ((222, 48, 56), (255, 104, 104)),
}

MSG_TEXT_X = 0.84   # 提示文字起点（× 胶囊高度）
MSG_RIGHT = 0.56    # 提示文字右侧留白（× 胶囊高度）

# 边说边认出来的字投在胶囊上方（draw_projection）
LIVE_FRESH = 0.28           # 新认出来的字淡入用时（秒）


def bars_width(scale):
    return N_BARS * BAR_W * scale + (N_BARS - 1) * BAR_GAP * scale


def tag_reserved(h):
    """声波变成预设名字时，除了名字以外要占的宽度：左边红点 + 右边计时"""
    return h * (BARS_LEFT + BARS_RIGHT)


def _lerp(a, b, t):
    return a + (b - a) * t


def _mix(c1, c2, t):
    return tuple(int(round(_lerp(x, y, t))) for x, y in zip(c1, c2))


def _box(c, r):
    return [round(c - r), round(c - r), round(c + r), round(c + r)]


def _fade(mask, alpha):
    return mask if alpha >= 0.999 else mask.point(lambda v: int(v * alpha))


def _paint(card, mask, color, offset=(0, 0)):
    """用灰度蒙版把纯色（或彩色图）叠到 card 上"""
    layer = color if isinstance(color, Image.Image) else Image.new('RGB', mask.size, color)
    layer = layer.convert('RGBA')
    layer.putalpha(mask)
    card.alpha_composite(layer, offset)


def adapt(pair, st):
    """按背景明暗在（深色版, 亮色版）之间取色"""
    return _mix(pair[0], pair[1], st.ink)


_ramps = {}


def _ramp(w, h):
    """横向渐变（左 0 → 右 255），按尺寸缓存"""
    r = _ramps.get((w, h))
    if r is None:
        if len(_ramps) > 32:
            _ramps.clear()
        r = _ramps[(w, h)] = Image.linear_gradient('L').rotate(90, expand=True).resize((w, h))
    return r


def draw_progress(card, st, alpha):
    """整个胶囊的进度：一层淡淡的光从左边漫到右边，前沿带一道亮边；结果到了就走满"""
    if alpha <= 0.01:
        return
    w, h = card.size
    p = st.progress
    edge, soft = p * 1.12 - 0.06, 0.14                # 前沿位置（走满时完全出右边界），羽化宽度
    shape = card.getchannel('A')
    glow = 1 - p ** 8                                   # 前沿的光晕，走满时淡掉
    wash = lambda u: (max(0.0, min(1.0, (edge - u) / soft + 0.5)) * 0.62
                      + 0.38 * glow * math.exp(-((u - edge + 0.04) / 0.13) ** 2))
    fill = _ramp(w, h).point(lambda v: int(255 * min(1.0, wash(v / 255))))
    wash_a = 0.16 + 0.06 * st.ink                       # 浅色玻璃上用深色薄层，深色玻璃上用白色薄层
    _paint(card, Image.composite(_fade(fill, alpha * wash_a), Image.new('L', (w, h), 0), shape), adapt(INK, st))


def draw_bars(card, st, scale, alpha):
    w, h = card.size
    bw, gap = BAR_W * scale, BAR_GAP * scale
    centered = (w - bars_width(scale)) / 2
    between = (h * BARS_LEFT + w - h * BARS_RIGHT - bars_width(scale)) / 2          # 录音：红点和计时中间
    x0 = _lerp(centered, between, st.mix_listen / max(1e-3, st.mix_listen + st.mix_busy))
    mid, t = h / 2, st.t
    squeeze = 1 - 0.85 * st.tag_mix                    # 变成字时：条往中线收扁，字从那里浮出来
    weight = max(1e-3, st.mix_listen + st.mix_busy)
    big = Image.new('L', (w * SS, h * SS), 0)
    draw = ImageDraw.Draw(big)
    for i in range(N_BARS):
        u = i / (N_BARS - 1)
        k = u * 2 - 1
        env = math.exp(-k * k * 1.6)                                   # 中间高、两边低
        wig = 0.62 + 0.38 * math.sin(t * 9.1 + i * 1.7) * math.sin(t * 5.3 + i * 0.9)
        listen = st.level * env * wig + 0.06 * (0.5 + 0.5 * math.sin(t * 2.4 + i * 0.6))
        # 处理中：进度扫过的条亮起，前沿那几根稍高，没扫到的暗着轻轻起伏
        on = max(0.0, min(1.0, (st.progress * 1.08 - 0.04 - u) / 0.06 + 0.5))
        front = math.exp(-((u - st.progress) / 0.09) ** 2) * (1 - st.progress ** 6)
        busy = 0.10 + 0.16 * on + 0.10 * (0.5 + 0.5 * math.sin(t * 4.0 - i * 0.7)) + 0.42 * front
        v = (listen * st.mix_listen + busy * st.mix_busy) / weight * st.bar_gain
        bh = max(1.2, _lerp(BAR_MIN, BAR_MAX, max(0.0, min(1.0, v))) * squeeze) * scale
        bx = x0 + i * (bw + gap)
        lit = _lerp(1.0, 0.30 + 0.70 * max(on, front), st.mix_busy)
        draw.rounded_rectangle(
            [round(bx * SS), round((mid - bh / 2) * SS), round((bx + bw) * SS), round((mid + bh / 2) * SS)],
            radius=round(bw * SS / 2), fill=int(255 * lit))
    _paint(card, _fade(big.resize((w, h), Image.LANCZOS), alpha * max(0.0, 1 - 1.15 * st.tag_mix)), adapt(INK, st))


def draw_tag(card, st, font, alpha):
    """按 ← → 换了预设：声波收成一条线，预设的名字从那里浮出来，停一会儿再散回声波"""
    m = st.tag_mix
    if m <= 0.01 or not st.tag_text:
        return
    w, h = card.size
    cx = (h * BARS_LEFT + w - h * BARS_RIGHT) / 2 if st.mix_listen > 0.5 else w / 2
    rise = (1 - m) * h * 0.16                          # 出来时从中线往上浮一点点
    draw_text(card, (cx, h / 2 + rise), st.tag_text, font, adapt(INK, st), alpha * m, 'mm')


def draw_indicator(card, st, alpha):
    """左侧指示：录音时呼吸红点（处理中不显示，整个胶囊就是进度条）"""
    w, h = card.size
    d = int(h * 0.64)
    D, c = d * SS, d * SS / 2
    pos = (int(h * 0.54 - d / 2), int((h - d) / 2))
    if st.mix_listen > 0.01:
        pulse = 0.5 + 0.5 * math.sin(st.t * 3.4)
        r = 0.112 * h * SS
        big = Image.new('L', (D, D), 0)
        draw = ImageDraw.Draw(big)
        draw.ellipse(_box(c, r * (1.5 + 0.9 * pulse)), fill=int(70 * (1 - pulse)))   # 外圈光晕
        draw.ellipse(_box(c, r), fill=int(255 * (0.78 + 0.22 * pulse)))
        _paint(card, _fade(big.resize((d, d), Image.LANCZOS), alpha * st.mix_listen), adapt(LISTEN_DOT, st), pos)


def draw_text(card, xy, text, font, color, alpha, anchor):
    m = Image.new('L', card.size, 0)
    ImageDraw.Draw(m).text(xy, text, font=font, fill=int(255 * alpha), anchor=anchor)
    _paint(card, m, color)


def draw_timer(card, st, font, alpha):
    w, h = card.size
    sec = int(st.elapsed)
    draw_text(card, (w - h * 0.46, h / 2), f'{sec // 60}:{sec % 60:02d}', font, adapt(INK, st), alpha * 0.72, 'rm')


def draw_message(card, st, font, alpha):
    w, h = card.size
    d = int(h * 0.5)
    D, c = d * SS, d * SS / 2
    big = Image.new('L', (D, D), 0)
    ImageDraw.Draw(big).ellipse(_box(c, 0.1 * h * SS), fill=255)
    color = adapt(MSG_COLORS.get(st.msg_kind, MSG_COLORS['info']), st)
    dx = max(0.0, (w - message_width(st.msg_text, font, h)) / 2)      # 字短、胶囊按最小宽度画时：圆点和字一起居中
    _paint(card, _fade(big.resize((d, d), Image.LANCZOS), alpha), color, (int(dx + h * 0.5 - d / 2), int((h - d) / 2)))
    draw_text(card, (dx + h * MSG_TEXT_X, h / 2), st.msg_text, font, adapt(INK, st), alpha, 'lm')


def message_width(text, font, h):
    return font.getlength(text) + h * (MSG_TEXT_X + MSG_RIGHT)


_proj = {}


def draw_projection(canvas, st, font, scale, center, max_w, glass, ink, alpha):
    """
    认出来的字投在胶囊上方：从胶囊顶上散开一道很淡的光，字浮在光的上端，外面一圈反色的晕（压在什么上面都看得清）。
    放得下就居中，放不下只留结尾、左边淡出；新认出来的字淡入。ink 是投字那一块背后画面的明暗（0 亮底深字，1 暗底白字）
    """
    text = st.live_draw
    (cx, cy), (_, gy, gw) = center, glass
    full = font.getlength(text)
    tw = min(full, max_w)
    fresh = min(1.0, st.live_t / LIVE_FRESH)
    keep_n = st.live_keep if fresh < 1 else len(text)
    tone = 0.66 if st.live_hint else 1.0
    pad = round(12 * scale)
    W, H = int(tw) + pad * 2, int(font.size * 2.4)
    dark = ink < 0.5
    # 字一变才重画（每秒几次）：旧字、新字各一张蒙版，辉光按整句算；淡入的那几帧只把两张蒙版按比例叠一下
    key = (text, st.live_keep, int(tw), dark, tone)
    layer = _proj.get(key)
    if layer is None:
        x = pad if full <= max_w else pad + tw - full           # 太长：右对齐，开头被挤出左边
        keep = text[:st.live_keep]
        old, new = Image.new('L', (W, H), 0), Image.new('L', (W, H), 0)
        if keep:
            ImageDraw.Draw(old).text((x, H / 2), keep, font=font, fill=int(255 * tone), anchor='lm')
        if len(keep) < len(text):
            ImageDraw.Draw(new).text((x + font.getlength(keep), H / 2), text[len(keep):], font=font, fill=int(255 * tone), anchor='lm')
        if full > max_w:                                        # 左边淡出
            fade = font.size * 2.2
            row = Image.new('L', (W, 1), 0)
            row.putdata([0 if u < pad else int(255 * min(1.0, (u - pad) / fade)) for u in range(W)])
            row = row.resize((W, H))
            old, new = ImageChops.multiply(old, row), ImageChops.multiply(new, row)
        whole = ImageChops.add(old, new)
        layer = (_hologram(whole, dark, scale), old, new, whole)
        if len(_proj) > 24:
            _proj.clear()
        _proj[key] = layer
    glow, old, new, whole = layer
    m = whole if fresh >= 1 or keep_n >= len(text) else ImageChops.add(old, new.point(lambda v: int(v * fresh)))
    beam = _beam(int(gw), W, gy - (cy - H // 2), dark, scale)
    core = _tint(HOLO['core'][0 if dark else 1], m if alpha >= 0.999 else m.point(lambda v: int(v * alpha)))   # 字心是清楚的，不动
    if alpha < 0.999:
        glow, beam = _alpha(glow, alpha), _alpha(beam, alpha)
    canvas.alpha_composite(beam, (int(cx - beam.width / 2), int(cy - H // 2)))
    canvas.alpha_composite(glow, (int(cx - W / 2), int(cy - H // 2)))
    canvas.alpha_composite(core, (int(cx - W / 2), int(cy - H // 2)))


def _scanlines(W, H, scale):
    """一行行扫描线（亮 255、暗那一行 120），间距至少 3 像素；只叠在辉光上，不碰字本身"""
    p = max(3, round(3 * scale))
    col = Image.new('L', (1, H), 255)
    col.putdata([120 if y % p == 0 else 255 for y in range(H)])
    return col.resize((W, H))


# 全息投影的字：（亮底, 暗底）各一套
HOLO = {                                   # 黑白，不带颜色：字心、辉光、左右错开的两道淡影（像投影没完全对上焦）
    'core': ((34, 38, 46), (250, 251, 253)),
    'glow': ((255, 255, 255), (230, 236, 245)),
    'cyan': ((120, 126, 140), (210, 216, 226)),
    'mag': ((150, 156, 168), (180, 186, 198)),
}
HOLO_BEAM = ((150, 156, 170), (255, 255, 255))


def _tint(color, alpha):
    im = Image.new('RGBA', alpha.size, color + (0,)); im.putalpha(alpha)
    return im


def _shift(m, dx):
    out = Image.new('L', m.size, 0); out.paste(m, (dx, 0))
    return out


def _hologram(m, light_bg, scale):
    """字的蒙版 → 全息投影的辉光层：外面两层辉光，左右各错开一道淡影（字心和扫描线每帧在 _scanned 里画）"""
    pick = lambda name: HOLO[name][0 if light_bg else 1]
    dark = not light_bg                                   # 暗底：辉光和色边浓一点
    W, H = m.size
    off = max(1, round(1.1 * scale))
    out = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    small = lambda k, r: m.resize((max(1, W // k), max(1, H // k)), Image.BILINEAR).filter(ImageFilter.GaussianBlur(r / k)).resize((W, H), Image.BILINEAR)
    lines = _scanlines(W, H, scale)
    big = ImageChops.multiply(small(4, 5.5 * scale).point(lambda v: int(min(255, v * 1.4) * (0.50 if dark else 0.85))), lines)   # 大辉光：缩小了再模糊（快），带扫描线
    out.alpha_composite(_tint(pick('glow'), big))
    out.alpha_composite(_tint(pick('glow'), small(2, 1.6 * scale).point(lambda v: int(v * (0.80 if dark else 0.90)))))
    if scale >= 1.5:                                      # 两道错开的淡影：只在高分屏上加（1 倍下错开 1 像素会让笔画发虚）
        out.alpha_composite(_tint(pick('cyan'), _shift(m, -off).point(lambda v: int(v * (0.30 if dark else 0.22)))))
        out.alpha_composite(_tint(pick('mag'), _shift(m, off).point(lambda v: int(v * (0.22 if dark else 0.16)))))
    return out


_beams = {}


def _beam(gw, top_w, height, light_bg, scale):
    """胶囊顶上像镜头一样的一个亮点，往上散开一道淡青色的光锥（里面几道更亮的光线），越往上越淡"""
    key = (gw, top_w, height, light_bg)
    b = _beams.get(key)
    if b is not None:
        return b
    W = max(gw, top_w) + 8
    cx, Hs = W * SS / 2, height * SS
    m = Image.new('L', (W * SS, Hs), 0)
    bot, top = gw * 0.16 * SS, top_w * 0.48 * SS
    d = ImageDraw.Draw(m)
    d.polygon([(cx - bot, Hs), (cx + bot, Hs), (cx + top, 0), (cx - top, 0)], fill=150)
    for f in (-0.62, -0.24, 0.18, 0.55):                 # 几道光线
        d.line([(cx + f * bot, Hs), (cx + f * top, 0)], fill=255, width=max(2, round(1.0 * scale * SS)))
    m = m.resize((W, height), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.6 * scale))
    grad = Image.linear_gradient('L').resize((W, height)).point(lambda v: int(255 * (v / 255) ** 1.6))   # 靠近胶囊最亮
    peak = 0.46 if light_bg else 0.50
    m = ImageChops.multiply(m, grad.point(lambda v: int(v * peak)))
    lens = Image.new('L', (W * SS, round(3.5 * scale) * SS), 0)                 # 镜头那个亮点（贴着胶囊顶）
    ImageDraw.Draw(lens).ellipse([cx - bot * 0.75, 0, cx + bot * 0.75, lens.height], fill=255)
    lens = lens.resize((W, round(3.5 * scale)), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.0 * scale))
    m.paste(ImageChops.lighter(m.crop((0, height - lens.height, W, height)), lens.point(lambda v: int(v * 0.6))), (0, height - lens.height))
    b = Image.new('RGBA', (W, height), HOLO_BEAM[0 if light_bg else 1] + (0,))
    b.putalpha(m)
    if len(_beams) > 16:
        _beams.clear()
    _beams[key] = b
    return b


def _alpha(img, a):
    out = img.copy()
    out.putalpha(img.getchannel('A').point(lambda v: int(v * a)))
    return out



def draw_content(card, st, fonts, scale):
    a = st.content
    if a <= 0.01:
        return
    if st.mix_msg > 0.01:
        draw_message(card, st, fonts['msg'], a * st.mix_msg)
    draw_progress(card, st, a * st.mix_busy)
    wave = st.mix_listen + st.mix_busy
    if wave > 0.01:
        draw_bars(card, st, scale, a * min(1.0, wave))
        draw_tag(card, st, fonts['tag'], a * min(1.0, wave))
        draw_indicator(card, st, a)
    if st.mix_listen > 0.01 and st.timer_alpha > 0.01:
        draw_timer(card, st, fonts['timer'], a * st.mix_listen * st.timer_alpha)

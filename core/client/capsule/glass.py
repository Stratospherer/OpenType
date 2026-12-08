# coding: utf-8
"""
透明液态玻璃：背后画面轻度磨砂 + 边缘折射 + 上亮下暗的高光描边 + 柔和投影

颜色随背景自适应：背景亮 → 白色薄雾 + 深色内容；背景暗 → 灰色薄雾 + 白色内容。
"""
from PIL import Image, ImageChops, ImageDraw, ImageFilter

SS = 4                  # 超采样倍数
BLUR = 9                # 磨砂模糊半径（逻辑像素）
VIVID = 1.25            # 饱和度提升
CLARITY = 0.18          # 向平均色靠拢多少，压掉背后的细碎纹理
VEIL = 0.20             # 自适应薄雾强度
REFRACT = 0.22          # 边缘折射：多取胶囊外这么多（× 高度）的画面压进边缘
VEIL_LIGHT = (255, 255, 255)
VEIL_DARK = (40, 42, 52)
FALLBACK = (238, 240, 245)   # 拿不到背景时的纯色玻璃

# Mac：不截屏（要录屏权限），胶囊后面放系统的毛玻璃；这里只画雾、高光、描边，背景的明暗按系统深浅色算
BACKDROP = False
_appearance = [0.0, 0.9]       # [上次查的时间, 亮度]


def backdrop_lum() -> float:
    """没有背后截图时当作多亮：Mac 按系统深浅色（深色 0.18，浅色 0.9），其它 0.9"""
    if not BACKDROP:
        return 0.9
    import time
    now = time.time()
    if now - _appearance[0] > 2.0:
        try:
            from Foundation import NSUserDefaults
            dark = NSUserDefaults.standardUserDefaults().stringForKey_('AppleInterfaceStyle') == 'Dark'
        except Exception:
            dark = False
        _appearance[:] = [now, 0.18 if dark else 0.9]
    return _appearance[1]


def _smooth(e0, e1, x):
    t = max(0.0, min(1.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


def luminance(img):
    r, g, b = img.resize((1, 1), Image.BILINEAR).getpixel((0, 0))[:3]
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255


def ink_for(lum, prev=None):
    """
    背景亮度 → 内容颜色：0 深色内容，1 白色内容

    只取两端（中间色在中灰玻璃上看不清）；prev 为上一次的结果，
    用滞回避免背景亮度在阈值附近时内容颜色来回跳。
    """
    if prev is None:
        return 0.0 if lum > 0.56 else 1.0
    if prev >= 0.5:
        return 0.0 if lum > 0.61 else 1.0
    return 1.0 if lum < 0.51 else 0.0


def veil_strength(lum, ink):
    """薄雾浓度：把玻璃亮度推离内容颜色，背景越接近中灰，雾越浓"""
    if ink >= 0.5:   # 白色内容：玻璃压暗到 0.42 以下
        need = (lum - 0.42) / max(1e-3, lum - 0.16)
    else:            # 深色内容：玻璃提亮到 0.74 以上
        need = (0.74 - lum) / max(1e-3, 1 - lum)
    return max(VEIL, min(0.62, need))


def prepare_background(img, scale):
    """整窗截图 → 磨砂底图（每次截图做一次）"""
    img = img.filter(ImageFilter.GaussianBlur(BLUR * scale))
    return Image.blend(img.convert('L').convert('RGB'), img, VIVID)


def _add(a, b):
    """两张灰度图相加（只用 Image 基本操作，打包版里一定有）"""
    return Image.blend(a, b, 0.5).point(lambda v: min(255, v * 2))


def _ring(w, h, inset):
    big = Image.new('L', (w * SS, h * SS), 0)
    d = ImageDraw.Draw(big)
    r = h * SS // 2
    d.rounded_rectangle([inset[0], inset[0], w * SS - 1 - inset[0], h * SS - 1 - inset[0]], radius=r - inset[0], fill=255)
    d.rounded_rectangle([inset[1], inset[1], w * SS - 1 - inset[1], h * SS - 1 - inset[1]], radius=r - inset[1], fill=0)
    return big.resize((w, h), Image.LANCZOS)


def decor(w, h, scale):
    """只跟尺寸有关的图层：外形、边缘带、发丝描边、高光、顶部光泽"""
    big = Image.new('L', (w * SS, h * SS), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], radius=h * SS // 2, fill=255)
    mask = big.resize((w, h), Image.LANCZOS)
    black = Image.new('L', (w, h), 0)
    edge = mask.point(lambda v: 255 - v).filter(ImageFilter.GaussianBlur(0.17 * h))
    edge = Image.composite(edge.point(lambda v: min(255, int(v * 1.9))), black, mask)
    px = max(1, round(scale)) * SS
    hair = _ring(w, h, (0, px))
    ring = _ring(w, h, (px, px * 2))
    gy = Image.linear_gradient('L').resize((w, h))                       # 上 0 → 下 255
    gx = Image.linear_gradient('L').rotate(90, expand=True).resize((w, h))  # 左 0 → 右 255
    diag = Image.blend(gy, gx, 0.35)                                     # 左上 0 → 右下 255，偏重纵向
    tl = diag.point(lambda v: int(min(255, max(0, (185 - v) * 1.6))))    # 左上高光
    br = diag.point(lambda v: int(max(0, v - 160) * 0.8))                # 右下弱反光
    spec = Image.composite(_add(tl, br), black, ring)
    sheen = Image.new('L', (w, h), 0)
    ImageDraw.Draw(sheen).ellipse([w * 0.12, -h * 0.55, w * 0.88, h * 0.42], fill=255)
    sheen = Image.composite(sheen.filter(ImageFilter.GaussianBlur(h * 0.18)).point(lambda v: int(v * 0.16)), black, mask)
    return {'mask': mask, 'edge': edge, 'hair': hair, 'spec': spec, 'sheen': sheen, **_liquid_decor(w, h, scale, mask, gx, gy)}


def _pill(w, h, inset):
    """SS 倍大小的胶囊形（往里缩 inset 个超采样像素）"""
    big = Image.new('L', (w * SS, h * SS), 0)
    i = round(inset)
    ImageDraw.Draw(big).rounded_rectangle([i, i, w * SS - 1 - i, h * SS - 1 - i], radius=max(1, h * SS // 2 - i), fill=255)
    return big


def _pill1(w, h, inset):
    """原尺寸的胶囊形（模糊的那几层用，不用超采样）"""
    im = Image.new('L', (w, h), 0)
    i = inset
    ImageDraw.Draw(im).rounded_rectangle([i, i, w - 1 - i, h - 1 - i], radius=max(1, h / 2 - i), fill=255)
    return im


def _liquid_decor(w, h, scale, mask, gx, gy):
    """
    白底的 Liquid Glass：一根有光泽的实心玻璃棒（像产品渲染图那样，亮的高光挨着暗的边，对比强才有光泽）。从外往里：
    最外一圈细暗边 → 一道偏暗的灰带（玻璃的厚度，折射着暗一点的四周）→ 一条锐利的白高光（整圈都有，上沿和左上最亮）→
    往中间柔和地亮下去；中间（core）比纸稍灰，上半截罩一层很淡的光泽。两端一点点冷暖色散。
    锐利的线在超采样图上画；本来就要模糊的那几层直接按原尺寸画（胶囊出现、收起时每帧尺寸都在变，这里要快）
    """
    S2 = 2                                                # 线只要两倍超采样就够锐（四倍太慢：胶囊出现、收起时每帧都要重画）
    def pill(inset):
        big = Image.new('L', (w * S2, h * S2), 0)
        ImageDraw.Draw(big).rounded_rectangle([inset, inset, w * S2 - 1 - inset, h * S2 - 1 - inset], radius=max(1, h * S2 / 2 - inset), fill=255)
        return big
    down = lambda im: im.resize((w, h), Image.BILINEAR)
    U = h * S2
    hi = max(1.3 * scale * S2, 0.034 * U) / U             # 高光线的粗细（至少 1.3 像素）
    p = {k: pill(k * U) for k in (0.022, 0.060, 0.060 + hi, 0.060 + hi * 2.2)}
    ring = lambda a, b: down(ImageChops.subtract(p[a], p[b]))
    dark_band = ring(0.022, 0.060).filter(ImageFilter.GaussianBlur(0.012 * h))
    light = Image.blend(gy, gx, 0.25)                     # 左上 0 → 右下 255
    spec = ImageChops.multiply(ring(0.060, 0.060 + hi), light.point(lambda v: int(255 - v * 0.35)))          # 整圈，左上最亮
    spec2 = ImageChops.multiply(ring(0.060 + hi, 0.060 + hi * 2.2), gy.point(lambda v: int(max(0, min(255, (v - 150) * 3)))))   # 下沿再叠一道
    q = lambda k: _pill1(w, h, k * h)
    black = Image.new('L', (w, h), 0)
    inner = ImageChops.subtract(q(0.06 + hi), q(0.22)).filter(ImageFilter.GaussianBlur(0.05 * h))   # 高光往里柔和地亮下去
    core = q(0.12)
    gloss = Image.new('L', (w, h), 0)                                                            # 上半截一层淡淡的光泽
    ImageDraw.Draw(gloss).rounded_rectangle([0.14 * h, 0.12 * h, w - 0.14 * h, 0.48 * h], radius=0.18 * h, fill=255)
    gloss = Image.composite(gloss.filter(ImageFilter.GaussianBlur(0.07 * h)), black, core)
    rim = ImageChops.subtract(mask, q(0.16))
    belly = Image.composite(gy.point(lambda v: int(255 * max(0.0, 1 - abs(v / 255 - 0.70) / 0.18))), black, core).filter(ImageFilter.GaussianBlur(0.06 * h))
    band = ImageChops.subtract(q(0.02), q(0.12))
    ends = lambda f: ImageChops.multiply(band, gx.point(f))
    return {'rim': rim, 'belly': belly, 'dark_band': dark_band, 'spec': spec, 'spec2': spec2, 'inner': inner, 'core': core, 'gloss': gloss,
            'lft': ends(lambda v: int(max(0, 255 - v * 6))), 'rgt': ends(lambda v: int(max(0, v * 6 - 1275)))}


def _layer(color, alpha):
    im = Image.new('RGBA', alpha.size, color + (0,))
    im.putalpha(alpha)
    return im


def glass(bg, x, y, w, h, scale, d, prev_ink=None, ink=None, boost=0.0):
    """
    胶囊本体（RGBA），返回 (图层, 内容颜色 ink)

    ink：直接指定内容颜色（一排玻璃珠共用一个，不各自判断）；boost：薄雾再浓多少（选中的那颗更实一些）
    """
    if bg is None and BACKDROP:
        base = None                                                     # Mac：后面是系统的毛玻璃（NSVisualEffectView），这里只画雾、高光、描边
        lum = backdrop_lum()
    elif bg is None:
        base = Image.new('RGB', (w, h), FALLBACK)
        lum = 0.9
    else:
        base = bg.crop((x, y, x + w, y + h))
        lum = luminance(base)
        base = Image.blend(base, Image.new('RGB', (w, h), base.resize((1, 1)).getpixel((0, 0))), CLARITY)
        m = int(h * REFRACT)                                            # 边缘折射：外圈画面压进边缘
        lens = bg.crop((x - m, y - m, x + w + m, y + h + m)).resize((w, h), Image.BILINEAR)
        base = Image.composite(lens, base, d['edge'])
    if ink is None:
        ink = ink_for(lum, prev_ink)
    card = Image.new('RGBA', (w, h), (0, 0, 0, 0)) if base is None else base.convert('RGBA')
    veil = VEIL_DARK if ink >= 0.5 else VEIL_LIGHT
    veil_a = max(0.0, min(0.86, veil_strength(lum, ink) + boost))
    card.alpha_composite(_layer(veil, Image.new('L', (w, h), int(255 * veil_a))))
    card.alpha_composite(_layer((255, 255, 255) if ink > 0.5 else (90, 96, 112), d['edge'].point(lambda v: int(v * 0.16))))
    k = _smooth(0.62, 0.92, lum) if ink < 0.5 else 0.0
    card.alpha_composite(_layer((20, 24, 36), d['hair'].point(lambda v: int(v * (0.30 - 0.18 * ink) * (1 - k)))))   # 白底的细边在 _liquid 里画
    card.alpha_composite(_layer((255, 255, 255), d['spec'] if k < 0.01 else d['spec'].point(lambda v: int(v * (1 - k)))))
    card.alpha_composite(_layer((255, 255, 255), d['sheen'] if k < 0.01 else d['sheen'].point(lambda v: int(v * (1 - k)))))
    if k > 0.01:
        _liquid(card, bg, x, y, w, h, d, k)
    if base is None:
        card.putalpha(ImageChops.multiply(card.getchannel('A'), d['mask']))   # 只留画上去的，其余透出系统的毛玻璃
    else:
        card.putalpha(d['mask'])
    return card, ink


def _liquid(card, bg, x, y, w, h, d, k):
    """白底：把普通的薄玻璃换成有光泽的厚玻璃棒（见 _liquid_decor）。k = 背后多亮（越接近白纸越完整）"""
    sc = lambda img, f: img.point(lambda v: int(min(255, v * f * k)))
    if bg is not None:                                 # 边上是放大、拉弯了的背后画面
        m = int(h * 0.42)
        lens = bg.crop((x - m, y - m, x + w + m, y + h + m)).resize((w, h), Image.BILINEAR).convert('RGBA')
        lens.putalpha(sc(d['rim'], 0.6))
        card.alpha_composite(lens)
    card.alpha_composite(_layer((216, 219, 226), sc(d['mask'], 0.92)))       # 整根比纸灰：白高光才亮得出来
    card.alpha_composite(_layer((150, 156, 170), sc(d['belly'], 0.30)))      # 下半截里面再暗一点：圆柱的背光面，反光线才显得亮
    card.alpha_composite(_layer((255, 255, 255), sc(d['inner'], 0.16)))      # 高光往里柔和地亮下去
    card.alpha_composite(_layer((255, 255, 255), sc(d['gloss'], 0.62)))      # 上半截的光泽
    card.alpha_composite(_layer((150, 155, 166), sc(d['dark_band'], 0.32)))  # 厚度：偏暗的一圈灰
    card.alpha_composite(_layer((96, 176, 255), sc(d['lft'], 0.28)))         # 两端一点点色散
    card.alpha_composite(_layer((255, 196, 104), sc(d['rgt'], 0.24)))
    card.alpha_composite(_layer((255, 255, 255), sc(d['spec'], 1.0)))        # 锐利的白高光
    card.alpha_composite(_layer((255, 255, 255), sc(d['spec2'], 0.9)))
    card.alpha_composite(_layer((128, 134, 148), sc(d['hair'], 0.45)))       # 最外一圈细暗边


def shadow(mask, pad, scale):
    """柔和环境投影 + 贴近的接触投影"""
    w, h = mask.size
    base = Image.new('L', (w + pad * 2, h + pad * 2), 0)
    base.paste(mask.point(lambda v: int(v * 0.36)), (pad, pad + round(6 * scale)))
    soft = base.filter(ImageFilter.GaussianBlur(11 * scale))
    tight = Image.new('L', base.size, 0)
    tight.paste(mask.point(lambda v: int(v * 0.22)), (pad, pad + round(1.5 * scale)))
    tight = tight.filter(ImageFilter.GaussianBlur(2.2 * scale))
    return _add(soft, tight)

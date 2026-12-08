# coding: utf-8
"""
胶囊用的字体：Windows 上写的是微软雅黑 / Segoe UI 的文件名，Mac 上换成苹方 / 系统字体

苹方在 macOS 新版本里不在 /System/Library/Fonts，放在系统下载的字体资源里（路径带哈希），
所以用 CoreText 按字体名问出文件路径；问不到就用冬青黑体（Hiragino Sans GB，系统自带）。
"""

from functools import lru_cache

# Windows 字体文件名 → (Mac 上的 PostScript 名, PIL 里的字重变体；None 表示不是可变字体)
_MAP = {
    "msyhbd.ttc": "PingFangSC-Semibold",
    "msyh.ttc": "PingFangSC-Regular",
    "segoeui.ttf": "PingFangSC-Regular",
    "seguisb.ttf": "SF-Semibold",
}
_FALLBACK = "/System/Library/Fonts/Hiragino Sans GB.ttc"
_SF = "/System/Library/Fonts/SFNS.ttf"


@lru_cache(maxsize=None)
def _locate(ps_name: str):
    """PostScript 名 → (字体文件路径, ttc 里的序号)；找不到返回 None"""
    try:
        import CoreText
        from PIL import ImageFont

        font = CoreText.CTFontCreateWithName(ps_name, 12, None)
        if str(CoreText.CTFontCopyPostScriptName(font)) != ps_name:
            return None  # 系统拿了别的字体顶替：说明没有这个字体
        url = CoreText.CTFontCopyAttribute(font, CoreText.kCTFontURLAttribute)
        path = url.path() if url is not None else None
        if not path:
            return None
        if not path.lower().endswith(".ttc"):
            return path, 0
        family, style = ps_name.replace("PingFangSC", "PingFang SC").split("-")
        for i in range(64):
            try:
                f = ImageFont.truetype(path, 12, index=i)
            except OSError:
                break
            if f.getname() == (family, style):
                return path, i
    except Exception:
        pass
    return None


def truetype(win_name: str, size: int):
    """按 Windows 的字体文件名给一个 Mac 上对应的 PIL 字体；不认识的名字返回 None"""
    from PIL import ImageFont

    ps = _MAP.get(win_name)
    if ps is None:
        return None
    if ps.startswith("SF-"):
        try:
            f = ImageFont.truetype(_SF, size)
            f.set_variation_by_name(ps[3:])
            return f
        except Exception:
            ps = "PingFangSC-Semibold"
    hit = _locate(ps)
    if hit:
        return ImageFont.truetype(hit[0], size, index=hit[1])
    try:
        return ImageFont.truetype(_FALLBACK, size, index=1 if "Semibold" in ps else 0)
    except OSError:
        return None

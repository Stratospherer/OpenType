# coding: utf-8
"""
时间：在别的数字之前先认出来，统一写成 9:30（小时不补 0，分钟两位）；拿不准是不是时间的，保持说的原样

明确是时间的，直接转：
    九点半、两点一刻、十一点三刻 → 9:30、2:15、11:45
    三点十五、九点三十、八点二十五分、九点零五分、三点十五分二十秒 → 3:15、9:30、8:25、9:05、3:15:20
    识别模型自己写了阿拉伯数字的（9点30分、9点半）也一样
    （报分数、小数时小数部分是一位一位念的：8.25 说「八点二五」，不说「八点二十五」，所以两位数的分钟不会是分数）
拿不准的两种：「三点零五」（没有「分」：3:05 还是 3.05）、「八点五分」（分钟只有一位：8:05 还是 8.5 分）
    附近有时间的说法（早上、明天、周三、开会、出发……）→ 时间
    附近有打分、成绩、涨跌、价格的说法（评委打、考了、利率、涨……），或者都看不出来 → 保持中文原样，后面的数字规则也不动它；
    DeepSeek 整理时看整句话判断（实测「评委打分八点五分」→ 8.5 分、「利率三点零五」→ 3.05）；没开整理就留着中文，不会写错
明确的时间旁边是涨跌、价格的说法（股价涨了一点半）：也保持原样。只看同一小句（逗号、句号隔开就不算）
不当时间的：整点（八点）；「三点五」（点后面只有一位，是小数）；前面是「这 / 那 / 第 / 有 / 差 / 之」或者还连着数字
（这一点十分重要、第三点、百分之三点零五、IP、版本号）；「十分」当「很」用（一点十分重要）；一点半点、半信半疑、一刻钟；
后面跟着单位的（三点零五元：交给后面的数字规则写成 3.05元）
"""

import re

_CN = {'零': 0, '一': 1, '幺': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_TENS = '(?:[一二三四五]?十[一二三四五六七八九]?)'               # 十、十五、二十、三十五、五十九
_time = re.compile(rf'''
    (?:(?<=周[一二三四五六日天])|(?<=星期[一二三四五六日天])|(?<=礼拜[一二三四五六日天])     # 周三九点半：前面的「三」是星期几
      |(?<![零幺一二两三四五六七八九十百千万\d.点这那哪每第有差之]))
    (?P<h>二十[一二三四]?|十[一二三四五六七八九]?|[零一二两三四五六七八九]|\d{{1,2}})点
    (?:
        (?P<half>半)(?![点信天])
      | (?P<q>[一三])刻(?!钟)
      | (?P<m>{_TENS}|零[一二三四五六七八九]|[一二三四五六七八九]|\d{{1,2}})(?P<f>分(?![之钟]))?
        (?:(?P<s>{_TENS}|零?[一二三四五六七八九]|\d{{1,2}})秒)?
    )
''', re.X)
_UNIT_AFTER = re.compile(r'[元块毛角米克斤升度倍个%％万千百亿\d]')
_AFTER_TEN_FEN = re.compile(r'[\s，。,.!?！？、；;：:）)」”开到见前后左之的出回起去来吃上下整多以半]')   # 「三点十分」后面是这些才是时间
_ONE_DIGIT = re.compile(r'[一二三四五六七八九]|\d')
_OPEN, _CLOSE = '\ue000', '\ue001'       # 拿不准的那段先换成占位符：Unicode 私用区的两个字夹着序号

# 看前后几个字：是在说时间，还是在说数字
_NEAR_BEFORE, _NEAR_AFTER = 10, 8
_TIME_CUE = re.compile(
    r'早上|早晨|上午|中午|下午|傍晚|晚上|夜里|半夜|凌晨|今早|明早|今晚|明晚|今天|明天|后天|昨天|前天|'
    r'周[一二三四五六日天末]|星期|礼拜|[\d一二三四五六七八九十]+[号日]|'
    r'开会|会议|例会|见面|碰头|集合|出发|起飞|到达|到场|签到|落地|截止|之前|以前|以后|之后|准时|起床|上班|下班|放学|吃饭|'
    r'开始|结束|闹钟|提醒|几点|点钟|时间|航班|高铁|火车|直播|上线|发布')
_VALUE_CUE = re.compile(                                          # 涨跌、价格这类：「一点半」「三点十五」也是数，不是时间
    r'利率|汇率|收益|涨幅|跌幅|股价|价格|售价|单价|报价|指数|比例|版本|增长|下降|上涨|下跌|涨|跌|倍|块钱|美元')
_SCORE_CUE = re.compile(                                          # 打分、成绩这类：只管「八点五分」（八点二十五分不会是分数）
    r'分数|打分|评分|得分|成绩|平均|均分|满分|总分|绩点|评委|裁判|打了|给了|考了|得了|拿了|评了|打出')
_NUM_RIGHT_BEFORE = re.compile(r'[打给考得拿评]了?$')          # 紧挨着：评委打三点五分、考八点五分
_CLAUSE = re.compile(r'[，。！？；,!?;\n]')


def _num(s):
    """0～59：十五、二十、三十五、零五、五，或者阿拉伯数字"""
    if s.isdigit():
        return int(s)
    s = s.lstrip('零')
    if not s:
        return 0
    if '十' in s:
        a, _, b = s.partition('十')
        return (_CN[a] if a else 1) * 10 + (_CN[b] if b else 0)
    return _CN[s]


def _cues(m):
    """(附近有时间的说法, 附近有涨跌价格的说法, 附近有打分成绩的说法)"""
    text = m.string
    before, after = text[max(0, m.start() - _NEAR_BEFORE):m.start()], text[m.end():m.end() + _NEAR_AFTER]
    before, after = _CLAUSE.split(before)[-1], _CLAUSE.split(after)[0]    # 只看同一小句：「评委打三点五分，明天早上……」
    near = before + '\0' + after                                   # \0：前后两段别拼成一个词
    return (bool(_TIME_CUE.search(near)), bool(_VALUE_CUE.search(near)),
            bool(_SCORE_CUE.search(near) or _NUM_RIGHT_BEFORE.search(before)))


def _read(m):
    """这一段是不是时间：('time', '9:30') / ('keep', None) 保持原样、后面也不动 / ('pass', None) 不是时间，交给后面的数字规则"""
    after = m.string[m.end():m.end() + 1]
    h = _num(m['h'])
    unsure = False
    if m['half']:
        mi = 30
    elif m['q']:
        mi = 15 if m['q'] == '一' else 45
    else:
        ms, fen = m['m'], bool(m['f'])
        if not fen and not m['s'] and _ONE_DIGIT.fullmatch(ms):
            return 'pass', None                                    # 三点五、9点5：小数
        if m['s'] and not fen:
            return 'pass', None
        if not fen and _UNIT_AFTER.match(after):
            return 'pass', None                                    # 三点零五元
        if fen and ms == '十' and after and not _AFTER_TEN_FEN.match(after):
            return 'pass', None                                    # 一点十分重要
        if h == 0 and ms.startswith('零'):
            return 'pass', None                                    # 零点零五
        mi = _num(ms)
        unsure = (not fen and ms.startswith('零')) or (fen and bool(_ONE_DIGIT.fullmatch(ms)))   # 三点零五、八点五分
    if not (0 <= h <= 24 and 0 <= mi <= 59):
        return 'pass', None
    out = f'{h}:{mi:02d}'
    if m['s']:
        sec = _num(m['s'])
        if sec > 59:
            return 'pass', None
        out += f':{sec:02d}'
    is_time, is_value, is_score = _cues(m)
    if is_value and not is_time:
        return 'keep', None                                        # 股价涨了一点半
    if unsure and (is_score or not is_time):
        return 'keep', None                                        # 评委打三点五分；八点五分：看不出来，不猜
    return 'time', out


def convert_times(text):
    """时间先换成 9:30；拿不准的换成占位符（后面的数字规则就不会动它），返回 (文字, 占位符对应的原文)"""
    kept = []

    def sub(m):
        try:
            how, out = _read(m)
        except (KeyError, ValueError):
            return m.group(0)
        if how == 'time':
            return out
        if how == 'keep':
            kept.append(m.group(0))
            return f'{_OPEN}{len(kept) - 1}{_CLOSE}'                  # 私用区的字 + 阿拉伯数字：数字规则只认汉字数字，碰不到它
        return m.group(0)

    return _time.sub(sub, text), kept


def restore_times(text, kept):
    return re.sub(_OPEN + r'(\d+)' + _CLOSE, lambda m: kept[int(m.group(1))], text) if kept else text

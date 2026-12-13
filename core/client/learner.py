# coding: utf-8
"""
自动学词：文字上屏后盯着输入框；你把其中某个词改掉了，就把改后的词记进 hot.txt
（原来认错的写法记作别名，下次同样的发音直接认对）

输入框里的字只在内存里比对，不保存、不上传；只记下学到的那个词。
读不到输入框的软件（有的软件不开放）自动跳过。
"""
from __future__ import annotations

import difflib
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

from config_client import ClientConfig as Config
from . import logger

WATCH_SECONDS = 90          # 上屏后最多盯多久
POLL_SECONDS = 0.6
MAX_TEXT = 20000            # 输入框里字太多（比如整篇文档）就不盯
MARK = '# ====== 自动学到的词（你改错字时记下的，可随意删改）======'
_UNIT = re.compile(r'[一-鿿㐀-䶿]|[A-Za-z]+|\d+')
_NOISE = re.compile(r'[\s\W_]+')
_LATIN = re.compile(r'[A-Za-z0-9]')


def _norm(s):
    return (s or '').replace('\r', '').replace('\xa0', ' ')


def _word_char(c):
    return c.isascii() and c.isalnum()


def candidates(pasted, before, after):
    """
    before：上屏后输入框里的字（含 pasted）；after：你改完以后的字
    返回 (确定的, 待判断的)：
      确定的 [(新词, 原来认错的写法)]——带英文 / 数字的改动（Pair，.ctx 是改前 / 改后的上下文）
      待判断的 [(改前上下文, 改后上下文, 改前片段, 改后片段)]——纯中文的改动，交给大模型
    """
    start = before.rfind(pasted)
    if start < 0 or before == after:
        return [], []
    end = start + len(pasted)
    # 先去掉两边相同的部分，只对中间改动的地方做 diff（长文档也快）
    p = 0
    while p < min(len(before), len(after)) and before[p] == after[p]:
        p += 1
    s = 0
    while s < min(len(before), len(after)) - p and before[-1 - s] == after[-1 - s]:
        s += 1
    b, a = before[p:len(before) - s], after[p:len(after) - s]
    ops = [(i1 + p, i2 + p, j1 + p, j2 + p) for tag, i1, i2, j1, j2 in
           difflib.SequenceMatcher(None, b, a, autojunk=False).get_opcodes() if tag != 'equal']
    merged = []                                   # 中间只隔 ≤2 个相同字符、或者隔着的是同一个英文词里的字母（model → Mode）的改动，算同一处
    for e in ops:
        gap = before[merged[-1][1]:e[0]] if merged else ''
        if merged and ((e[0] - merged[-1][1] <= 2 and e[2] - merged[-1][3] <= 2) or (gap and all(map(_word_char, gap)))):
            m = merged[-1]; merged[-1] = (m[0], e[1], m[2], e[3])
        else:
            merged.append(e)
    sure, unsure = [], []
    for i1, i2, j1, j2 in merged:
        while i1 > 0 and j1 > 0 and _word_char(before[i1 - 1]) and before[i1 - 1] == after[j1 - 1]:
            i1 -= 1; j1 -= 1                      # 英文单词别从中间切开
        while i2 < len(before) and j2 < len(after) and _word_char(before[i2]) and before[i2] == after[j2]:
            i2 += 1; j2 += 1
        if i1 < start or i2 > end:                # 只看刚上屏的那段
            continue
        if (i1 and _word_char(before[i1 - 1])) or (j1 and _word_char(after[j1 - 1]))                 or (i2 < len(before) and _word_char(before[i2])) or (j2 < len(after) and _word_char(after[j2])):
            continue                              # 英文词还是从中间切开了（比如正在打字的半个词）：说不准是哪个词
        old, new = before[i1:i2].strip(), after[j1:j2].strip()
        old_c, new_c = _NOISE.sub('', old), _NOISE.sub('', new)
        if not old_c or not new_c or old_c == new_c:
            continue                              # 纯增删、只改了标点空格
        if i2 - i1 > 12 or len(new) > 16 or (i2 - i1) > len(pasted) * 0.6:
            continue                              # 改动太大，是在改写而不是纠错
        if _LATIN.search(new):
            if len(new_c) >= 2:                   # 带英文 / 数字：基本都是在改名词（GitHub、子 agent）
                sure.append(Pair(new, old, (before[max(0, i1 - 10):i2 + 10], after[max(0, j1 - 10):j2 + 10])))
        elif _CJK.search(new):
            # 纯中文的改动分不清是「认错了名词」还是「换个说法」，词的边界也说不准，交给大模型判断
            unsure.append((before[max(0, i1 - 10):i2 + 10], after[max(0, j1 - 10):j2 + 10], old, new))
    return sure, unsure


class Pair(tuple):
    """(新词, 认错的写法)，顺带记着改前 / 改后各自的上下文（ctx），给 DeepSeek 看"""
    def __new__(cls, new, old, ctx=('', '')):
        t = super().__new__(cls, (new, old))
        t.ctx = ctx
        return t


def find_corrections(pasted, before, after):
    """只返回不用大模型就能确定的改动 [(新词, 原来认错的写法)]"""
    return candidates(pasted, before, after)[0]


_CJK = re.compile(r'[一-鿿㐀-䶿]')
JUDGE_PROMPT = '''用户用语音输入了一句话，识别结果上屏后，用户手动改了几个字。判断这次修改是不是在纠正语音识别认错的「专有名词」（人名、产品名、公司简称、术语、行话等）。
- 是：给出改对后的完整词，以及原来认错的写法（都要能在对应句子里原样找到，补全成完整的词，不要只给改动的那一两个字）
- 认错的写法和改对的词读音要对得上（同音、近音，或英文名被拆成了读音相近的中文）；读音对不上的，是用户在改写，不是认错。例：「那种」改成「Agent」、「Droid」改成「DS」读音对不上，不是认错；「Type Plus」改成「Typeless」、「职类整子」改成「子 agent」是认错
- 不是（换了个普通词、改语气、改错别字但不是名词、改人称代词、缩写或展开一个词、换一种说法、把一个英文词换成另一个）：都填空
- 改对的词是常用的普通词（比如 管理员、一个、那种）的，也填空
只输出一行 JSON：{"new": "...", "old": "..."}'''


_loader = []


def _role_loader():
    """和整理共用 LLM/default.py 的配置（文件改了会自动重读）"""
    if not _loader:
        from .llm.llm_role_loader import RoleLoader
        _loader.append(RoleLoader())
    return _loader[0]


def _ask(system, user, max_tokens=60, timeout=6, usage=None):
    """
    问 DeepSeek（和整理用的是同一个默认角色），返回回答里的 JSON 对象；用不了 / 出错返回 None
    usage：传一个 dict 进来，会填上这次用掉的 token（prompt / output / cached）
    """
    import json
    try:
        from openai import OpenAI                 # 整理用的同一个库，打包版里一定有
        from .llm.llm_constants import APIConfig
        role = _role_loader().get_default_role()
        if not role.enabled or not role.api_key or role.provider in ('ollama', 'lmstudio'):
            return None
        client = OpenAI(base_url=role.api_url or APIConfig.DEFAULT_API_URLS.get(role.provider),
                        api_key=role.api_key, timeout=timeout, max_retries=1)
        resp = client.chat.completions.create(
            model=role.model, temperature=0, max_tokens=max_tokens,
            extra_body={'thinking': {'type': 'disabled'}} if role.provider in APIConfig.THINKING_OFF else None,
            messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': user}])
        u = resp.usage
        if usage is not None and u:
            usage.update(prompt=u.prompt_tokens or 0, output=u.completion_tokens or 0,
                         cached=getattr(u, 'prompt_cache_hit_tokens', None)
                         or getattr(getattr(u, 'prompt_tokens_details', None), 'cached_tokens', 0) or 0)
        text = resp.choices[0].message.content
        return json.loads(text[text.find('{'):text.rfind('}') + 1])
    except Exception as e:
        logger.debug(f'[自动学词] 大模型调用失败，跳过: {e}')
        return None


def verdict(before_ctx, after_ctx, timeout=6):
    """改动是不是在纠正认错的名词：返回 (True, (新词, 认错的写法)) / (False, None) 不是 / (None, None) 没问成（没联网、出错）"""
    ans = _ask(JUDGE_PROMPT, f'修改前：{before_ctx}\n修改后：{after_ctx}', timeout=timeout)
    if not ans:
        return None, None
    new, old = (ans.get('new') or '').strip(), (ans.get('old') or '').strip()
    if new and old and new != old and 2 <= len(new) <= 12 and new in after_ctx and old in before_ctx:
        return True, (new, old)
    return False, None


def judge(before_ctx, after_ctx, timeout=6):
    """改动是不是在纠正认错的名词：返回 (新词, 认错的写法) 或 None"""
    return verdict(before_ctx, after_ctx, timeout)[1]


HEARD_PROMPT = '''用户用语音输入了一句话，识别结果上屏后，用户手动改了几个字。判断这次修改是不是在纠正语音识别「听错」的字。
- 听错：读音相同或相近，被写成了别的字（例：「这些也都可以发行」改成「发现」、「奇微」改成「企微」），或者英文名、产品名被写成了读音相近的中文
- 是听错：new 填改对后的完整词，old 填原来认错的写法（都要能在对应句子里原样找到，补全成完整的词，不要只给改动的那一个字）；
  kind：人名、产品名、公司名、术语、行话填 "name"，普通词语填 "word"
- 不是听错（换了个说法、改语气、增删内容、改标点、改人称代词 他/她/它、改 的/得/地、读音对不上）：kind 填空字符串
只输出一行 JSON：{"kind": "word", "new": "...", "old": "..."}'''


def heard_wrong(before_ctx, after_ctx, timeout=6):
    """
    纯中文的改动是不是在纠正听错的字：返回 ('name' / 'word', 新词, 认错的写法)；不是返回 ('', '', '')；没问成（没联网、出错）返回 None
    """
    ans = _ask(HEARD_PROMPT, f'修改前：{before_ctx}\n修改后：{after_ctx}', max_tokens=80, timeout=timeout)
    if ans is None:
        return None
    kind, new, old = (str(ans.get(k) or '').strip() for k in ('kind', 'new', 'old'))
    if kind in ('name', 'word') and new and old and new != old and 2 <= len(new) <= 12 and new in after_ctx and old in before_ctx:
        return kind, new, old
    return '', '', ''


# ---------- 学之前先把关：下面这几种多半是学歪了（定期清理 hotclean.py 也按这几条查已经学到的词） ----------
_IME = re.compile(r"[a-z]+(?:'[a-z]+)+")       # 输入法还没上屏的拼音（ji'ge）
COMMON_SEEN = 4             # 认错的写法在你上屏的字里原样出现过这么多次：是你真会说的词（一个、那种），不能当认错的写法
LATIN_SOUND = 0.4           # 两边都是英文：字母像到这个程度才算听错（Deep Sick → Deepseek 0.75；Droid → DS 0.29；coding → code 0.6 靠 DeepSeek 拦）
SAID_SCAN = 400             # 数「你常说的词」时看最近多少条听写


def _spell(s):
    """读出来大概是什么音：中文换成不带声调的拼音，英文小写，只留字母和数字"""
    try:
        from pypinyin import lazy_pinyin
        s = ''.join(lazy_pinyin(s))
    except Exception:
        pass
    return re.sub(r'[^a-z0-9]', '', s.lower())


def sound_like(a, b):
    """两种写法读音有多像（0~1）：拼音 / 字母串的相似度。英文和中文之间（子 agent ← 职类整子）比不出来，别用"""
    x, y = _spell(a), _spell(b)
    return difflib.SequenceMatcher(None, x, y, autojunk=False).ratio() if x and y else 0.0


def doubt(new, old, words=(), said=None):
    """
    「改对的词 ← 认错的写法」这一对是不是学歪了：返回原因，看不出问题返回 ''
    words：热词表里已有的词（每行第一个）；said(写法)：这个写法在你上屏的字里出现过几次（不给就不查）
    """
    if _IME.search(new):
        return '是输入法还没打完的拼音'
    if not old:
        return ''
    if any(old.lower() == w.lower() for w in words if w.lower() != new.lower()):
        return f'「{old}」本身是另一个热词'
    cjk_new, cjk_old, latin_new, latin_old = bool(_CJK.search(new)), bool(_CJK.search(old)), bool(_LATIN.search(new)), bool(_LATIN.search(old))
    if new.isascii() and new.islower() and cjk_old and not latin_old and sound_like(new, old) >= 0.7:
        return '是拼音，不是词'                      # yige ← 一个
    if not cjk_new and not cjk_old and sound_like(new, old) < LATIN_SOUND:
        return '读音对不上'
    if not latin_new and not latin_old and not _sounds_alike(new, old):
        return '读音对不上'
    if said and said(old) >= COMMON_SEEN:
        return f'「{old}」是你常说的词'
    return ''


def said_counter(history_path: Path, n: int = SAID_SCAN):
    """数一个写法在最近 n 条听写的上屏文字里原样出现了几次（给 doubt 用；读一次，之后都查这一份）"""
    text = '\n'.join(r.get('out') or '' for r in _tail_history(history_path, n))
    return lambda s: text.count(s) if s else 0


def hot_words(path: Path):
    """hot.txt 里每行的第一个词"""
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    return [l.split('~~~', 1)[0].split('|', 1)[0].strip() for l in lines if l.strip() and not l.lstrip().startswith('#')]


def alias_owner(path: Path, alias: str):
    """hot.txt 里哪个词已经把 alias 当作自己的认错写法（或本身就是这个词）；没有返回 None"""
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except OSError:
        return None
    for line in lines:
        st = line.strip()
        if not st or st.startswith('#'):
            continue
        parts = [x.strip() for x in st.split('|')]
        if alias.lower() in (x.lower() for x in parts):
            return parts[0]
    return None


def add_hotword(path: Path, new: str, old: str = '', mark: str = MARK) -> bool:
    """把「新词 | 认错的写法」写进 hot.txt（或 hot-fix.txt）；新词已在就只补别名（没有别名就只加词）。返回是否改了文件"""
    lines = path.read_text(encoding='utf-8').splitlines() if path.exists() else []
    for idx, line in enumerate(lines):
        st = line.strip()
        if not st or st.startswith('#'):
            continue
        parts = [x.strip() for x in st.split('|')]
        if parts[0].lower() == new.lower():
            if not old or old.lower() in (x.lower() for x in parts):
                return False
            lines[idx] = line.rstrip() + f' | {old}'
            break
    else:
        if mark and mark not in lines:
            lines += ['', mark]
        lines.append(f'{new} | {old}' if old else new)
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return True


RECENT_RAW = 5              # 「纠错」时也参考最近几句识别原文（还没写进历史的）
RECENT_SECONDS = 1800       # 只参考半小时内的

# ---------- 「纠错」预设：选中改好的句子，找出当初认错的词 ----------
FIX_SCAN = 80               # 在最近这么多条听写里找这句话
FIX_MATCH = 0.5             # 和某条听写像到这个程度，才算找到了它的出处
FIX_HEADER = '''# 纠错记录：你用「纠错」改过的普通词（右 Ctrl + 左右键选「纠错」时记下的，可随意删改）
# 和 hot.txt 不同，这里的词不会被强制替换：识别结果里出现了右边的写法，就提醒 DeepSeek
# 「你以前把它改成过左边那个」，由它看上下文决定改不改（「原型」有时真的就是原型）
# 每行：改对的词 | 认错的写法（可以有多个，用 | 隔开）
'''

FIX_PROMPT = '''用户用语音输入了一句话：先由语音识别转成文字（识别结果），再由大模型整理后上屏（上屏文字）。用户发现有字认错了，手动改好，然后选中改好的句子（改好的文字），让你找出是哪些词被认错了。
- 只找语音识别「听错」的词：读音相同或相近被写成了别的字，英文名、产品名被拆成同音中文或拼错。改语气、增删内容、改标点、换一种说法都不算
- new 填改好后的完整词（在改好的文字里原样能找到），old 填识别结果里对应的认错写法（在识别结果里原样能找到，一字不改）；补全成完整的词，不要只给改动的那一两个字
- 一处改动里既有听错的词、又顺手改写了别的字时，只取读音对得上的那个词。例：识别结果「会上讲了城市的问题」被改成「会上主要讲了程序那块的问题」，只记 程序←城市，不要把整段当成一个词
- kind：人名、产品名、公司名、术语、英文词填 "name"；普通词语填 "word"
- 给了几条识别记录时，先判断改好的文字对应哪一条，只在那一条里找；都对不上就输出空列表
- 没有认错的词也输出空列表
只输出一行 JSON：{"fixes": [{"new": "...", "old": "...", "kind": "name"}]}'''


def _tail_history(path: Path, n: int):
    """history.jsonl 最后 n 条听写记录（不含快捷改写这类非听写记录），从旧到新"""
    import json
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            start = max(0, f.tell() - 400 * 1024)
            f.seek(start)
            lines = f.read().decode('utf-8', 'ignore').splitlines()
            if start:
                lines = lines[1:]                     # 从中间开始读的：第一行不完整
    except OSError:
        return []
    out = []
    for line in lines[-n * 2:]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get('kind') != 'edit' and (r.get('raw') or r.get('out')):
            out.append(r)
    return out[-n:]


def _likeness(sel, text):
    """选中的句子和一条听写有多像：整体相似度，或者「选中的是这条里的一段」的覆盖度（只算连续 2 个字以上的相同片段）"""
    a, b = _NOISE.sub('', sel), _NOISE.sub('', text or '')
    if not a or not b:
        return 0.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ratio = sm.ratio()
    if len(a) < 6:
        return ratio
    cover = sum(m.size for m in sm.get_matching_blocks() if m.size >= 2) / len(a)
    return max(ratio, cover * 0.9 if len(b) >= len(a) else 0.0)


def _sounds_alike(new, old):
    """
    两个中文词读音像不像：字数最多差一个、拼音相似（听错一般是一个音节对一个字；字数差多了是在改写）
    带英文的不比（英文名常被认成读音对不上字面的中文）
    """
    if _LATIN.search(new) or _LATIN.search(old):
        return True
    if abs(len(new) - len(old)) > 1:
        return False
    try:
        from pypinyin import lazy_pinyin
        p1, p2 = ' '.join(lazy_pinyin(new)), ' '.join(lazy_pinyin(old))
    except Exception:
        return True
    return difflib.SequenceMatcher(None, p1, p2).ratio() >= 0.6


class FixNote(tuple):
    """hot-fix.txt 里的一条纠错记录，混在热词列表里交给 DeepSeek：(认错的写法, 改对的词, 0)"""
    is_fix = True

    def __new__(cls, old, new):
        return super().__new__(cls, (old, new, 0.0))


class WordLearner:
    def __init__(self, base_dir):
        self.path = Path(base_dir) / 'hot.txt'
        self.fix_path = Path(base_dir) / 'hot-fix.txt'
        self._fix_cache = (None, [])              # (hot-fix.txt 的修改时间, [(认错写法, 改对的词)])
        self._gen = 0
        self._lock = threading.Lock()
        self._undo = None
        self.readable = {}                        # 应用 → 能不能读到输入框
        self._recent = deque(maxlen=RECENT_RAW)   # (时间, 识别原文)，只在内存里
        self._watching = None                     # 正在盯着输入框的那一次（gen）；没在盯是 None
        self._wake = threading.Event()            # 叫醒盯梢的线程马上读一次（按回车时）
        self._flush_req = None                    # 读完了就 set 的那个 Event

    def practice(self, raw: str) -> None:
        """新手引导的「纠错」一步：放一句假装刚认错的识别原文（只在内存里），让你改对了选「纠错」试一次"""
        self._recent.append((time.time(), raw.strip()))

    def watching(self) -> bool:
        """（钩子线程里调用，要快）是不是正盯着某个输入框"""
        return self._watching is not None and self._watching == self._gen

    def flush(self, timeout: float = 0.15) -> None:
        """（别的线程调用）按了回车、还没放给软件：叫盯梢的线程马上读一次输入框，读完或者等够 timeout 秒就返回"""
        done = threading.Event()
        self._flush_req = done
        self._wake.set()
        done.wait(timeout)

    def stop_watching(self) -> None:
        """开始新一次录音时调用：上一句的盯梢收尾（接下来的改动是这次上屏 / 改写造成的，不是你在纠错）"""
        with self._lock:
            self._gen += 1

    def watch(self, pasted: str, app: str, raw: str = '') -> None:
        """刚上屏后调用：在后台盯着输入框（新的一句上屏时，上一次盯梢自动收尾）"""
        if raw:
            self._recent.append((time.time(), raw))
        if sys.platform not in ('win32', 'darwin') or not getattr(Config, 'learn_words', True) or not (pasted or '').strip():
            return
        with self._lock:
            self._gen += 1
            gen = self._gen
        threading.Thread(target=self._run, args=(gen, _norm(pasted), app or '未知'), name='WordLearner', daemon=True).start()

    def _run(self, gen, pasted, app):
        try:
            from .uia import Uia
            uia = Uia()
        except Exception as e:
            logger.debug(f'[自动学词] UI Automation 不可用: {e}')
            return
        el = None
        try:
            before = ''
            for _ in range(6):                    # 应用处理粘贴需要一点时间
                time.sleep(0.3)
                if el is None:
                    el = uia.focused()
                before = _norm(el.text()) if el else ''
                if pasted in before:
                    break
            # 「这个应用能不能读」只看读不读得到字；读到了但没找到这句（比如弹窗输出、焦点不在输入框）不算读不了
            can_read = bool(before.strip())
            if can_read or app not in self.readable:
                if self.readable.get(app) != can_read:
                    logger.info(f"[自动学词] {app}: {'能读到输入框' if can_read else '读不到输入框，这个应用里不会自动学词'}")
                self.readable[app] = can_read
            if not can_read or pasted not in before or len(before) > MAX_TEXT:
                return
            last, deadline = before, time.time() + WATCH_SECONDS
            self._watching = gen
            while time.time() < deadline and gen == self._gen:
                self._wake.wait(POLL_SECONDS)     # 平时隔一会儿读一次；按了回车（flush）马上读
                self._wake.clear()
                req, self._flush_req = self._flush_req, None
                try:
                    txt = _norm(el.text())
                except Exception:
                    break
                finally:
                    if req:
                        req.set()                 # 读完了：回车可以放给软件了
                if not txt.strip() or difflib.SequenceMatcher(None, before, txt, autojunk=False).quick_ratio() < 0.6:
                    break                         # 清空了（多半是发出去了），或者改得面目全非
                last = txt
                cur = uia.focused()
                moved = cur is None or not uia.same(cur, el)
                if cur:
                    cur.close()
                if moved:
                    break                         # 你点到别处去了：以离开前的样子为准
            if self._watching == gen:
                self._watching = None
            sure, unsure = candidates(pasted, before, last)
            if not sure and not unsure:
                return
            said, words = said_counter(self.path.parent / 'dashboard' / 'history.jsonl'), hot_words(self.path)
            picked = []
            for pair in sure[:3]:                 # 带英文的：先自己查，再问 DeepSeek（缩写、换说法它分得出来）；没问成就按自己查的
                why = doubt(*pair, words, said)
                ok, got = (verdict(*pair.ctx) if Config.llm_enabled and not why else (None, None))
                if why or ok is False:
                    logger.info(f'[自动学词] 不记「{pair[1]}」→「{pair[0]}」：{why or "DeepSeek 看了说不是认错"}')
                    continue
                picked.append(got or pair)
            if Config.llm_enabled:                # 纯中文的：DeepSeek 说是听错了才记——专有名词进 hot.txt（强制换），普通词进 hot-fix.txt（只提醒 DeepSeek）
                for b, a, old0, new0 in unsure[:2]:
                    got = heard_wrong(b, a)
                    if got is None:
                        logger.debug(f'[自动学词] 「{old0}」→「{new0}」没问成 DeepSeek，跳过')
                        continue
                    kind, new, old = got
                    why = ('DeepSeek 看了说不是听错' if not kind else '读音对不上' if not _sounds_alike(new, old)
                           else doubt(new, old, words, said) if kind == 'name' else '')
                    if why:
                        logger.info(f'[自动学词] 不记「{old or old0}」→「{new or new0}」：{why}')
                        continue
                    picked.append((new, old, kind))
            for new, old, *kind in picked[:3]:
                self._learn(new, old, (kind or ['name'])[0])
        except Exception as e:
            logger.debug(f'[自动学词] 出错（不影响使用）: {e}')
        finally:
            if self._watching == gen:
                self._watching = None
            if el:
                el.close()
            uia.close()

    def _save(self, new, old='', path=None, batch=None):
        """
        写进 hot.txt（或 path 指定的 hot-fix.txt），并记下撤销用的旧内容；返回是否改了文件
        batch：传一个列表进来，这次写入记到里面（一次纠错记了几个词，撤销时一起撤）
        """
        path = path or self.path
        with self._lock:
            fix = path == self.fix_path
            if fix and not path.exists():
                path.write_text(FIX_HEADER, encoding='utf-8')
            prev = path.read_text(encoding='utf-8') if path.exists() else ''
            if not add_hotword(path, new, old, mark=None if fix else MARK):
                return False
            step = (path, prev, path.read_text(encoding='utf-8'))
            if batch is None:
                self._undo = [step]
            else:
                batch.append(step)
                self._undo = list(batch)
        return True

    def learn_fix(self, selection: str, usage=None):
        """
        「纠错」：selection 是你改好的句子。在最近的听写里找到它的出处，让 DeepSeek 找出认错的词并记下来
        Returns: (状态, [(新词, 认错写法, 'hot' / 'fix', 是否改了文件)])
                 状态：'saved' 记了 / 'nothing' 没看出改了哪个词 / 'no_source' 找不到出处
        """
        sel = _norm(selection).strip()
        recs = _tail_history(Path(self.path.parent) / 'dashboard' / 'history.jsonl', FIX_SCAN)
        now = time.time()
        recs += [{'raw': r, 'out': ''} for t, r in self._recent if now - t < RECENT_SECONDS
                 and not any(r == x.get('raw') for x in recs)]
        if not recs:
            return 'no_source', []
        scored = sorted(((max(_likeness(sel, r.get('out')), _likeness(sel, r.get('raw'))), i)
                         for i, r in enumerate(recs)), reverse=True)
        best, idx = scored[0]
        if best >= FIX_MATCH:
            pick = [recs[idx]]
            core, shown = _NOISE.sub('', sel), _NOISE.sub('', pick[0].get('out') or pick[0].get('raw') or '')
            if core and core in shown:
                return 'nothing', []                 # 和当初上屏的一模一样：没改过
        else:
            pick = recs[-3:]                          # 对不上哪一条：给最近几条，让大模型自己找
        listing = '\n'.join(f'{n + 1}. 识别结果：{r.get("raw", "")}' + (f'\n   上屏文字：{r["out"]}' if r.get('out') else '')
                            for n, r in enumerate(pick))
        ans = _ask(FIX_PROMPT, f'识别记录：\n{listing}\n\n改好的文字：{sel}', max_tokens=200, timeout=10, usage=usage)
        raws = [r.get('raw') or '' for r in pick]
        fixes, words, said = [], hot_words(self.path), said_counter(Path(self.path.parent) / 'dashboard' / 'history.jsonl')
        for f in (ans or {}).get('fixes') or []:
            new, old = str(f.get('new') or '').strip(), str(f.get('old') or '').strip()
            if (not new or not old or new == old or len(new) > 16 or len(old) > 16 or new not in sel
                    or not any(old in r for r in raws) or not _sounds_alike(new, old)):
                logger.info(f'[纠错] 不记「{old}」→「{new}」：对不上原文或读音')
                continue
            where = 'hot' if f.get('kind') == 'name' or _LATIN.search(new) else 'fix'
            why = where == 'hot' and doubt(new, old, words, said)     # hot-fix.txt 里的只是提醒 DeepSeek，不强制替换，不用这么严
            if why:
                logger.info(f'[纠错] 不记「{old}」→「{new}」：{why}')
                continue
            fixes.append((new, old, where))
        if not fixes:
            if best < FIX_MATCH and _LATIN.search(sel) and not _CJK.search(sel) and len(sel) <= 24 and '\n' not in sel:
                fixes = [(sel, '', 'hot')]           # 选的是一个英文名、又找不到出处：只加这个词
            else:
                return ('nothing' if best >= FIX_MATCH else 'no_source'), []
        batch, saved = [], []
        for new, old, where in fixes[:4]:
            if where == 'hot' and old:
                owner = alias_owner(self.path, old)
                if owner and owner.lower() != new.lower():
                    logger.info(f'[纠错] 「{old}」已经是「{owner}」的认错写法，不再记给「{new}」')
                    old = ''
            changed = self._save(new, old, path=self.path if where == 'hot' else self.fix_path, batch=batch)
            saved.append((new, old, where, changed))
            logger.info(f'[纠错] 「{old}」→「{new}」记进 {"hot.txt" if where == "hot" else "hot-fix.txt"}'
                        + ('' if changed else '（之前就有）'))
        return 'saved', saved

    def fix_notes(self, text: str):
        """识别结果里出现了 hot-fix.txt 记过的认错写法：返回 [FixNote]，交给 DeepSeek 参考"""
        try:
            mtime = self.fix_path.stat().st_mtime
        except OSError:
            return []
        if self._fix_cache[0] != mtime:
            pairs = []
            for line in self.fix_path.read_text(encoding='utf-8').splitlines():
                parts = [x.strip() for x in line.split('|')]
                if len(parts) >= 2 and parts[0] and not parts[0].startswith('#'):
                    pairs += [(old, parts[0]) for old in parts[1:] if old]
            self._fix_cache = (mtime, pairs)
        return [FixNote(old, new) for old, new in self._fix_cache[1] if old in text][:8]

    def _learn(self, new, old, kind='name'):
        """kind：'name' 记进 hot.txt（以后强制换成它）；'word' 是普通词，记进 hot-fix.txt（以后只提醒 DeepSeek，由它看上下文决定改不改）"""
        fix = kind == 'word'
        if not self._save(new, old, path=self.fix_path if fix else None):
            return
        logger.info(f'[自动学词] 记住了「{new}」（之前认成「{old}」）' + ('，记进 hot-fix.txt' if fix else ''))
        from .capsule import get_capsule
        get_capsule().notice(f'已记住：{new}', kind='info', seconds=2.0)

    def undo(self) -> bool:
        """撤销最近一次学到的词（hot.txt 之后被手动改过就不动）"""
        with self._lock:
            steps, self._undo = self._undo or [], None
            done = False
            for path, prev, written in reversed(steps):   # 一次纠错可能写了好几次：倒着撤
                if not path.exists() or path.read_text(encoding='utf-8') != written:
                    break                                  # 之后被手动改过：到这里为止
                path.write_text(prev, encoding='utf-8')
                done = True
        return done

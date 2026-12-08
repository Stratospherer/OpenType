# coding: utf-8
"""
定期清理自动学到的热词：学歪了的自动删掉，记在 hot-clean.json 里，后台「热词」页能一键恢复；恢复过的以后不再删

只查 hot.txt 里「自动学到的词」那一段（你自己写的、在后台加的都不动）。两道关：
1. 和学词时同一套检查（learner.doubt）：输入法拼音、认错的写法读音对不上 / 是另一个热词 / 是你常说的词
2. 没让 DeepSeek 看过的那几行，发过去问哪些学歪了（问两遍，两遍都这么说才删；看过的记下来，下次不再问）
认错的写法不对：只删那个写法，词留着；词本身不对（半个单词、拼音、一句话）：整行删
客户端启动 1 分钟后查一次，之后每天一次
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from . import logger
from .learner import MARK, doubt, hot_words, said_counter, _ask, _IME

CLEAN_FILE = 'hot-clean.json'
FIRST_DELAY = 60
EVERY = 24 * 3600
KEEP_DAYS = 30              # 删掉的记录留多久（这段时间里都能恢复）
REVIEW_MAX = 40             # 一次最多让 DeepSeek 看几行

REVIEW_PROMPT = '''下面是语音输入软件自动学到的热词，每行「编号. 改对的词 ← 认错的写法」（没有认错写法的只有词）。热词会强制替换：识别结果里出现读音像认错写法的字，就换成改对的词。
只找明显学歪了的：
- 认错的写法和改对的词读音完全对不上：用户当时是在改写、换说法、缩写，不是语音识别听错了（例：Agent ← 那种、DS ← Droid）→ drop 填 "alias"
- 改对的词不像一个词：半个单词、输入法拼音、一整句话、带「的」的短语、常用的普通词（例：ode Mode、ji'ge、Mac的环境、管理员）→ drop 填 "word"
同音、近音的都是正常的认错，要留着（例：会话 ← 绘画、企微 ← 奇微、Grok bot ← Rockbot、子 agent ← 职类整子、Skill OPT ← Scale OPT）；认错的写法本身是个常用词也没关系
拿不准的不要列出来
只输出一行 JSON：{"bad": [{"n": 编号, "drop": "alias", "why": "十个字以内的原因"}]}'''


def _parse(line):
    parts = [x.strip() for x in line.split('~~~', 1)[0].split('|')]
    return parts[0], [a for a in parts[1:] if a]


def _join(word, aliases):
    return ' | '.join([word] + aliases)


class HotCleaner:
    def __init__(self, app):
        self.app = app
        base = Path(app.base_dir)
        self.hot, self.file = base / 'hot.txt', base / CLEAN_FILE
        self.history = base / 'dashboard' / 'history.jsonl'
        self._lock = threading.Lock()

    # ---------- hot-clean.json：{removed: [{id, ts, word, alias, why}], reviewed: [行], kept: [[词, 写法]]} ----------
    def _load(self):
        try:
            d = json.loads(self.file.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            d = {}
        return {'removed': d.get('removed') or [], 'reviewed': d.get('reviewed') or [], 'kept': d.get('kept') or []}   # removed 里整行删的还带着 line（原文）

    def _store(self, d):
        cut = time.time() - KEEP_DAYS * 86400
        d['removed'] = [r for r in d['removed'] if r.get('ts', 0) >= cut]
        tmp = self.file.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        os.replace(tmp, self.file)

    def recent(self):
        """给后台看：最近删掉的（新的在前）"""
        return [{k: r.get(k) for k in ('id', 'ts', 'word', 'alias', 'why')} for r in reversed(self._load()['removed'])][:30]

    # ---------- 定期跑 ----------
    def start(self):
        threading.Thread(target=self._loop, name='HotClean', daemon=True).start()

    def _loop(self):
        time.sleep(FIRST_DELAY)
        while True:
            try:
                self.run()
            except Exception as e:
                logger.warning(f'[清理热词] 出错（不影响使用）: {e}')
            time.sleep(EVERY)

    def run(self, ask=True):
        """查一遍；返回这次删掉的 [(词, 写法 或 '', 原因)]。ask=False 不问 DeepSeek（测试用）"""
        with self._lock, self.app.learner._lock:
            raw = self.hot.read_bytes() if self.hot.exists() else b''
            nl = '\r\n' if b'\r\n' in raw else '\n'
            lines = raw.decode('utf-8').replace('\r\n', '\n').split('\n')
            try:
                start = next(i for i, l in enumerate(lines) if l.strip() == MARK) + 1
            except StopIteration:
                return []
            end = next((i for i in range(start, len(lines)) if lines[i].lstrip().startswith('# ======')), len(lines))
            d = self._load()
            kept = {(w.lower(), a.lower()) for w, a in d['kept']}
            words, said = hot_words(self.hot), said_counter(self.history)
            gone = []                             # (词, 写法, 原因, 整行原文)；写法为 '' = 整行删
            rows = {}                             # 行号 → (词, [写法])
            for i in range(start, end):
                st = lines[i].strip()
                if not st or st.startswith('#'):
                    continue
                word, aliases = _parse(st)
                if _IME.search(word) and (word.lower(), '') not in kept:
                    gone.append((word, '', '是输入法还没打完的拼音', st)); rows[i] = None; continue
                keep = []
                for a in aliases:
                    why = (word.lower(), a.lower()) not in kept and doubt(word, a, words, said)
                    if why:
                        gone.append((word, a, why, ''))
                    else:
                        keep.append(a)
                rows[i] = (word, keep)
            if ask:
                gone += self._review(lines, rows, d, kept)
            if not gone:
                self._store(d)
                return []
            for i, row in rows.items():
                lines[i] = None if row is None else _join(*row)
            lines = [l for l in lines if l is not None]
            self.hot.write_bytes(nl.join(lines).encode('utf-8'))
            now = time.time()
            for n, (word, alias, why, line) in enumerate(gone):
                d['removed'].append({'id': f'{int(now * 1000)}-{n}', 'ts': now, 'word': word, 'alias': alias, 'why': why, 'line': line})
                logger.info(f'[清理热词] 删掉 ' + (f'「{word}」的认错写法「{alias}」' if alias else f'「{word}」') + f'：{why}')
            self._store(d)
        self._refresh()
        return [g[:3] for g in gone]

    def _review(self, lines, rows, d, kept):
        """没看过的行交给 DeepSeek；它说学歪了的，在 rows 里改掉，返回 [(词, 写法, 原因)]"""
        seen = set(d['reviewed'])
        todo = [(i, row) for i, row in rows.items() if row and _join(*row) not in seen][:REVIEW_MAX]
        if not todo:
            return []
        listing = '\n'.join(f'{n + 1}. {w}' + (f' ← {"、".join(al)}' if al else '') for n, (_, (w, al)) in enumerate(todo))
        # 问两遍，两遍都说学歪了的才删（实测同一张表问两遍，结果会差一两条）
        answers = [_ask(REVIEW_PROMPT, listing, max_tokens=400, timeout=20) for _ in range(2)]
        if any(x is None for x in answers):
            return []                             # 没问成：下次再问
        second = {(str(b.get('n')), b.get('drop')) for b in answers[1].get('bad') or []}
        out = []
        for b in answers[0].get('bad') or []:
            if (str(b.get('n')), b.get('drop')) not in second:
                continue
            try:
                i, (word, aliases) = todo[int(b.get('n')) - 1]
            except (TypeError, ValueError, IndexError):
                continue
            why = str(b.get('why') or 'DeepSeek 看了觉得学歪了')[:20]
            if b.get('drop') == 'word' and (word.lower(), '') not in kept:
                out += [(word, '', why, _join(word, aliases))]
                rows[i] = None
            elif aliases:
                drop = [a for a in aliases if (word.lower(), a.lower()) not in kept]
                out += [(word, a, why, '') for a in drop]
                rows[i] = (word, [a for a in aliases if a not in drop])
        now = {_join(*row) for row in rows.values() if row}          # 看过的：只记还在表里的行（改过的那行按改完的样子记）
        d['reviewed'] = sorted((seen | {_join(*row) for _, row in todo}) & now | {_join(*rows[i]) for i, _ in todo if rows[i]})
        return out

    # ---------- 恢复 ----------
    def restore(self, rid):
        """把删掉的一条放回 hot.txt「自动学到的词」那段，记成你要留着的（以后不再删）；返回 (词, 写法)，找不到返回 None"""
        from .learner import add_hotword
        with self._lock, self.app.learner._lock:
            d = self._load()
            r = next((x for x in d['removed'] if x.get('id') == rid), None)
            if not r:
                return None
            word, aliases = _parse(r['line']) if r.get('line') else (r['word'], [r.get('alias') or ''])
            for a in aliases or ['']:
                add_hotword(self.hot, word, a, mark=MARK)
            d['removed'] = [x for x in d['removed'] if x is not r]
            d['kept'].append([r['word'], r.get('alias') or ''])
            self._store(d)
        logger.info(f'[清理热词] 恢复了「{r["word"]}」' + (f'的认错写法「{r["alias"]}」' if r.get('alias') else ''))
        return r['word'], r.get('alias') or ''

    def _refresh(self):
        try:
            self.app.hotword._load_hot()
        except Exception:
            pass
        threading.Thread(target=self.app.history.export, name='HistoryExport', daemon=True).start()

"""
后台「设置」里粘贴的 API Key 是哪家的、连哪个接口、用哪个模型：先看 Key 的样子，再真的连一次

- DeepSeek：sk- 加 32 位十六进制 → 用 LLM/default.py 里写的
- 豆包（火山方舟）：ark- 开头（老的是一串 UUID）
- 元宝 / 腾讯混元（腾讯 TokenHub）：sk- 加 48 位字母数字
不是 DeepSeek 的，存进 settings.json 的 llm_api：盖在 default.py 的 provider / api_url / model / Key 上，提示词照用 default.py 的。
别家的模型也能手写 llm_api（后台「用别家的模型」给 AI 助手的那段话，就是让它写这一项）：
    "llm_api": {"provider": "openai", "api_url": "https://…/v1", "model": "…", "key_env": "放 Key 的环境变量名"}
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Vendor:
    id: str               # 也当 provider 用（llm_constants 里有它的默认地址、超时）
    name: str
    env: str              # .env 里放 Key 的变量名
    url: str              # '' = 用 default.py 里的
    models: tuple         # 按顺序试，第一个能用的就用它（豆包的模型要在控制台开通，各人开的不一样）；空 = 用 default.py 里的
    console: str          # 去哪建 Key、充值、开通模型


VENDORS = {
    'deepseek': Vendor('deepseek', 'DeepSeek', 'DEEPSEEK_API_KEY', '', (), 'platform.deepseek.com'),
    'volcengine': Vendor('volcengine', '豆包', 'ARK_API_KEY', 'https://ark.cn-beijing.volces.com/api/v3',
                         ('doubao-seed-2-1-lite-260915', 'doubao-seed-2-0-lite-260428', 'doubao-seed-2-1-turbo-260628'), 'console.volcengine.com/ark'),
    'tokenhub': Vendor('tokenhub', '元宝（腾讯混元）', 'TOKENHUB_API_KEY', 'https://tokenhub.tencentmaas.com/v1',
                       ('hy4-flash', 'hy4'), 'console.cloud.tencent.com/tokenhub'),
}
_FORMS = (
    (re.compile(r'^sk-[0-9a-f]{32}$'), 'deepseek'),
    (re.compile(r'^ark-[0-9a-z-]{20,80}$', re.I), 'volcengine'),
    (re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I), 'volcengine'),
    (re.compile(r'^sk-[A-Za-z0-9]{48}$'), 'tokenhub'),
)
_PROVIDER = re.compile(r'^[a-z][a-z0-9_]{1,30}$')
_ENV = re.compile(r'^[A-Z][A-Z0-9_]{1,60}$')


_SEEN = {}            # (provider, 地址, 配的模型名) → 接口回复里说的模型名；后台「整理」那一行只显示它，没回过就不显示模型名


def remember(role, reported: str) -> None:
    if reported and isinstance(reported, str) and len(reported) <= 120:
        _SEEN[(role.provider, role.api_url or '', role.model)] = reported


def seen(role) -> str:
    return _SEEN.get((role.provider, role.api_url or '', role.model), '') if role else ''


def detect(key: str) -> list:
    """看 Key 的样子是哪家的（可能不止一家）；认不出返回空"""
    return [v for rx, v in _FORMS if rx.match(key)]


def mask(key: str) -> str:
    """sk-239f**********78c4：认得出是哪个 Key，又看不出完整的"""
    return key[:6] + '*' * 10 + key[-4:] if len(key) >= 16 else '*' * len(key)


def clean_api(v):
    """settings.json 里的 llm_api：格式对就返回它，不对（手写错了）返回 None，照用 default.py"""
    if not isinstance(v, dict) or not v:
        return None
    p, m, u, e = (v.get(k) for k in ('provider', 'model', 'api_url', 'key_env'))
    if not (isinstance(p, str) and _PROVIDER.match(p) and isinstance(m, str) and m.strip() and 0 < len(m) <= 120
            and isinstance(u if u is not None else '', str) and (not u or re.match(r'^https?://', u))
            and isinstance(e if e is not None else '', str) and (not e or _ENV.match(e))):
        return None
    return {'provider': p, 'model': m.strip(), 'api_url': u or '', 'key_env': e or ''}


def _n(name: str) -> str:
    """名字后面接中文：英文名后空一格（DeepSeek 说…；豆包说…）"""
    return name + ' ' if name[-1:].isascii() else name


def _redact(text: str, key: str) -> str:
    text = text.replace(key, '<Key>') if key else text
    return re.sub(r'\b(sk|ark)-[A-Za-z0-9-]{12,}', r'\1-…', text)


def _short(e) -> str:
    body = getattr(e, 'body', None)
    msg = body.get('message') if isinstance(body, dict) else None
    if not msg and isinstance(body, dict) and isinstance(body.get('error'), dict):
        msg = body['error'].get('message')
    return str(msg or getattr(e, 'message', '') or e)[:160]


def ping(provider: str, url: str, model: str, key: str, name: str = '', console: str = '') -> dict:
    """真的问一句（几个 token）：{'ok': True, 'secs': 1.4} 或 {'ok': False, 'kind': …, 'error': 给人看的一句}"""
    import openai
    from .llm_constants import APIConfig
    name = name or provider
    try:
        t0 = time.time()
        client = openai.OpenAI(base_url=url or APIConfig.DEFAULT_API_URLS.get(provider), api_key=key, timeout=15, max_retries=0)
        resp = client.chat.completions.create(model=model, messages=[{'role': 'user', 'content': '你好'}], max_tokens=8,
                                              extra_body={'thinking': {'type': 'disabled'}} if provider in APIConfig.THINKING_OFF else None)
        return {'ok': True, 'secs': round(time.time() - t0, 1), 'reported': getattr(resp, 'model', '') or ''}
    except openai.AuthenticationError:
        return {'ok': False, 'kind': 'auth', 'error': f'{_n(name)}说这个 Key 不对'}
    except openai.NotFoundError as e:
        why = _redact(_short(e), key)
        if 'NotOpen' in str(getattr(e, 'body', '')) or 'activate' in why:
            return {'ok': False, 'kind': 'model', 'error': f'模型 {model} 还没开通：去 {console or name} 开通'}
        return {'ok': False, 'kind': 'model', 'error': f'{_n(name)}找不到模型 {model}（{why}）'}
    except openai.RateLimitError:
        return {'ok': False, 'kind': 'rate', 'error': f'{_n(name)}说请求太多或额度用完了，等一下再试'}
    except openai.APIConnectionError:                       # 含超时
        return {'ok': False, 'kind': 'net', 'error': f'连不上 {name}：检查一下网络或代理'}
    except openai.APIStatusError as e:
        if e.status_code == 402 or re.search(r'balance|overdue|余额|欠费', _short(e), re.I):
            return {'ok': False, 'kind': 'balance', 'error': f'{_n(name)}账户余额不够：去 {console or name} 充值'}
        return {'ok': False, 'kind': 'other', 'error': f'{_n(name)}报错（{e.status_code}）：{_redact(_short(e), key)}'}
    except Exception as e:
        return {'ok': False, 'kind': 'other', 'error': f'连 {name} 出错：{_redact(str(e), key)[:160]}'}


def connect(vendor: Vendor, key: str, default_model: str = '') -> dict:
    """按这家的模型顺序试，第一个连通的就用；结果里带上试的是哪个地址、哪个模型（排查要用）"""
    from .llm_constants import APIConfig
    url = vendor.url or APIConfig.DEFAULT_API_URLS.get(vendor.id, '')
    r = {}
    for model in vendor.models or (default_model or 'deepseek-flash',):
        r = ping(vendor.id, url, model, key, vendor.name, vendor.console)
        r.update(vendor=vendor.id, name=vendor.name, url=url, model=model, env=vendor.env)
        if r['ok'] or r['kind'] != 'model':                # 模型没开通才换下一个；Key 不对、连不上，换模型也没用
            break
    return r

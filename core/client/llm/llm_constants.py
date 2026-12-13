"""
LLM 常量配置

集中管理所有魔法数字、默认值和配置常量
"""

class ContextConstants:
    """估算 token 数用的常量"""
    CHARS_PER_TOKEN_CN = 1.5      # 中文字符：约 1.5 字符 = 1 token
    CHARS_PER_TOKEN_EN = 4.0      # 英文字符：约 4 字符 = 1 token
    CN_CHAR_START = '\u4e00'
    CN_CHAR_END = '\u9fff'


class APIConfig:
    """API 提供商配置"""

    # 默认 API URL
    DEFAULT_API_URLS = {
        'ollama': 'http://127.0.0.1:11434',
        'lmstudio': 'http://127.0.0.1:1234/v1',
        'openai': 'https://api.openai.com/v1',
        'deepseek': 'https://api.deepseek.com/v1',
        'moonshot': 'https://api.moonshot.cn/v1',
        'zhipu': 'https://open.bigmodel.cn/api/paas/v4',
        'volcengine': 'https://ark.cn-beijing.volces.com/api/v3',   # 豆包（火山方舟）
        'tokenhub': 'https://tokenhub.tencentmaas.com/v1',          # 腾讯 TokenHub（元宝 / 混元；老的混元接口 2026-09 停了）
        'cerebras': 'https://api.cerebras.ai/v1',
    }

    # 默认 API Keys
    DEFAULT_API_KEYS = {
        'ollama': 'ollama',
        'lmstudio': 'lmstudio',
        'openai': '',
        'deepseek': '',
        'moonshot': '',
        'zhipu': '',
        'cerebras': '',
    }

    # 请求超时配置（秒）
    # 本地模型第一次可能需要载入，时间稍长
    # 超过10秒可以认为网络有问题
    DEFAULT_TIMEOUTS = {
        'ollama': 2.0,       # 本地模型
        'lmstudio': 2.0,     # LM Studio 本地模型
        'openai': 2.0,       # OpenAI API
        'deepseek': 4.0,     # DeepSeek API（高峰期首字偶尔超过 2 秒）
        'volcengine': 5.0,   # 豆包：关了思考首字也要 1.5～2 秒
        'tokenhub': 5.0,     # 腾讯 TokenHub：首字 1～1.5 秒
        'moonshot': 2.0,     # Moonshot API
        'zhipu': 2.0,        # 智谱 API
        'cerebras': 2.0,     # Cerebras API
        'claude': 2.0,       # Claude API
        'gemini': 2.0,       # Gemini API
    }

    # 默认超时（用于未列出的 provider）
    DEFAULT_TIMEOUT = 2.0

    # 认「thinking: {type: disabled}」这个参数的（关掉思考，整理更快）；别家（OpenAI、Kimi……）带上它会报错，就不带
    THINKING_OFF = ('deepseek', 'zhipu', 'volcengine', 'tokenhub')


# ==================== Token 估算工具 ====================
def estimate_tokens(text: str) -> int:
    """
    估算文本的 token 数量

    Args:
        text: 待估算的文本

    Returns:
        估算的 token 数量
    """
    if not text:
        return 0

    # 统计中文字符数量
    chinese_chars = sum(
        1 for c in text
        if ContextConstants.CN_CHAR_START <= c <= ContextConstants.CN_CHAR_END
    )

    # 统计非中文字符数量
    other_chars = len(text) - chinese_chars

    # 中文字符：约 1.5 字符 = 1 token
    # 英文和其他字符：约 4 字符 = 1 token
    tokens = int(
        chinese_chars / ContextConstants.CHARS_PER_TOKEN_CN +
        other_chars / ContextConstants.CHARS_PER_TOKEN_EN
    )

    return max(tokens, 1)  # 至少 1 个 token

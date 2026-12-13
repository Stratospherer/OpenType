import os
import sys
from collections.abc import Iterable
from pathlib import Path

# 版本信息
__version__ = '2.6'

# 项目根目录（放配置、热词、后台数据、模型的地方）。打包成 Mac 的 OpenType.app 后，app 本身不能写，
# 启动脚本会把它设成 ~/Library/Application Support/OpenType（环境变量 OPENTYPE_HOME）
BASE_DIR = os.environ.get('OPENTYPE_HOME') or os.path.dirname(os.path.abspath(__file__))
IS_MAC = sys.platform == 'darwin'


def _load_env_file(path):
    """读取根目录 .env（KEY=VALUE），写入环境变量；系统里已有的同名变量优先"""
    try:
        with open(path, encoding='utf-8-sig') as f:      # 记事本存的可能带 BOM
            for line in f:
                line = line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, value = line.split('=', 1)
                os.environ.setdefault(key.strip(), value.strip().strip('"\''))
    except FileNotFoundError:
        pass


# API Key 等私密配置放在 .env，LLM/*.py 通过 os.environ 读取
_load_env_file(os.path.join(BASE_DIR, '.env'))


# 客户端配置
class ClientConfig:
    addr = '127.0.0.1'          # Server 地址
    port = '6016'               # Server 端口
    manage_engine = True        # 连不上本机识别引擎时，在后台自动启动它，退出时一起关掉（不显示窗口和托盘图标）

    # 快捷键配置列表
    shortcuts = [
        {
            'key': 'alt_r' if IS_MAC else 'ctrl_r',   # Windows：右 Ctrl；Mac 的键盘多半没有右 Ctrl，用右 Option（后台里能改）
            'type': 'keyboard',
            'suppress': False,      # 不阻塞，右 Ctrl 的组合键（如 Ctrl+C）照常可用
            'hold_mode': False,     # 单击模式：单击开始录音，再单击结束
            'enabled': True
        },
        {
            'key': 'caps_lock',     # 监听大写锁定键
            'type': 'keyboard',     # 是键盘快捷键
            'suppress': True,      # 阻塞按键（短按会补发）
            'hold_mode': True,      # 长按模式
            'enabled': False        # 启用此快捷键
        },
        {
            'key': 'x2',
            'type': 'mouse',
            'suppress': True,
            'hold_mode': True,
            'enabled': False
        },
    ]

    threshold    = 0.3          # 快捷键触发阈值（秒）
    cancel_key   = 'esc'        # 录音中按下即放弃本次录音（不识别、不上屏）

    # 玻璃胶囊浮窗（屏幕底部居中，显示音量、处理动画）
    capsule        = True       # 是否启用胶囊浮窗
    capsule_blur   = True       # 是否对胶囊背后的画面做毛玻璃模糊
    capsule_margin = 72         # 距屏幕工作区底部的距离（逻辑像素）
    capsule_hide_from_capture = True  # 截图 / 录屏里不出现胶囊，换来玻璃实时透出背后变化的画面；
                                      # 改成 False 则录屏里能看到胶囊，但玻璃只在出现那一刻取一次背景

    paste        = True         # 是否以写入剪切板然后模拟 Ctrl-V 粘贴的方式输出结果（整段一次上屏，最快）
    restore_clip = True         # 模拟粘贴后是否恢复剪贴板
    paste_apps   = ['WeiXin.exe', 'Telegram.exe', 'wechat.app', 'telegram.app']  # 匹配时强制粘贴

    enter_apps   = [('happ.exe', 0.5), ('hexin.exe', 0.5)]  # (应用名, 延迟秒数) 输出完成后自动回车，如同花顺，输入股票名后，需要回车才能切换

    save_audio = True           # 是否保存录音文件
    audio_keep = 5              # 只保留最新的这么多条录音，更早的自动删除（0 表示全部保留）
    mic_idle_close = True       # 不录音时关掉麦克风：一直开着时 Windows 的音频服务也一直在处理声音，笔记本待机多耗约 1.7 瓦；
                                # 按下键再开只要几十毫秒。蓝牙耳机开麦要一两秒、开头的字会丢，用蓝牙耳机的话改成 False

    history = True              # 记录听写历史，供后台页面统计（托盘「📊 后台」打开，只存在本机 dashboard/ 里）
    learn_words = True          # 自动学词：上屏后你把某个词改掉了，就把改后的词记进 hot.txt（输入框内容只在内存里比对，不保存）
    voice_edit = True           # 选中文字再按右 Ctrl：胶囊上方浮出预设圆圈，方向键选一个就照它改（不用开口）；
                                # 不选就是普通听写，说的话换掉选中的字（说「翻译成英文」就打出这几个字，不去执行）

    # 快捷改写：选中文字后单击右 Ctrl 开始说话，胶囊上方会浮出这些预设圆圈；方向键切换，再单击右 Ctrl 结束：
    #   选了圆圈 = 按这个预设改（说的话不管）；没选 = 照常听写，换掉选中的字。Esc 放弃
    # 也可以选中文字后按住右 Ctrl 直接按数字键（第一个是 1，最多 9 个）
    # 每项是（名称, 要求, 说明），要求就是你平时会说的那句话；说明显示在胶囊里，可不写。可以随意改、增删
    # 要求写 None 的是「纠错」：不改字，而是把你改好的句子和当初的识别结果对比，找出认错的词记下来
    #   （人名、产品名、英文词记进 hot.txt 强制替换；「圆形 / 原型」这种普通词记进 hot-fix.txt，只提醒 DeepSeek 看上下文判断）
    edit_presets = [
        ('纠错', None, '找出你改过的词，记进热词'),
        ('润色', '修正错别字和不通顺的地方，让表达更清楚自然；意思、语气和长短基本不变', '修错字、理顺句子，意思不变'),
        ('正式', '改成正式、礼貌的书面表达，适合发给同事或客户', '改成正式礼貌的书面语'),
        ('翻译', '中文翻译成自然地道的英文；如果原文是英文，就翻译成中文', '中英互译'),
        ('精简', '在不丢信息的前提下尽量精简，去掉重复和啰嗦的部分', '去掉重复和啰嗦'),
    ]
    typing_cpm = 50             # 你平时打字每分钟多少字，用来估算「节省的时间」
    # 整理听写的风格（后台「设置」里选或自己写）：空 = 保留口语和散句（原版的样子）；写了就照它整理
    # 默认「结构清晰」：说法跟着原话，删口头禅和改口；列举的一行一点（看意思，不只认「第一第二」），话长按话题分段；最多 200 字（后台存风格时会查）（和后台 inspector.js 的 STYLES 第一项一字不差，后台才认得出是它）
    polish_style = '整理成有条理的文字，语气和用词跟着用户的原话：删掉口头禅、结巴、重复、改口前的话和说了又不要的话，多余的「然后」「就是」「比如说」都删；修正同音错字；其余不换说法、不压缩。用户说了第一第二、首先其次，或列举了几种、几类、几个要求或步骤（两样也算），就分点：总起句单独一行，每点一行，把「第一」换成「1.」编号，能概括的写成「小标题：内容」；只说一件事就写一段；话长按话题分段，段间空一行；不加粗。'
    polish_profiles = []        # 按软件分的整理风格（后台「整理风格」里把软件拖进箱子）：[{'name': 箱子名, 'style': 风格, 'apps': ['claude.exe', …]}]
                                # 这句话打进了哪个箱子里的软件，就用那个箱子的风格；不在任何箱子里的用上面的 polish_style
    dictate_preset = ''         # 说话时（没选中字）按 ← → 选的改写预设名：说完按它改好再上屏。不在箱子里的软件下次说话还用它；
                                # 在箱子里的软件每次都先回到箱子的风格（这次换的只管这一句）。空 = 不改
    tray_apps = None            # 后台「整理风格」下面托盘里放着的软件（exe 名小写，按顺序）。None = 还没挑过：第一次打开时挑十个左右
                                # （常拿来打字的 + 最近打开过的），之后只跟着你拖进拖出、丢进垃圾桶变，不会每次都不一样
    llm_api = {}                # 整理用哪家的大模型：空 = 照 LLM/default.py（DeepSeek）；后台「设置」里填了豆包、元宝的 Key 会写这一项，
                                # 也可以手写别家的：{'provider': 'openai', 'api_url': 'https://…/v1', 'model': '…', 'key_env': '放 Key 的环境变量名'}
                                # （见 core/client/llm/llm_vendors.py；Key 本身放 .env）
    audio_name_len = 20         # 将录音识别结果的前多少个字存储到录音文件名中，建议不要超过200
    
    context = ''                # 提示词上下文，发给识别模型（Qwen3-ASR / Fun-ASR-Nano），例如写上人名、地名、专业术语
    hotword_context = True      # 把 hot.txt 里的词（每行第一个）也告诉识别模型：专有名词更容易一开始就认对；
                                # 每段识别多花一点时间（约 0.06 秒 / 100 字），所以 hot.txt 里没人说的示例词最好删掉
    language = 'auto'           # 识别语言：'auto', 'chinese', 'english', 'japanese' 等（各引擎支持范围不同）

    trash_punc = '，。,.'       # 识别结果要消除的末尾标点
    trash_punc_thresh = 8       # 识别结果的单词数量低于阈值时，强制去除末尾标点
    trash_punc_apps = ['WeiXin.exe', 'wechat.app']   # 对于指定的应用，强制去除末尾标点

    traditional_convert = False     # 是否将识别结果转换为繁体中文
    traditional_locale = 'zh-hant'  # 繁体地区：'zh-hant'（标准繁体）, 'zh-tw'（台湾繁体）, 'zh-hk'（香港繁体）

    hot = True                 # 是否启用热词替换（统一 RAG 匹配）
    hot_thresh = 0.85           # RAG 替换热词阈值（高阈值，用于实际替换）
    hot_similar = 0.6           # RAG 相似热词阈值（低阈值，用于 LLM 上下文）
    hot_rule = True             # 是否启用自定义规则替换（基于正则表达式）

    llm_enabled = True          # 是否启用 LLM 润色功能，需要配置 LLM/ 目录下的角色文件
    llm_stop_key = 'esc'        # 中断 LLM 输出的快捷键
    llm_skip_short = 4          # 默认角色下，不超过这么多字/词的短句直接上屏，不调用 LLM（0 表示总是调用）

    enable_tray = True          # 客户端默认启用托盘图标功能

    # 日志配置
    log_level = 'DEBUG'          # 日志级别：'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'

    mic_seg_duration = 10       # 麦克风听写时分段长度：一直不停顿地说，每攒够 10 秒先识别一段
    mic_seg_overlap = 2         # 麦克风听写时分段重叠：接缝处偶尔重复几个字，DeepSeek 整理时会去掉
    mic_pause_cut = 0.6         # 停顿即切：说话中停顿这么多秒，就先把这一句识别出来（停顿后的静音也不再发给引擎）；
                                # 说完停一下再按结束，几乎不用等。0 表示关闭，只按上面的 10 秒分段


# 后台里改过的设置存在 settings.json，盖在上面这些默认值上（删掉这个文件 = 回到上面的默认值）
EDITABLE = ('shortcuts', 'cancel_key', 'edit_presets', 'typing_cpm', 'audio_keep', 'polish_style', 'polish_profiles', 'dictate_preset', 'tray_apps', 'llm_api')
DEFAULTS = {k: getattr(ClientConfig, k) for k in EDITABLE}
SETTINGS_FILE = os.path.join(BASE_DIR, 'settings.json')


def _load_settings(path):
    import json
    try:
        with open(path, encoding='utf-8') as f:
            saved = json.load(f)
    except FileNotFoundError:
        return
    except (OSError, ValueError) as e:
        print(f'settings.json 读不了，先用默认设置：{e}')
        return
    for k, v in (saved.items() if isinstance(saved, dict) else ()):
        if k == 'hidden_apps' and isinstance(v, list):      # 旧版的「丢掉的软件」：第一次挑托盘时不挑它们（之后存的时候这项就没了）
            ClientConfig.legacy_hidden = [a.lower() for a in v if isinstance(a, str)]
            continue
        if k == 'tray_apps':                                 # 默认是 None（还没挑过），所以不按类型比
            if isinstance(v, list):
                ClientConfig.tray_apps = [a.lower() for a in v if isinstance(a, str)]
            continue
        if k not in EDITABLE or type(v) is not type(DEFAULTS[k]):
            continue
        if k == 'edit_presets':
            v = [tuple(p) for p in v if isinstance(p, list) and len(p) == 3]
        if k == 'polish_profiles':              # 手改坏了的箱子跳过，别的照用
            v = [{'name': p['name'], 'style': p.get('style') if isinstance(p.get('style'), str) else '',
                  'apps': [a.lower() for a in p['apps'] if isinstance(a, str)]}
                 for p in v if isinstance(p, dict) and isinstance(p.get('name'), str) and isinstance(p.get('apps'), list)]
        setattr(ClientConfig, k, v)


_load_settings(SETTINGS_FILE)


# 快捷键配置说明
r"""
快捷键配置字段说明：
  key        - 按键名称（见下方可用按键列表）
  type       - 输入类型：'keyboard'（键盘）或 'mouse'（鼠标）
  suppress   - 是否阻塞按键（True=阻塞，False=不阻塞）
  hold_mode  - 长按模式（True=按下录音松开停止，False=单击开始再次单击停止）
  enabled    - 是否启用此快捷键

单击模式说明（键盘）：
  - 松开时才判定为一次单击；按住期间按了别的键（如 Ctrl+C）或按太久，都不算单击
  - 因此可以放心用 ctrl_r 这类修饰键，组合键不会误触发录音

阻塞模式说明：
  - 阻塞模式  ：长按录音识别，短按（<0.3秒）则自动补发按键，不影响单击功能
  - 非阻塞模式：对于 CapsLock/NumLock/ScrollLock 这类切换键，松开时会自动补发，以恢复按键状态

可用按键名称：

  字母数字：a - z, 0 - 9（大键盘）

  符号键：, . / \ ` ' - = [ ] ; '


  功能键：f1 - f24

  控制键:
      ctrl_l,   ctrl_r,
      shift,  shift_r,
      alt_l,    alt_gr,
      cmd,    cmd_r

  特殊键：
      space, enter, tab, backspace, delete, insert, home, end
      page_up, page_down, esc, caps_lock, num_lock, scroll_lock
      print_screen, pause, menu

  方向键：up, down, left, right

  鼠标键：x1, x2

示例配置：
  {'key': 'caps_lock', 'type': 'keyboard', 'suppress': False, 'hold_mode': True, 'enabled': True}, 
  {'key': 'f12', 'type': 'keyboard', 'suppress': True, 'hold_mode': True, 'enabled': True}, 
  {'key': 'x2', 'type': 'mouse', 'suppress': True, 'hold_mode': True, 'enabled': True}, 
"""


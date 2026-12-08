# -*- mode: python ; coding: utf-8 -*-
# OpenType 的 Mac 打包配置（PyInstaller）：pyinstaller --noconfirm OpenType-mac.spec
#
# 产物：dist/OpenType.app（Apple 芯片）。同一个程序：双击是语音输入，带 --server 是识别引擎（客户端在后台拉起）。
# 模型（models/Qwen3-ASR/Qwen3-ASR-1.7B，约 1.4 GB）打进 Contents/Resources/models；
# 设置、热词、历史、日志、.env 在 ~/Library/Application Support/OpenType（见 opentype_mac.py）。
import os
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

ROOT = os.path.abspath(SPECPATH)
VERSION = '2.6'

# 不进安装包的：只在 Windows 用的、用不到的引擎导出工具和大框架
EXCLUDES = ['IPython', 'PySide6', 'PySide2', 'PyQt5', 'PyQt6', 'matplotlib', 'wx', 'funasr', 'torch', 'torchaudio',
            'tensorflow', 'pandas', 'scipy', 'keyboard', 'win32gui', 'win32process', 'pywin32', 'tkhtmlview', 'pytest',
            'LLM']      # LLM/default.py 从数据目录读（用户能改），不打进程序

hidden = (collect_submodules('core', filter=lambda n: '.export' not in n and 'hotword_standalone' not in n)
          + ['config_client', 'config_server',
             'AppKit', 'Foundation', 'Quartz', 'ApplicationServices', 'CoreText', 'WebKit', 'objc', 'PyObjCTools.AppHelper',
             'pynput.keyboard._darwin', 'pynput.mouse._darwin', 'sounddevice', 'soundfile', 'websockets', 'openai', 'httpx',
             'pypinyin', 'rapidfuzz', 'watchdog.observers.fsevents', 'gguf', 'onnxruntime', 'numba', 'srt', 'rich'])

# 代码目录里的非 .py 资源（繁简表、数字规整表、热词音素表、引擎提示词……）
datas = []
for top in ('core',):
    for d, _, files in os.walk(os.path.join(ROOT, top)):
        if '__pycache__' in d or os.sep + 'bin' in d or os.sep + 'export' in d:
            continue
        for f in files:
            if not f.endswith(('.py', '.pyc', '.ipynb', '.dll', '.dylib', '.so')):
                datas.append((os.path.join(d, f), os.path.relpath(d, ROOT)))

# 只读资源（Contents/Resources）：启动时同步到数据目录
for rel in ('dashboard/index.html', 'dashboard/welcome.html', 'hot.txt', 'hot-rule.txt', 'hot-server.txt'):
    datas.append((os.path.join(ROOT, rel), os.path.dirname(rel) or '.'))
datas += [(os.path.join(ROOT, 'dashboard', 'assets'), 'dashboard/assets'),
          (os.path.join(ROOT, 'assets'), 'assets'),
          (os.path.join(ROOT, 'LLM'), 'LLM'),
          (os.path.join(ROOT, 'models', 'Qwen3-ASR', 'Qwen3-ASR-1.7B'), 'models/Qwen3-ASR/Qwen3-ASR-1.7B')]
datas += collect_data_files('pypinyin') + collect_data_files('gguf')

# llama.cpp（Metal）：llama.py 从它自己所在目录的 bin/ 里加载
LLAMA_BIN = os.path.join(ROOT, 'core', 'server', 'engines', 'llama', 'bin')
binaries = [(os.path.join(LLAMA_BIN, f), 'core/server/engines/llama/bin') for f in os.listdir(LLAMA_BIN) if f.endswith('.dylib')]

a = Analysis(
    [os.path.join(ROOT, 'opentype_mac.py')],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=hidden,
    excludes=EXCLUDES,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name='OpenType',
    console=False,
    argv_emulation=False,
    target_arch='arm64',
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='OpenType')

app = BUNDLE(
    coll,
    name='OpenType.app',
    icon=os.path.join(ROOT, 'assets', 'OpenType.icns'),
    bundle_identifier='com.opentype.voiceinput',
    version=VERSION,
    info_plist={
        'CFBundleName': 'OpenType',
        'CFBundleDisplayName': 'OpenType',
        'CFBundleShortVersionString': VERSION,
        'CFBundleVersion': VERSION,
        'CFBundleDevelopmentRegion': 'zh_CN',
        'LSUIElement': True,                     # 不在程序坞里，只有菜单栏图标
        'LSMinimumSystemVersion': '13.0',
        'NSHighResolutionCapable': True,
        'NSMicrophoneUsageDescription': 'OpenType 要用麦克风听你说话，在本机识别成文字。',
        'NSAppleEventsUsageDescription': 'OpenType 需要把识别出的文字粘贴到你正在用的软件里。',
        'NSAppTransportSecurity': {'NSAllowsLocalNetworking': True},   # 后台页面从本机服务（127.0.0.1）加载
    },
)

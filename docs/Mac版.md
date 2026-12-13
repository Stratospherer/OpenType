# Mac 版

Windows 和 Mac 用同一份代码。和系统打交道的部分按 `sys.platform` 分开写，其余的（识别、整理、热词、后台网页、新手引导）两边一样，改一处两边都生效。

## Mac 的代码在哪

| 做什么 | 文件 |
| --- | --- |
| 全局快捷键（Quartz CGEventTap，能拦下方向键和回车） | `core/mac/keytap.py` |
| 剪贴板、模拟 ⌘V / ⌘C | `core/mac/pasteboard.py` |
| 前台是哪个软件、装了哪些、名字和图标 | `core/mac/apps.py` |
| 读输入框和选中的字（辅助功能 AXUIElement，和 `core/client/uia.py` 同样的接口） | `core/mac/ax.py` |
| 苹方 / 系统字体（胶囊画字用） | `core/mac/fonts.py` |
| 胶囊浮窗（NSPanel，和 Windows 的分层窗口同样的接口） | `core/client/capsule/window_mac.py` |
| 主线程的 NSApplication、菜单栏图标、后台和新手引导的 WKWebView 窗口 | `core/ui/macos_app.py` |
| OpenType.app 的入口、数据目录 | `opentype_mac.py` |
| 打包配置（PyInstaller） | `OpenType-mac.spec` |

和 Windows 不一样的地方：

- 默认开始键是右 Option（Mac 键盘多半没有右 Ctrl），后台里能改；右 ⌘、左 Option、fn 也能当开始键。
- 软件按 `.app` 的文件名小写记（`wechat.app`、`google chrome.app`），整理风格的箱子、`paste_apps` 这些配置都按它匹配。
- 打包成 .app 后，设置、热词、历史、日志和 `.env` 放在 `~/Library/Application Support/OpenType`（环境变量 `OPENTYPE_HOME`）；.app 里带的后台网页、默认热词在第一次打开或升级后同步过去，模型不复制，用链接指回 .app 里的。
- 识别引擎是同一个程序带 `--server` 拉起的；引擎盯着客户端的进程号，客户端没了（哪怕崩溃）它也退出（Windows 靠作业对象）。
- 不逐字打字：Mac 上统一整句粘贴（`keyboard` 库在 Mac 上要 root）。
- 胶囊的毛玻璃：有「录屏」权限时和 Windows 一样截背后的画面；没有就用系统的毛玻璃。

## 怎么编（Apple 芯片）

1. **llama.cpp**：`core/server/engines/llama/llama.py` 的结构体和 llama-cpp-python **0.3.35** 自带的 llama.cpp 一致，别的版本字段会错位。从 PyPI 下它的源码包，在 `vendor/llama.cpp` 里：

   ```bash
   cmake -B build-mac -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=ON -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DGGML_NATIVE=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=OFF -DLLAMA_BUILD_SERVER=OFF -DCMAKE_INSTALL_RPATH=@loader_path -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON
   ```

   ```bash
   cmake --build build-mac --target llama
   ```

   把 6 个 `lib*.0.dylib` 拷进 `core/server/engines/llama/bin/`，改名成 `lib*.dylib`，用 `install_name_tool` 把 id 和依赖里的 `.0` 去掉，再 `codesign -f -s -`。dylib 不进仓库（`.gitignore`）。

2. **依赖**：Python 3.13 虚拟环境：

   ```bash
   pip install numpy gguf onnxruntime sentencepiece soundfile numba websockets openai ollama httpx requests rich typer colorama markdown pynput pyclip sounddevice watchdog pystray Pillow pypinyin srt rapidfuzz psutil pydub pyobjc-core pyobjc-framework-Cocoa pyobjc-framework-Quartz pyobjc-framework-ApplicationServices pyobjc-framework-WebKit pyobjc-framework-CoreText pyinstaller
   ```

3. **模型**：和 Windows 版是同一份。从 Windows 安装包里拷 `models/Qwen3-ASR/Qwen3-ASR-1.7B/`（3 个文件，约 1.4 GB）到同样的位置。

4. **从源码跑**：`python start_client.py`，会自己拉起识别引擎。DeepSeek 的 Key 在后台「设置」里填，存在根目录的 `.env`。自动测试用假麦克风：设环境变量 `CAPSWRITER_FAKE_MIC=<写着 wav 路径的文件>`。

5. **打包**：

   ```bash
   pyinstaller --noconfirm OpenType-mac.spec
   ```

   得到 `dist/OpenType.app`（带模型，约 1.7 GB）。压缩给别人时在 Mac 上压：包里有符号链接，在 Windows 上重新压会坏。

## 第一次打开

- 没有用开发者证书签名（ad-hoc）：右键 →「打开」，或者在「系统设置 → 隐私与安全性」里点「仍要打开」。每次重新打包后，系统可能要重新授权。
- 在「系统设置 → 隐私与安全性」里给 OpenType 开「辅助功能」「输入监控」，第一次说话时允许麦克风。「录屏」可选：开了胶囊的玻璃会实时透出背后的画面。
- 大模型的 API Key（DeepSeek、豆包、元宝都行）：新手引导最后一步，或者左键点菜单栏图标打开后台 →「设置」，粘进「API Key」那一栏、保存，连通了马上生效。它存在 `~/Library/Application Support/OpenType/.env`（第一次打开会生成这个文件），也可以直接改这个文件，再重开 OpenType。

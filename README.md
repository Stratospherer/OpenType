<div align="center">

<img src="docs/images/logo.png" width="96" alt="OpenType">

# OpenType

**按一下快捷键开口说，再按一下，字就打在光标那里。**

本地离线识别 · 边说边出字 · 每个软件一种语气 · 预设自己写 · 认错的词改一次就记住

Windows 10 / 11 · macOS（Apple 芯片）· 基于 [CapsWriter-Offline](https://github.com/HaujetZhao/CapsWriter-Offline)

[English](README.en.md)

</div>

![OpenType 20 秒介绍](docs/images/promo.webp)

<p align="center"><sub>20 秒介绍（无声版）。带配乐的视频在 <a href="../../releases">Releases</a> 里：<code>OpenType-promo.mp4</code></sub></p>

![OpenType 后台首页：深色与浅色](docs/images/hero.webp)

## 它能做什么

- **说话就是打字**：聊天软件、浏览器、编辑器、终端，能打字的地方都能用。识别在本地离线完成，不联网也能用。
- **边说边出字**：说话时屏幕下方会出现一颗小巧的玻璃胶囊，识别出的文字实时浮在上方；说完很快整句上屏。
- **口语自动整理**：自动去掉「嗯」「那个」和说错改口的部分，补全标点，尽量保留你的原话；列举多件事会自动分点，话长了按话题分段。填写 DeepSeek、豆包或元宝的 API Key 即可开启，不填也能直接输出原文。
- **每个软件一种语气**：在后台把软件图标拖进「箱子」，每个箱子写一句话定语气。比如写需求时自动分点、保留英文术语，聊天时自然简短，写文档时规范正式。
- **说话时换预设**：说着话按 ← →，胶囊里的声波会切换成预设名称（「正式」「翻译」「精简」或你自定义的预设），说完按所选预设改好再上屏。
- **选中文字直接改**：选中一段字，按快捷键直接说即可替换；或者按 ← → 选个预设直接改写，不用开口。
- **认错的词改一次就记住**：上屏后把认错的词改对，改完直接按回车发出去也能自动记住。学歪的词会定期自动清理，清掉的词还能在后台恢复。
- **一个后台看全部**：首页、说过的话（原话与整理后对比）、热词、整理风格、改写预设；支持深色、浅色、黑白三种外观。

![胶囊：边说边出字、说话时换预设、选中文字后选预设](docs/images/capsule.webp)

<p align="center"><sub>左：认出来的字投在胶囊上方　中：说话时按 → 切换预设　右：选中文字后直接用 ← → 选「翻译」</sub></p>

![整理风格：把软件拖进箱子](docs/images/styles.webp)

<p align="center"><sub>整理风格：每个箱子一句话定语气，把软件拖进去；未分组的软件使用默认风格</sub></p>

![说过的话：原话和整理后的对比](docs/images/talk.webp)

<p align="center"><sub>说过的话：每一句都能查看原话、整理后文本及对比</sub></p>

第一次打开会弹出交互式新手引导，带你依次体验说话、放弃、换预设、改写、纠错和不同语气。

![新手引导](docs/images/welcome.webp)

## 下载和安装

### Windows

1. 到 [Releases](../../releases) 下载 `OpenType-Windows-*.zip`（内置离线识别模型，无需额外下载），解压到固定目录，例如 `D:\OpenType`。
2. 双击 `创建桌面快捷方式.bat`，然后双击桌面上的 OpenType 启动（首次加载模型约需十几秒）。
3. 如需开启口语整理、改写和纠错，获取 [DeepSeek](https://platform.deepseek.com)、[豆包（火山方舟）](https://console.volcengine.com/ark)或[元宝（腾讯 TokenHub）](https://console.cloud.tencent.com/tokenhub)的 API Key，粘贴到新手引导最后一步或后台「设置」的「API Key」一栏。OpenType 会自动识别服务商并测试连接，连通后保存，立即生效；连接失败时点「排查」，把复制好的提示发给你电脑上的 AI 助手即可。想用 Kimi、智谱、OpenAI 或本机的 Ollama，在「设置」里点「用别家的模型」。

如果系统弹出「Windows 已保护你的电脑」，点击「更多信息」→「仍要运行」。

### macOS（Apple 芯片）

1. 到 [Releases](../../releases) 下载 `OpenType-Mac-arm64-*.zip`（内置离线识别模型），解压后将 `OpenType.app` 拖入「应用程序」。
2. 首次打开请右键点击 `OpenType.app` →「打开」，并在「系统设置 → 隐私与安全性」中为 OpenType 开启「辅助功能」和「输入监控」，首次说话时允许麦克风权限。
3. 默认开始键为**右 Option**。如需开启口语整理与改写，将 DeepSeek API Key 填入 `~/Library/Application Support/OpenType/.env` 后重启。

## 怎么用

| 想做什么 | 怎么按 |
| --- | --- |
| 开始 / 结束说话 | 单击开始键（Windows 默认右 Ctrl，Mac 默认右 Option） |
| 取消这一句 | 说话中途按 Esc |
| 说完顺手改写（正式 / 翻译等） | 说话时按 ← → 选择预设 |
| 用说的话替换选中的字 | 选中文字，单击开始键，直接说话 |
| 按预设改写选中的字 | 选中文字，单击开始键，按 ← → 选预设，再单击 |
| 纠正认错的词 | 改对并全选该句，单击开始键，选「纠错」，再单击 |
| 给某个软件定语气 | 在后台「整理风格」中新建箱子，把软件图标拖进去 |
| 打开后台 | 点击托盘 / 菜单栏图标 |

没有右 Ctrl 或想换顺手的按键，可以在后台「设置」里随时修改。

## 隐私

- 录音和语音识别全部在本地完成，音频不会上传。
- 填写 API Key 后，仅识别出的文字会发给你选的服务商（DeepSeek、豆包或元宝）做整理；不填则完全离线运行。
- 自动学词仅在本地内存中进行比对，不会上传输入框内容。
- 历史记录、热词和配置都只保存在你的电脑本地，API Key 保存在本地 `.env` 文件中。

## 致谢

- [CapsWriter-Offline](https://github.com/HaujetZhao/CapsWriter-Offline)（Haujet Zhao，MIT）：原版说明保留在 [docs/原版说明.md](docs/原版说明.md)。
- [Qwen3-ASR](https://huggingface.co/papers/2601.21337)（Apache-2.0）：本地语音识别模型。
- [DeepSeek](https://platform.deepseek.com)：口语整理与文本改写。
- 介绍视频配乐来自 [Mixkit](https://mixkit.co/free-stock-music/)（Gummies，Mixkit Free License）。

## 许可证

[MIT](LICENSE)

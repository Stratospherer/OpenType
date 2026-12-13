<div align="center">

<img src="docs/images/logo.png" width="96" alt="OpenType">

# OpenType

**Tap a hotkey, speak, tap again. The text lands right at your cursor.**

Offline speech recognition · live text while you speak · a tone per app · custom presets · fix a misheard word once and it sticks

Windows 10 / 11 · macOS (Apple silicon) · based on [CapsWriter-Offline](https://github.com/HaujetZhao/CapsWriter-Offline) · Chinese UI

[中文](README.md)

</div>

![OpenType in 20 seconds](docs/images/promo.webp)

<p align="center"><sub>20-second intro (silent). The version with music is in <a href="../../releases">Releases</a>: <code>OpenType-promo.mp4</code></sub></p>

![OpenType dashboard home, dark and light](docs/images/hero.webp)

## What it does

- **Speak to type anywhere**: works in chat apps, browsers, editors, and terminals. Speech recognition runs locally with no internet required.
- **Live text while you speak**: a compact glass capsule sits at the bottom of the screen with recognized words floating above it, then pastes the finished sentence at your cursor.
- **Clean-up that keeps your words**: removes fillers and false starts, adds punctuation, formats lists into numbered items, and splits long speech into paragraphs. Powered by DeepSeek, Doubao or Yuanbao (optional; works offline as raw transcription without an API key).
- **A tone per app**: drag app icons into "boxes" in the dashboard and give each box a one-line tone: structured bullet points for AI tools, casual for chat, formal for documents.
- **Switch presets mid-sentence**: press ← → while speaking to switch presets (Formal, Translate, Shorten, or your own) and rewrite the sentence automatically before pasting.
- **Edit selected text**: select text, tap the hotkey and speak to replace it, or pick a preset with ← → without speaking.
- **Fix once, remembered**: correct a misheard word and OpenType learns it automatically, even if you hit Enter to send right away. Mistaken entries are cleaned up regularly and can be restored from the dashboard.
- **All-in-one dashboard**: home, history with before/after diff, hotwords, per-app styles, and presets, with dark, light, and black-and-white themes.

![Capsule: live text, switching presets while speaking, presets on selected text](docs/images/capsule.webp)

![App styles: drag apps into boxes](docs/images/styles.webp)

![History: original vs cleaned-up](docs/images/talk.webp)

## Download & Install

### Windows

1. Download `OpenType-Windows-*.zip` (offline model included) from [Releases](../../releases) and unzip it to a permanent folder.
2. Run `创建桌面快捷方式.bat` to create a desktop shortcut, then launch OpenType (first model load takes ~15 seconds).
3. Optional: paste a [DeepSeek](https://platform.deepseek.com), [Doubao (Volcengine Ark)](https://console.volcengine.com/ark) or [Yuanbao (Tencent TokenHub)](https://console.cloud.tencent.com/tokenhub) API key into the API Key field in Settings or on the last onboarding step. The provider is detected automatically and the key is saved once a test request succeeds; it applies right away. If it fails, the 排查 (troubleshoot) button copies a short prompt for your local AI assistant. For Kimi, GLM, OpenAI or a local Ollama, use 用别家的模型 (another provider) in Settings.

### macOS (Apple silicon)

1. Download `OpenType-Mac-arm64-*.zip` (offline model included) from [Releases](../../releases), unzip it, and drag `OpenType.app` into Applications.
2. On first launch, right-click `OpenType.app` → Open, grant Accessibility and Input Monitoring permissions in System Settings → Privacy & Security, and allow Microphone access when prompted.
3. Default hotkey is **Right Option**. Optional: add your DeepSeek API key to `~/Library/Application Support/OpenType/.env` and restart.

## Quick Start

| Action | Shortcut |
| --- | --- |
| Start / stop speaking | Tap hotkey (Right Ctrl on Windows, Right Option on Mac) |
| Cancel current sentence | Press Esc while speaking |
| Rewrite with a preset | Press ← → while speaking to pick a preset |
| Replace selected text | Select text, tap hotkey, and speak |
| Rewrite selected text | Select text, tap hotkey, pick preset with ← →, tap again |
| Open dashboard | Click the tray / menu bar icon |

You can customize the hotkey anytime in Dashboard → Settings.

## Privacy

Audio recording and speech recognition stay completely on your machine. If you add an API key, only the recognized text is sent to that provider (DeepSeek, Doubao or Yuanbao) for cleanup, never your audio. History, hotwords, and settings are stored locally on your computer only.

## Credits

- [CapsWriter-Offline](https://github.com/HaujetZhao/CapsWriter-Offline) by Haujet Zhao (MIT)
- [Qwen3-ASR](https://huggingface.co/papers/2601.21337) (Apache-2.0)
- [DeepSeek](https://platform.deepseek.com)
- Intro video music: "Gummies" from [Mixkit](https://mixkit.co/free-stock-music/)

## License

[MIT](LICENSE)

![Kakapo · 开源音频工作室。接入你的大语言模型和音频模型，制作《打雪仗》和《三声敲门声》这样的作品。](docs/media/readme/banner-zh.svg)

<p align="center"><strong><a href="https://github.com/xiaozealer/kakapo/releases/latest">下载 Kakapo</a></strong> · <a href="https://xiaozealer.github.io/kakapo/">示例项目</a> · <a href="docs/USAGE.md">使用指南</a> · <a href="https://www.reddit.com/r/kakapoai/">r/kakapoai</a> · <a href="README.md">English</a></p>

**Kakapo 是一款开源音频工作室。** 接入自己的大语言模型和音频模型，就能剪播客、做音乐、制作有声书，或给视频配音效。

> 剪掉开头说错的那句，保留开场白和提问。

[AI Kakapo](docs/USAGE.md#edit-dialogue-with-ai-kakapo) 会查看时间线，选择合适的工具，也能调用你安装的[插件](docs/PLUGINS.md#quick-start)。先试听，满意再应用。每个片段都能手动微调。

## 快速开始

Kakapo 支持 macOS（Apple 芯片）、Windows 11 和 Linux。Windows 和 Linux 版仍在实验阶段。[安装指南](docs/USAGE.md#packaged-previews)

**无需显卡、模型或 API 密钥就能试剪。** 下载[《末班车》](https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train-zh.vsproj)或[《三声敲门声》](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj)项目。选择 **项目 → + → 新建项目 → 打开项目文件**，就能编辑项目自带的音频。

《打雪仗》、视频配音效、“在 Kakapo 中打开”和“分享”功能均在 v0.6.1 之后加入。[从源码运行](docs/USAGE.md#setup)

## 打雪仗 · 给默片配音效

https://github.com/user-attachments/assets/7d147193-59e4-4c69-a667-9112b1a5f204

我们用 **AI Kakapo** 给[路易·卢米埃尔 1896 年的默片](https://commons.wikimedia.org/wiki/File:Bataille_de_neige_(1896).webm)配了音效。**Codex 通过 MCP 连接 Kakapo**，和 Claude 一起根据画面安排音效。我们挑选了合适的版本并完成混音。给自己的视频配音效时，也可以让[本地视觉语言模型（VLM）](docs/SOUND_FOR_PICTURE.md#models)建议在什么时间加入哪些声音。

**[在 Kakapo 中打开《打雪仗》](https://xiaozealer.github.io/kakapo/snowball/)** · [下载项目 · 59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj) · [查看 15 轨时间线](docs/SHOWCASE_zh-CN.md#打雪仗--给默片配音效)

## 三声敲门声 · 从 EPUB 到广播剧

https://github.com/user-attachments/assets/33a80265-9109-496d-a4da-618d7f07f49d

玛拉在灯塔的收音机里听见了母亲的声音。可母亲早已去世。我们给《灯塔》中的一章配了四个角色的声音，**AI Kakapo 用 Qwen3.5 4B** 根据对白安排音效和配乐。

**[在 Kakapo 中打开《三声敲门声》](https://xiaozealer.github.io/kakapo/three-knocks/)** · [下载项目 · 22 MiB](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj) · [查看提示词和 10 轨混音](docs/SHOWCASE_zh-CN.md#三声敲门声--从-epub-到广播剧)

这两个项目**仅限非商业使用**。音效由单独安装的 [Sony Woosh](https://github.com/SonyResearch/Woosh#license) 插件生成。《三声敲门声》用 [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE) 设计角色音色（需要 Apple 芯片，仅限非商业使用）。

## 用自己的素材试试

| 素材 | 可以怎么做 |
| --- | --- |
| [录音](docs/PROJECTS_zh-CN.md#field-notes) | 剪掉重复的部分，给对白降噪，主持人开口时让配乐渐弱。 |
| [视频](docs/SOUND_FOR_PICTURE.md#try-it-in-studio) | “脚步声从房间一头走到另一头。门咔哒一声关上，屋里就安静了。” |
| [书](docs/ASSISTANT.md#produce-scenes-from-a-book) | 导入 EPUB、PDF 或文本文件，给角色分配声音，逐句调整语气。 |
| [声音描述](docs/USAGE.md#design-a-voice) | “六十多岁的守塔人，嗓音低沉沙哑，开口前总要想一想。” |
| [歌词](docs/ASSISTANT.md#generating-music-with-a-local-model) | 生成歌曲、分离人声与伴奏，或用获得授权的声音[换个歌手](docs/PROJECTS_zh-CN.md#change-the-singer)。 |

[工作室演示与音频示例](docs/SHOWCASE_zh-CN.md)

## AI Kakapo

可以运行[本地大语言模型](docs/ASSISTANT_MODELS.md#choose-local-models-by-role)，使用自己的 [OpenAI 或 Anthropic API 密钥](docs/ASSISTANT.md#start-a-cloud-chat)，也可以[通过 MCP 连接 Claude Code 或 Codex](docs/ASSISTANT.md#connecting-an-outside-agent-mcp)。剪辑建议由你在工作室里确认。外部智能体要[查看视频画面或试听新生成的音效](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply)，需要先征得你的同意。

- **模型** · [扫描模型目录](docs/MODELS.md#reuse-a-model-you-already-have)或搜索 Hugging Face，为语音、音乐和音效分别选择模型。[查看硬件要求](docs/MODELS.md)
- **技能** · 把常用做法[写成 Markdown](docs/ASSISTANT.md#share-a-skill)，例如每次剪辑对白时，都要保持环境声连贯。
- **插件** · 添加[滤镜](docs/PLUGINS.md#podcast-rescue)、模型或工作流。只要说出想做什么，AI Kakapo 就能找到合适的插件，无需说出插件名。

在 **设置 → 技能与插件 → 社区** 浏览[社区技能和插件](docs/COMMUNITY.md#community-registry)。

## 分享项目

在时间线上选择 **分享 → 保存 .vsproj**。可以直接发送项目文件，也可以自行托管，把公开的 HTTPS 直链粘贴到 **分享** 窗口，再点 **复制链接**。Kakapo 不会替你上传项目。

[分享前请检查文件](docs/PROJECT_LINKS.md#share-your-own-work)。即使剪短了片段，项目里也可能包含完整的原始录音、提示词和备注。

## 指南与社区

[使用指南](docs/USAGE.md) · [本地 API](docs/ASSISTANT.md#local-conversation-api) · [插件 SDK](sdk/README.md) · [iPhone](docs/IPHONE.md) · [架构](docs/ARCHITECTURE.md) · [在 r/kakapoai 分享你的混音](https://www.reddit.com/r/kakapoai/)

## 模型与许可证

[Kakapo Studio](LICENSE) 采用 **AGPL-3.0-only**，[插件 SDK](sdk/LICENSE) 采用 **Apache-2.0**。
各组件的适用范围和例外见[许可说明](docs/LICENSING-SCOPE.md)。向 Studio 提交实质性贡献时，需接受允许商业再许可的[贡献者许可协议](docs/CLA.md)。
仅向 SDK 提交贡献时适用 Apache-2.0，无需签署该协议。详见[贡献指南](.github/CONTRIBUTING.md)。

模型权重需单独下载，请查看各模型及其输出的[许可说明](docs/LICENSING.md)。
IndexTTS 通过[独立的可选组件](docs/OPTIONAL-WORKERS.md)提供，需另行安装并遵守其许可协议。

**Built with Fish Audio**。[Fish Audio Drama 3](https://huggingface.co/fishaudio/drama-3) 和 [MLX 转换版](https://huggingface.co/zealerx/drama-3-mlx-4bit) 适用 [Fish Audio Community License](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE)。
电子书读取功能部分改编自 [ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook)。第三方署名见 [NOTICE](NOTICE)。

克隆声音前请征得说话人同意。发布经过编辑的语音时，请明确说明。

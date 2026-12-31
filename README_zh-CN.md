![Kakapo · 接入你的大语言模型和音频模型，用 AI Kakapo 创作、剪辑和混音。「去掉对白里的杂音，加上雨声，让背景音乐淡入。」](docs/media/readme/banner-zh.svg)

<p align="center"><strong><a href="https://github.com/xiaozealer/kakapo/releases/latest">下载 Kakapo</a></strong> · <a href="#快速开始">快速开始</a> · <a href="#分享项目">分享项目</a> · <a href="#工作室演示">工作室演示</a> · <a href="#音频试听">音频试听</a> · <a href="docs/USAGE.md">使用指南</a> · <a href="https://www.reddit.com/r/kakapoai/">r/kakapoai</a> · <a href="README.md">English</a></p>

Kakapo 是一款开源音频工作室。接入自己的大语言模型和音频模型，就可以剪播客、制作有声书或给视频配音效。用日常语言说出想怎么改，先试听，再到多轨时间线上微调每个片段。

## 1896 年的一场雪仗，听起来是什么样？

**记得打开声音。** [路易·卢米埃尔拍的这部短片](https://commons.wikimedia.org/wiki/File:Bataille_de_neige_(1896).webm)原本是默片。听听 **0:13** 左右，自行车倒地的一瞬间。

https://github.com/user-attachments/assets/7d147193-59e4-4c69-a667-9112b1a5f204

**[观看《打雪仗》并在 Kakapo 中打开 ↗](https://xiaozealer.github.io/kakapo/snowball/)** · [下载项目 · 59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj)

把 **Metal and wheels** 音轨静音，再放一遍，还是能听见骑车人摔进雪里的声音。单独播放 **Bicycle** 音轨，听听轮胎打滑、脚踏板擦地和车轮逐渐停转的声音。

<details>
<summary><strong>拆开听这段混音 · 15 条音轨，252 个片段</strong></summary>

![画面停在 13.1 秒，自行车和金属撞击声分别位于两条音轨上。](docs/media/readme/snowball-studio.jpg)

我们确定了每个声音出现的时机，挑选了素材并调整混音。Kakapo 用单独安装的 [Sony Woosh](https://github.com/SonyResearch/Woosh#license) 插件，按保存的音效表渲染音效。项目中已经包含成品音频，重新生成的效果可能会有不同。

[复用音效表](docs/SOUND_FOR_PICTURE.md#recreate-a-directed-mix) · [让智能体检查音效](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply)

</details>

## 快速开始

[下载桌面版](https://github.com/xiaozealer/kakapo/releases/latest)，支持 Apple 芯片的 Mac、Windows 11 和 Linux。Windows 和 Linux 原生客户端仍在实验阶段，自带 Python。播放和编辑示例项目里的音频无需独立显卡、模型或 API 密钥。[安装与校验](docs/USAGE.md#packaged-previews)

**正在用 v0.6.1？** 先试试《三声敲门声》或《末班车》。下载文件后，选择 **项目 → + → 新建项目 → 打开项目文件**。《打雪仗》需要支持视频的版本，“在 Kakapo 中打开”需要支持项目链接的桌面版。这两项功能都是在 v0.6.1 之后加入的。

### 试着混一段

| 项目 | 可以先试试 |
| --- | --- |
| [打雪仗 · 0:44](https://xiaozealer.github.io/kakapo/snowball/) · [59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj) | 拖到自行车倒地的位置，把金属撞击声往后挪几帧。 |
| [三声敲门声 · 0:56](https://xiaozealer.github.io/kakapo/three-knocks/) · [22 MiB](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj) | 在 0:32 单听 **Door** 音轨。每次敲门都叠了三层声音，分别是撞击声、空心敲击声和木门的余响。 |
| [末班车 · 0:16](docs/media/last-train-zh.vsproj) | 先单听脚步声，再把配乐加回来。 |

《打雪仗》和《三声敲门声》仅供非商业使用。两者都包含 [Sony Woosh](https://github.com/SonyResearch/Woosh#license) 生成的音效。《三声敲门声》还使用了 [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE) 设计音色。

<details>
<summary><strong>在 macOS 或 Linux 上从源码运行</strong></summary>

在 Linux 中，请先安装系统工具。

| Ubuntu 或 Debian | Fedora |
| --- | --- |
| `sudo apt-get update && sudo apt-get install git curl build-essential` | `sudo dnf install git curl tar procps-ng gcc gcc-c++ make` |

在 Apple 芯片的 Mac 或配备 NVIDIA 显卡的 Linux 电脑上运行以下命令。

```bash
git clone https://github.com/xiaozealer/kakapo.git
cd kakapo
KAKAPO_APP=none bash scripts/install.sh
bash scripts/launch.sh start
```

打开 [localhost:8770](http://localhost:8770)。安装时可以跳过语音模型下载。[环境要求](docs/USAGE.md#requirements) · [安装与更新](docs/USAGE.md#setup)

</details>

## 给自己的视频配音效

1. 把视频拖到时间线上，选择 **添加音效**，每次最多处理 90 秒。
2. 试试说“跟着画面里的人加上穿过房间的脚步声。关门时轻轻咔嗒一声，然后让房间安静下来。”可以用本地视觉模型，也可以单独授权本次预览使用云端视觉，或自己指定音效和时间点。
3. 选择兼容的本地音效模型，对照画面分别试听原声、单独的音效和混音预览。
4. 确认后应用，拖动片段调整时机，最后导出 MP4 或混音音频。

[视频设置与权限](docs/SOUND_FOR_PICTURE.md) · [使用 Claude Code 或 Codex 设计音效](docs/SOUND_FOR_PICTURE.md#directing-with-an-external-agent)

## 还能用 Kakapo 做什么？

<table>
<tr>
<td width="50%" valign="top"><a href="docs/PROJECTS_zh-CN.md#field-notes"><img src="docs/media/readme/podcast.jpg" width="100%" alt="剪辑播客"></a><br><strong><a href="docs/PROJECTS_zh-CN.md#field-notes">剪辑播客</a></strong><br>“剪掉说错的那句，保留开场白和提问。”</td>
<td width="50%" valign="top"><a href="docs/USAGE.md#design-a-voice"><img src="docs/media/readme/voice-design.jpg" width="100%" alt="设计声音"></a><br><strong><a href="docs/USAGE.md#design-a-voice">设计声音</a></strong><br>“六十多岁的守塔人，嗓音低沉沙哑，开口前总要停一停。”</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/ASSISTANT.md#generating-music-with-a-local-model"><img src="docs/media/readme/vocal.jpg" width="100%" alt="创作歌曲"></a><br><strong><a href="docs/ASSISTANT.md#generating-music-with-a-local-model">创作歌曲</a></strong><br>“把这四句歌词写成深夜听的灵魂乐，主唱的声音要温暖。”</td>
<td width="50%" valign="top"><a href="docs/PROJECTS_zh-CN.md#change-the-singer"><img src="docs/media/readme/conversion.jpg" width="100%" alt="更换歌手"></a><br><strong><a href="docs/PROJECTS_zh-CN.md#change-the-singer">更换歌手</a></strong><br>分离人声，用获得授权的声音重新演唱，保留原伴奏。</td>
</tr>
</table>

### 三声敲门声

在《灯塔》这一章里，玛拉在 **0:16** 从收音机里听见母亲的声音。到了 **0:50**，再听听同一个声音是从哪里传来的。

**[试听并打开 10 轨项目 ↗](https://xiaozealer.github.io/kakapo/three-knocks/)** · [下载包含 46 个片段的项目](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj)

<details>
<summary><strong>观看演示，查看对话和提示词</strong></summary>

https://github.com/user-attachments/assets/33a80265-9109-496d-a4da-618d7f07f49d

Kakapo 将 EPUB 拆成四个角色的台词。我们指导了每句台词的表演，让 AI Kakapo 配合对白安排音效，然后又提了一个要求。

> 给本章开头生成 32 秒的纯音乐。低沉、律动的大提琴，配上令人不安的持续低音，营造心理恐怖的氛围。不要旋律，不要人声。结尾不加音乐，保留已有的音效。

[![AI Kakapo 对话展示五个音效的时间点和追加大提琴配乐的要求，旁边是剧本和多轨时间线。](docs/media/readme/lighthouse-ai.jpg)](docs/media/readme/lighthouse-ai.jpg)

截图中的五个音效由单独安装的 Sony Woosh 插件生成。该插件仅限非商业用途，未随 Kakapo 一起提供。

<a href="docs/media/readme/lighthouse-cues.jpg"><img width="49%" src="docs/media/readme/lighthouse-cues.jpg" alt="请求并预览五处音效"></a> <a href="docs/media/readme/lighthouse-score.jpg"><img width="49%" src="docs/media/readme/lighthouse-score.jpg" alt="已应用的音效与配乐要求"></a>

</details>

制作自己的有声书时，可以导入 EPUB、PDF 或文本文件，逐句检查说话人和语气。通过[场景计划](docs/ASSISTANT.md#produce-scenes-from-a-book)，让环境声贯穿多句对白，在关键时刻加入音效。

## AI Kakapo

选中一段录音，打开 **AI Kakapo**，试试说“剪掉开头说错的那句，保留开场白和提问。”先听听衔接是否自然，再应用修改。[试试给对白降噪、加雨声，让配乐淡入](docs/USAGE.md#try-the-edit-in-the-readme-banner)。

| 使用方式 | 从哪里开始 |
| --- | --- |
| 本地运行 | [选择本地大语言模型或对话服务](docs/ASSISTANT_MODELS.md#choose-local-models-by-role)。对话、表演指导和试听检查可以分别使用不同的模型。 |
| 使用 API 密钥 | 在个人项目中，选择 **AI Kakapo → 使用云端模型**，开启一次 [OpenAI 或 Anthropic 对话](docs/ASSISTANT.md#start-a-cloud-chat)。服务商会收到对话及相关文本。发送视频画面需要另行授权。 |
| 使用 Claude Code 或 Codex | [通过 MCP 连接](docs/ASSISTANT.md#connecting-an-outside-agent-mcp)。用 `mcp-audio` 生成声音，或用 `mcp --context` 向工作室提交剪辑建议，供你审核。 |
| 自己开发客户端 | 通过[本地对话 API](docs/ASSISTANT.md#local-conversation-api) 跟踪任务、查看提案并请求预览。 |

**智能体访问权限**可按需开启。持有临时密钥的受信任 MCP 客户端可以查看视频画面。你还可以分别允许它读取已保存的音效表，或每次试听最多 12 秒新渲染的音效。智能体可以[提出修改](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply)，是否渲染和应用由你决定。

## 接入自己的模型

- **已经下载过模型？** 用 **模型 → 扫描模型目录**，[复用 ComfyUI、audio.cpp 或 Hugging Face 目录中的兼容文件](docs/MODELS.md#reuse-a-model-you-already-have)。
- **想试新模型？** 选择 **模型 → 添加模型 → 搜索 Hugging Face**，查看运行环境、下载大小和[预计内存占用](docs/MODELS.md)。更换音效模型时，旁白和配乐模型都可以保持不变。
- **使用 NVIDIA 显卡？** 查看 [Windows 和 Linux 支持情况](docs/MODELS.md#windows-and-linux)，或[连接本地语音服务](docs/MODELS.md#local-speech-server)。MLX 模型需要 Apple 芯片。

## 技能与插件

在 **设置 → 技能与插件 → 社区** 浏览[公共目录](docs/COMMUNITY.md#community-registry)。

| 分享技能 | 开发插件 |
| --- | --- |
| 教智能体如何处理一类任务，例如剪辑对白时保留连续的室内底噪。[编写或导入 Markdown](docs/ASSISTANT.md#share-a-skill)，审核并启用后，在对话中输入 `/` 选择技能。 | 添加智能体可以使用的音效、模型或工作流。试试[制作播客滤镜](docs/PLUGINS.md#podcast-rescue)或[接入新模型](docs/PLUGINS.md#quick-start)。运行第三方代码前请先检查。 |

## 分享项目

**发送文件。** 选择 **⋯（项目操作）→ 保存项目文件 → 只保留在用的版本**，把 `.vsproj` 文件发给对方。对方选择 **项目 → + → 新建项目 → 打开项目文件**，就能得到一份可以继续编辑的副本。

**生成链接。** 先自行上传项目，取得路径以 `.vsproj` 结尾的公开 HTTPS 下载直链，文件不超过 512 MiB。在支持项目链接的版本中，选择 **项目 → + → 新建项目 → 打开项目链接**，粘贴直链，点击 **复制 Kakapo 链接**。对方核对来源后选择 **下载并打开** 即可，无需智能体密钥。

**分享前请检查内容。** Kakapo 不会替你上传项目。任何拿到链接的人都能下载文件。即使剪短了片段，文件里也可能有完整的原始录音、提示词和备注。[分享指南](docs/PROJECT_LINKS.md)

## 预告片

<details>
<summary><strong>观看原版预告片 · 1:28</strong></summary>

https://github.com/user-attachments/assets/57fd45c9-b19a-45d9-952a-fe3d5f088064

</details>

## 工作室演示

完整演示共 10 分 17 秒。展开下列章节，打开声音即可观看。

<details>
<summary><strong>1 · 用 AI Kakapo 剪辑播客、设计音效和配乐 · 3:24</strong></summary>

https://github.com/user-attachments/assets/7c693997-27e8-4d03-bef9-3e36ba726625

</details>

<details>
<summary><strong>2 · 导入 EPUB、分配角色、指导表演并混音《三声敲门声》 · 3:54</strong></summary>

https://github.com/user-attachments/assets/fea11b44-56a8-483c-ba85-d13288e675ed

</details>

<details>
<summary><strong>3 · 生成歌曲、转换歌声、使用插件和模型 · 2:59</strong></summary>

https://github.com/user-attachments/assets/89251cc8-f95d-47e0-a7f7-bc9803f80966

</details>

## 音频试听

展开示例，打开声音试听。

<details>
<summary><strong>表演指导 · 原声与指导后对比</strong></summary>

伊莱亚斯先说“把那东西关掉！”，玛拉接着说“可你已经死了。”听听两人的语气有什么变化。

**指导前 · 原声**

https://github.com/user-attachments/assets/a1883cec-f553-47d3-9153-3c6198d61966

**指导后 · 喊声与耳语**

https://github.com/user-attachments/assets/866415b9-ec4c-43a3-bc63-26d42bdf3dbf

</details>

<details>
<summary><strong>歌声转换 · 原唱与 Zealer 对比</strong></summary>

先听原唱，再听 Zealer 在同一段伴奏下降低一个八度演唱。

**转换前 · 原唱**

https://github.com/user-attachments/assets/4de5a347-dc64-4def-975b-60d8b95f8cb5

**转换后 · Zealer**

https://github.com/user-attachments/assets/166f31fe-2f23-4b92-aedc-12bae685d225

</details>

<details>
<summary><strong>Field Notes · 播客 · 0:32</strong></summary>

https://github.com/user-attachments/assets/37f4c1be-8a72-4e09-b220-fba7b2d1840a

</details>

<details>
<summary><strong>After Hours · 原创歌曲 · 0:19</strong></summary>

https://github.com/user-attachments/assets/9a28cbcd-52cf-4fdb-a325-e6f9ceafcc25

</details>

<details>
<summary><strong>Nightfall · 插件音效 · 0:13</strong></summary>

https://github.com/user-attachments/assets/00a88f06-bb94-4a50-a78c-8cd6d9e7cca9

</details>

## 指南与社区

[使用指南](docs/USAGE.md) · [AI Kakapo](docs/ASSISTANT.md) · [iPhone](docs/IPHONE.md) · [插件 SDK](sdk/README.md) · [架构](docs/ARCHITECTURE.md) · [在 r/kakapoai 分享你的混音](https://www.reddit.com/r/kakapoai/)

Breeze TTS 2 声音设计功能需要 Apple 芯片，仅限非商业用途。

## 模型与许可证

[Kakapo Studio](LICENSE) 采用 **AGPL-3.0-only**，[插件 SDK](sdk/LICENSE) 采用 **Apache-2.0**。
各组件的适用范围和例外见[许可说明](docs/LICENSING-SCOPE.md)。向 Studio 提交实质性贡献时，需接受允许商业再许可的[贡献者许可协议](docs/CLA.md)。
仅向 SDK 提交贡献时适用 Apache-2.0，无需签署该协议。详见[贡献指南](.github/CONTRIBUTING.md)。

模型权重需单独下载，请查看各模型及其输出的[许可说明](docs/LICENSING.md)。
IndexTTS 通过[独立的可选组件](docs/OPTIONAL-WORKERS.md)提供，需另行安装并遵守其许可协议。

**Built with Fish Audio**。[Fish Audio Drama 3](https://huggingface.co/fishaudio/drama-3) 和 [MLX 转换版](https://huggingface.co/zealerx/drama-3-mlx-4bit) 适用 [Fish Audio Community License](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE)。
电子书读取功能部分改编自 [ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook)。第三方署名见 [NOTICE](NOTICE)。

克隆声音前请征得说话人同意。发布经过编辑的语音时，请明确说明。

![Kakapo · Open-source audio studio. Bring your own LLM and audio models. Snowball Fight and Three Knocks.](docs/media/readme/banner-en.svg)

<p align="center"><strong><a href="https://github.com/xiaozealer/kakapo/releases/latest">Download Kakapo</a></strong> · <a href="https://xiaozealer.github.io/kakapo/">Demos</a> · <a href="docs/USAGE.md">Guide</a> · <a href="https://www.reddit.com/r/kakapoai/">r/kakapoai</a> · <a href="README_zh-CN.md">中文</a></p>

**Kakapo is an open-source audio studio.** Bring your own LLM and audio models to edit a podcast, make music, direct an audiobook or add sound to video.

> Cut the false start. Keep the welcome and the question.

Tell [AI Kakapo](docs/USAGE.md#edit-dialogue-with-ai-kakapo) what to change in plain English. It reads the timeline and chooses tools, including [plugins](docs/PLUGINS.md#quick-start) you’ve added. Preview the cut before applying it, then adjust any clip by hand.

## Quick start

Kakapo runs on macOS (Apple silicon), Windows 11 and Linux. Windows and Linux builds are experimental. [Installation help](docs/USAGE.md#packaged-previews)

**Try an edit without a GPU, model or API key.** Download [Last Train Home](https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train.vsproj) or [Three Knocks](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj). Choose **Projects → + → New Project → Open Project File** to edit the included audio.

Video sound effects (including Snowball Fight), **Open in Kakapo** and **Share** require a build newer than v0.6.1. [Run from source](docs/USAGE.md#setup)

## Snowball Fight · Sound for a silent film

https://github.com/user-attachments/assets/7d147193-59e4-4c69-a667-9112b1a5f204

We used **AI Kakapo with Codex over MCP** to add sound to [Louis Lumière’s 1896 film](https://commons.wikimedia.org/wiki/File:Bataille_de_neige_(1896).webm). Claude helped time the effects. We picked the takes and mixed them. For your own video, a [local vision-language model (VLM)](docs/SOUND_FOR_PICTURE.md#models) can suggest what to play and when.

**[Open Snowball Fight in Kakapo](https://xiaozealer.github.io/kakapo/snowball/)** · [Download · 59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj) · [See the 15-track timeline](docs/SHOWCASE.md#snowball-fight--sound-for-a-silent-film)

## Three Knocks · From EPUB to audio drama

https://github.com/user-attachments/assets/33a80265-9109-496d-a4da-618d7f07f49d

Mara hears her mother’s voice on the lighthouse radio. Her mother is dead. We cast four voices for a chapter of *The Lighthouse*. **AI Kakapo with Qwen3.5 4B** timed the effects and music around the dialogue.

**[Open Three Knocks in Kakapo](https://xiaozealer.github.io/kakapo/three-knocks/)** · [Download · 22 MiB](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj) · [See the prompts and 10-track mix](docs/SHOWCASE.md#three-knocks--from-epub-to-audio-drama)

Both projects are **for noncommercial use**. They include effects from a separate [Sony Woosh](https://github.com/SonyResearch/Woosh#license) plugin. Three Knocks uses [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE) for voice design (Apple silicon, noncommercial use only).

## Start with your own material

| Start with | What you can do |
| --- | --- |
| [A recording](docs/PROJECTS.md#field-notes) | Cut a repeated line, clean up dialogue and lower the music when the host speaks. |
| [A video](docs/SOUND_FOR_PICTURE.md#try-it-in-studio) | “Follow the footsteps across the room. Let the door click shut, then leave the room quiet.” |
| [A book](docs/ASSISTANT.md#produce-scenes-from-a-book) | Import an EPUB, PDF or text file. Cast the characters and direct each line. |
| [A description](docs/USAGE.md#design-a-voice) | “A lighthouse keeper in his sixties. Low, weathered, slow to answer.” |
| [Lyrics](docs/ASSISTANT.md#generating-music-with-a-local-model) | Generate a song, separate the vocals or [change the singer](docs/PROJECTS.md#change-the-singer) with permission. |

[Studio tour and audio samples](docs/SHOWCASE.md)

## AI Kakapo

Use a [local LLM](docs/ASSISTANT_MODELS.md#choose-local-models-by-role), bring an [OpenAI or Anthropic API key](docs/ASSISTANT.md#start-a-cloud-chat), or [connect Claude Code or Codex over MCP](docs/ASSISTANT.md#connecting-an-outside-agent-mcp). You approve edits in Studio. An external agent needs your approval to [see video frames or review new effects](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply).

- **Models** · [Scan a folder](docs/MODELS.md#reuse-a-model-you-already-have) or search Hugging Face. Choose separate models for speech, music and effects. [Check hardware requirements](docs/MODELS.md).
- **Skills** · Give the agent [reusable instructions in Markdown](docs/ASSISTANT.md#share-a-skill), like keeping room tone across dialogue cuts.
- **Plugins** · Add a [filter](docs/PLUGINS.md#podcast-rescue), model or workflow. AI Kakapo can find the right plugin from your request without you naming it.

[Browse community skills and plugins](docs/COMMUNITY.md#community-registry) under **Settings → Skills & plugins → Community**.

## Share a project

Choose **Share → Save .vsproj** on the timeline. Send the file directly, or host it yourself. To make a link, paste the public HTTPS file address into **Share** and choose **Copy link**. Kakapo doesn’t upload your project.

[Check the file before sharing](docs/PROJECT_LINKS.md#share-your-own-work). The project may include full recordings behind trimmed clips, along with prompts and notes.

## Guides and community

[User guide](docs/USAGE.md) · [Local API](docs/ASSISTANT.md#local-conversation-api) · [Plugin SDK](sdk/README.md) · [iPhone](docs/IPHONE.md) · [Architecture](docs/ARCHITECTURE.md) · [Share your mix on r/kakapoai](https://www.reddit.com/r/kakapoai/)

## Models and licence

[Kakapo Studio](LICENSE) uses **AGPL-3.0-only**. The [plugin SDK](sdk/LICENSE) uses **Apache-2.0**.
See the [license map](docs/LICENSING-SCOPE.md) for exceptions. Substantive Studio contributions require
a [contributor agreement](docs/CLA.md) that permits commercial relicensing. SDK-only contributions
follow Apache-2.0 without a CLA. See [Contributing](.github/CONTRIBUTING.md).

Model weights are downloaded separately.
Review the terms for each model and its outputs in the [licensing guide](docs/LICENSING.md).
IndexTTS uses an [optional external worker](docs/OPTIONAL-WORKERS.md) and has its own license.

**Built with Fish Audio.** [Fish Audio Drama 3](https://huggingface.co/fishaudio/drama-3) and its
[MLX conversion](https://huggingface.co/zealerx/drama-3-mlx-4bit) use the
[Fish Audio Community License](https://huggingface.co/fishaudio/drama-3/blob/main/LICENSE).
The ebook reader adapts parts of [ebook2audiobook](https://github.com/DrewThomasson/ebook2audiobook).
See [NOTICE](NOTICE) for third-party credits.

Only clone a voice with the speaker’s consent. Disclose when speech has been edited.

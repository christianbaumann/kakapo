![Kakapo · Open-source audio studio. Bring your own LLM and audio models. Snowball Fight and Three Knocks.](docs/media/readme/banner-en.svg)

<p align="center"><strong><a href="https://github.com/xiaozealer/kakapo/releases/latest">Download Kakapo</a></strong> · <a href="https://xiaozealer.github.io/kakapo/">Demos</a> · <a href="#quick-start">Quick start</a> · <a href="#share-a-project">Share a project</a> · <a href="#studio-tour">Studio tour</a> · <a href="#audio-gallery">Audio samples</a> · <a href="docs/USAGE.md">Guide</a> · <a href="https://www.reddit.com/r/kakapoai/">r/kakapoai</a> · <a href="README_zh-CN.md">中文</a></p>

Kakapo is an open-source audio studio. Bring your own LLM and audio models to edit a podcast, direct an audiobook or add sound to video. Describe the edit, listen to a preview and adjust individual clips on the timeline.

## Snowball Fight · Sound for a silent film

We used **AI Kakapo** to give [Louis Lumière’s 1896 silent film](https://commons.wikimedia.org/wiki/File:Bataille_de_neige_(1896).webm) a soundtrack. **Codex connected to Kakapo via MCP** and worked with Claude to time the sounds to the action. You can also try a [local vision-language model (VLM)](docs/SOUND_FOR_PICTURE.md#models) with your own video.

https://github.com/user-attachments/assets/7d147193-59e4-4c69-a667-9112b1a5f204

**[Watch and open Snowball Fight in Kakapo ↗](https://xiaozealer.github.io/kakapo/snowball/)** · [Download project · 59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj)

<details>
<summary><strong>Inside the mix · 15 tracks, 252 clips</strong></summary>

![Snowball Fight paused at 13.1 seconds with the bicycle sounds and metal impacts on separate tracks.](docs/media/readme/snowball-studio.jpg)

Kakapo rendered the effects locally from a saved cue sheet with a separate [Sony Woosh](https://github.com/SonyResearch/Woosh#license) plugin. We chose takes and adjusted the mix. The project includes the finished audio.

[How to reuse a cue sheet](docs/SOUND_FOR_PICTURE.md#recreate-a-directed-mix) · [How an agent can review effects](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply)

</details>

## Three Knocks · From EPUB to audio drama

Mara hears her mother’s voice on the lighthouse radio. Her mother is dead. We turned a chapter of *The Lighthouse* into a four-voice audio drama with **AI Kakapo and Qwen3.5 4B** timing the effects and score around the dialogue.

https://github.com/user-attachments/assets/33a80265-9109-496d-a4da-618d7f07f49d

**[Listen and open the 10-track project ↗](https://xiaozealer.github.io/kakapo/three-knocks/)** · [Download all 46 clips as a project](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj)

<details>
<summary><strong>Production notes and prompts · 10 tracks, 46 clips</strong></summary>

Kakapo split the EPUB into lines for four voices. We directed the performances, asked AI Kakapo to place effects against the dialogue, then asked for one more change.

> Generate 32 seconds of instrumental music for the beginning of this chapter. Low pulsing cello and an unsettling sustained bass drone, psychological horror, no melody, no vocals. Leave the ending without music. Keep the existing effects.

[![AI Kakapo shows the timing of five effects and a follow-up request for a cello score beside the chapter script and multitrack timeline.](docs/media/readme/lighthouse-ai.jpg)](docs/media/readme/lighthouse-ai.jpg)

The five effects shown here used a separate Sony Woosh plugin marked for noncommercial use. Kakapo does not include that plugin.

<a href="docs/media/readme/lighthouse-cues.jpg"><img width="49%" src="docs/media/readme/lighthouse-cues.jpg" alt="Request and preview five sound effects"></a> <a href="docs/media/readme/lighthouse-score.jpg"><img width="49%" src="docs/media/readme/lighthouse-score.jpg" alt="Applied effects and follow-up score request"></a>

</details>

## Quick start

[Get the desktop app](https://github.com/xiaozealer/kakapo/releases/latest) for Apple silicon, Windows 11 or Linux. The native Windows and Linux builds are experimental and include Python. Editing the included audio requires no GPU, model download or API key. [Installation and verification](docs/USAGE.md#packaged-previews)

**On v0.6.1?** Start with **Three Knocks** or **Last Train Home**. Download the file and choose **Projects → + → New Project → Open Project File**. Snowball needs a build with video support. **Open in Kakapo** needs a desktop build with project links. Both features are newer than v0.6.1.

### Try the scene

| Project | Tracks |
| --- | --- |
| [Snowball Fight · 0:44](https://xiaozealer.github.io/kakapo/snowball/) · [59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj) | 15 |
| [Three Knocks · 0:56](https://xiaozealer.github.io/kakapo/three-knocks/) · [22 MiB](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj) | 10 |
| [Last Train Home · 0:16](docs/media/last-train.vsproj) | 4 |

Snowball Fight and Three Knocks are for noncommercial use. Both include [Sony Woosh](https://github.com/SonyResearch/Woosh#license) effects. Three Knocks also uses [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE) for voice design.

<details>
<summary><strong>Run from source on macOS or Linux</strong></summary>

On Linux, install the system tools first.

| Ubuntu or Debian | Fedora |
| --- | --- |
| `sudo apt-get update && sudo apt-get install git curl build-essential` | `sudo dnf install git curl tar procps-ng gcc gcc-c++ make` |

Run these commands on Apple silicon or Linux with an NVIDIA GPU.

```bash
git clone https://github.com/xiaozealer/kakapo.git
cd kakapo
KAKAPO_APP=none bash scripts/install.sh
bash scripts/launch.sh start
```

Open [localhost:8770](http://localhost:8770). You can skip the speech model during setup. [Requirements](docs/USAGE.md#requirements) · [Setup and updates](docs/USAGE.md#setup)

</details>

## Add sound to your own video

1. Drop a video onto the timeline. Choose **Add sound effects** and select up to 90 seconds.
2. Try “Follow the footsteps across the room. Let the door click shut, then leave the room quiet.” Use a local vision model, approve cloud analysis for this preview, or enter a **Timed cue** yourself.
3. Choose a compatible local effects model. Compare **Original**, **Effects only** and **Preview mix** against the picture.
4. Apply the preview, drag clips to adjust timing and export an MP4 or an audio mix.

[Video setup and permissions](docs/SOUND_FOR_PICTURE.md) · [Direct the scene with Claude Code or Codex](docs/SOUND_FOR_PICTURE.md#directing-with-an-external-agent)

## More ways to use Kakapo

<table>
<tr>
<td width="50%" valign="top"><a href="docs/PROJECTS.md#field-notes"><img src="docs/media/readme/podcast.jpg" width="100%" alt="Edit a podcast"></a><br><strong><a href="docs/PROJECTS.md#field-notes">Edit a podcast</a></strong><br>“Cut the false start. Keep the welcome and the question.”</td>
<td width="50%" valign="top"><a href="docs/USAGE.md#design-a-voice"><img src="docs/media/readme/voice-design.jpg" width="100%" alt="Design a voice"></a><br><strong><a href="docs/USAGE.md#design-a-voice">Design a voice</a></strong><br>“A lighthouse keeper in his sixties. Low, weathered, slow to answer.”</td>
</tr>
<tr>
<td width="50%" valign="top"><a href="docs/ASSISTANT.md#generating-music-with-a-local-model"><img src="docs/media/readme/vocal.jpg" width="100%" alt="Write a song"></a><br><strong><a href="docs/ASSISTANT.md#generating-music-with-a-local-model">Write a song</a></strong><br>“Turn these four lines into a late-night soul track with a warm lead vocal.”</td>
<td width="50%" valign="top"><a href="docs/PROJECTS.md#change-the-singer"><img src="docs/media/readme/conversion.jpg" width="100%" alt="Change the singer"></a><br><strong><a href="docs/PROJECTS.md#change-the-singer">Change the singer</a></strong><br>Separate the vocal, switch to an authorized voice and keep the backing.</td>
</tr>
</table>

### Make an audiobook

For your own book, import an EPUB, PDF or text file. Review speakers and delivery line by line. Use [Scene plan](docs/ASSISTANT.md#produce-scenes-from-a-book) to carry ambience between lines and place effects at specific moments.

## AI Kakapo

Select a recording, open **AI Kakapo** and try “Cut the false start. Keep the welcome and the question.” [Try a dialogue cleanup with rain and a music fade](docs/USAGE.md#edit-dialogue-with-ai-kakapo).

| How you want to work | Where to start |
| --- | --- |
| Run locally | [Choose a local LLM or chat server](docs/ASSISTANT_MODELS.md#choose-local-models-by-role). You can choose separate models for chat, direction and review. |
| Use an API key | In a personal project, choose **AI Kakapo → Use cloud model** for an [OpenAI or Anthropic conversation](docs/ASSISTANT.md#start-a-cloud-chat). The provider receives the chat and relevant text. Sending video frames requires separate approval. |
| Use Claude Code or Codex | [Connect through MCP](docs/ASSISTANT.md#connecting-an-outside-agent-mcp). Use `mcp-audio` to generate sounds or `mcp --context` to propose changes for review in Studio. |
| Build your own client | Use the [local conversation API](docs/ASSISTANT.md#local-conversation-api) to follow a run, inspect a proposal and request a preview. |

**Agent access** is optional. A trusted MCP client with a temporary key can inspect video frames. You can separately share the saved cue sheet and up to 12 seconds per request of newly rendered effects. The agent can [propose revisions](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply). You decide what to render and apply.

## Bring your own models

- **Already have weights?** Use **Models → Scan a folder** to [reuse compatible files](docs/MODELS.md#reuse-a-model-you-already-have) from ComfyUI, audio.cpp or Hugging Face.
- **Trying a new model?** Use **Models → Add model → Search Hugging Face**. Check the runtime, download size and [memory estimate](docs/MODELS.md). Swap the effects model without changing the narrator or music model.
- **Running on NVIDIA?** [Check Windows and Linux support](docs/MODELS.md#windows-and-linux) or [connect a local speech server](docs/MODELS.md#local-speech-server). MLX models require Apple silicon.

## Skills and plugins

Open **Settings → Skills & plugins → Community** to browse the [catalog](docs/COMMUNITY.md#community-registry).

| Share a skill | Build a plugin |
| --- | --- |
| Teach the agent how to approach a task. For example, keep the room tone across dialogue cuts. [Write or import Markdown](docs/ASSISTANT.md#share-a-skill), review it, enable it and type `/` in chat. | Add an effect, a model or a workflow that the agent can use. [Build a podcast filter](docs/PLUGINS.md#podcast-rescue) or [connect a new model](docs/PLUGINS.md#quick-start). Review third-party code before running it. |

## Share a project

Choose **Share → Save .vsproj** on the timeline. The editable copy includes the takes in use by default. You can include alternate takes and send the file directly.

For a browser link, host the file yourself and paste its direct public HTTPS address into **Share**. Choose **Copy link**. The address must end in `.vsproj` with no query parameters. The download limit is 512 MiB. Recipients can review the source in their browser, choose **Open in Kakapo** and confirm the download in Studio.

**Check before sharing.** Kakapo doesn’t upload the project for you. Anyone with the link can download it. Even a trimmed clip can include the full source recording, prompts and notes. [Sharing guide](docs/PROJECT_LINKS.md)

## Trailer

<details>
<summary><strong>Watch the original trailer · 1:28</strong></summary>

https://github.com/user-attachments/assets/57fd45c9-b19a-45d9-952a-fe3d5f088064

</details>

## Studio tour

Watch the full 10:17 tour in three parts. Expand a chapter and turn on sound.

<details>
<summary><strong>1 · Edit and score a podcast with AI Kakapo · 3:24</strong></summary>

https://github.com/user-attachments/assets/7c693997-27e8-4d03-bef9-3e36ba726625

</details>

<details>
<summary><strong>2 · Cast an EPUB, direct the voices and mix Three Knocks · 3:54</strong></summary>

https://github.com/user-attachments/assets/fea11b44-56a8-483c-ba85-d13288e675ed

</details>

<details>
<summary><strong>3 · Generate a song, change the singer and explore plugins and models · 2:59</strong></summary>

https://github.com/user-attachments/assets/89251cc8-f95d-47e0-a7f7-bc9803f80966

</details>

## Audio gallery

Expand a sample and turn on sound.

<details>
<summary><strong>Voice direction · Original vs. directed</strong></summary>

Elias says “Turn that thing off!” Then Mara says “But you’re dead.”

**Before · Original takes**

https://github.com/user-attachments/assets/a1883cec-f553-47d3-9153-3c6198d61966

**After · Shout and whisper**

https://github.com/user-attachments/assets/866415b9-ec4c-43a3-bc63-26d42bdf3dbf

</details>

<details>
<summary><strong>Singing voice conversion · Original vs. Zealer</strong></summary>

Hear the original singer, then Zealer one octave lower over the same backing track.

**Before · Original singer**

https://github.com/user-attachments/assets/4de5a347-dc64-4def-975b-60d8b95f8cb5

**After · Zealer**

https://github.com/user-attachments/assets/166f31fe-2f23-4b92-aedc-12bae685d225

</details>

<details>
<summary><strong>Field Notes · Podcast · 0:32</strong></summary>

https://github.com/user-attachments/assets/37f4c1be-8a72-4e09-b220-fba7b2d1840a

</details>

<details>
<summary><strong>After Hours · Original song · 0:19</strong></summary>

https://github.com/user-attachments/assets/9a28cbcd-52cf-4fdb-a325-e6f9ceafcc25

</details>

<details>
<summary><strong>Nightfall · Plugin effects · 0:13</strong></summary>

https://github.com/user-attachments/assets/00a88f06-bb94-4a50-a78c-8cd6d9e7cca9

</details>

## Guides and community

[User guide](docs/USAGE.md) · [AI Kakapo](docs/ASSISTANT.md) · [iPhone](docs/IPHONE.md) · [Plugin SDK](sdk/README.md) · [Architecture](docs/ARCHITECTURE.md) · [Share your mix on r/kakapoai](https://www.reddit.com/r/kakapoai/)

Voice design with Breeze TTS 2 requires Apple silicon and is limited to noncommercial use.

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

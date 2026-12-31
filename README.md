![Kakapo · Bring your own LLM and audio models to create, edit and mix with AI Kakapo. “Clean up the dialogue, add rain and fade in the music.”](docs/media/readme/banner-en.svg)

<p align="center"><strong><a href="https://github.com/xiaozealer/kakapo/releases/latest">Download Kakapo</a></strong> · <a href="#quick-start">Quick start</a> · <a href="#share-a-project">Share a project</a> · <a href="#studio-tour">Studio tour</a> · <a href="#audio-gallery">Audio samples</a> · <a href="docs/USAGE.md">Guide</a> · <a href="https://www.reddit.com/r/kakapoai/">r/kakapoai</a> · <a href="README_zh-CN.md">中文</a></p>

Kakapo is an open-source audio studio. Bring your own LLM and audio models to edit a podcast, direct an audiobook or add sound to video. Describe the edit, listen to a preview and adjust individual clips on the timeline.

## What did a snowball fight sound like in 1896?

**Turn on sound.** [Louis Lumière’s film](https://commons.wikimedia.org/wiki/File:Bataille_de_neige_(1896).webm) was silent. Listen for the bicycle at **0:13**.

https://github.com/user-attachments/assets/7d147193-59e4-4c69-a667-9112b1a5f204

**[Watch and open Snowball Fight in Kakapo ↗](https://xiaozealer.github.io/kakapo/snowball/)** · [Download project · 59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj)

Mute **Metal and wheels** and replay the fall. You’ll still hear the rider hit the snow. Solo **Bicycle** to hear the tire slip, the pedal scrape and the spokes wind down.

<details>
<summary><strong>Inside the mix · 15 tracks, 252 clips</strong></summary>

![Snowball Fight paused at 13.1 seconds with the bicycle sounds and metal impacts on separate tracks.](docs/media/readme/snowball-studio.jpg)

We directed the timing, chose takes and adjusted the mix. Kakapo rendered the effects from a saved cue sheet with a separate [Sony Woosh](https://github.com/SonyResearch/Woosh#license) plugin. The project includes the finished sounds. Generating a fresh take can give a different result.

[How to reuse a cue sheet](docs/SOUND_FOR_PICTURE.md#recreate-a-directed-mix) · [How an agent can review effects](docs/SOUND_FOR_PICTURE.md#let-an-agent-check-its-work-before-apply)

</details>

## Quick start

[Get the desktop app](https://github.com/xiaozealer/kakapo/releases/latest) for Apple silicon, Windows 11 or Linux. The native Windows and Linux builds are experimental and include Python. Editing the included audio requires no GPU, model download or API key. [Installation and verification](docs/USAGE.md#packaged-previews)

**On v0.6.1?** Start with **Three Knocks** or **Last Train Home**. Download the file and choose **Projects → + → New Project → Open Project File**. Snowball needs a build with video support. **Open in Kakapo** needs a desktop build with project links. Both features are newer than v0.6.1.

### Try the scene

| Project | First edit |
| --- | --- |
| [Snowball Fight · 0:44](https://xiaozealer.github.io/kakapo/snowball/) · [59 MiB](https://xiaozealer.github.io/kakapo/snowball/Snowball.vsproj) | Scrub to the bicycle fall and move the metal impact a few frames. |
| [Three Knocks · 0:56](https://xiaozealer.github.io/kakapo/three-knocks/) · [22 MiB](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj) | Solo **Door** at 0:32. Each knock layers a strike, a hollow tap and the wood ringing out. |
| [Last Train Home · 0:16](docs/media/last-train.vsproj) | Solo the footsteps, then bring back the score. |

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

### Three Knocks

In this chapter of *The Lighthouse*, Mara hears her mother through the radio at **0:16**. At **0:50**, listen to where the same voice comes from.

**[Listen and open the 10-track project ↗](https://xiaozealer.github.io/kakapo/three-knocks/)** · [Download all 46 clips as a project](https://xiaozealer.github.io/kakapo/three-knocks/Three-Knocks.vsproj)

<details>
<summary><strong>Watch the scene and see the prompts</strong></summary>

https://github.com/user-attachments/assets/33a80265-9109-496d-a4da-618d7f07f49d

Kakapo split the EPUB into lines for four voices. We directed the performances, asked AI Kakapo to place effects against the dialogue, then asked for one more change.

> Generate 32 seconds of instrumental music for the beginning of this chapter. Low pulsing cello and an unsettling sustained bass drone, psychological horror, no melody, no vocals. Leave the ending without music. Keep the existing effects.

[![AI Kakapo shows the timing of five effects and a follow-up request for a cello score beside the chapter script and multitrack timeline.](docs/media/readme/lighthouse-ai.jpg)](docs/media/readme/lighthouse-ai.jpg)

The five effects shown here used a separate Sony Woosh plugin marked for noncommercial use. Kakapo does not include that plugin.

<a href="docs/media/readme/lighthouse-cues.jpg"><img width="49%" src="docs/media/readme/lighthouse-cues.jpg" alt="Request and preview five sound effects"></a> <a href="docs/media/readme/lighthouse-score.jpg"><img width="49%" src="docs/media/readme/lighthouse-score.jpg" alt="Applied effects and follow-up score request"></a>

</details>

For your own book, import an EPUB, PDF or text file. Review speakers and delivery line by line. Use [Scene plan](docs/ASSISTANT.md#produce-scenes-from-a-book) to carry ambience between lines and place effects at specific moments.

## AI Kakapo

Select a recording, open **AI Kakapo** and try “Cut the false start. Keep the welcome and the question.” Listen to the join before applying it. [Try a dialogue cleanup with rain and a music fade](docs/USAGE.md#try-the-edit-in-the-readme-banner).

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

**Send a file.** Choose **⋯ (Project actions) → Save Project File → Only the takes in use**. Send the `.vsproj` file. The recipient chooses **Projects → + → New Project → Open Project File** to get an editable copy.

**Make a link.** Host the file at a public HTTPS address with a path ending in `.vsproj` (up to 512 MiB). In a build with project links, choose **Projects → + → New Project → Open Project Link**. Paste the address and choose **Copy Kakapo link**. The recipient checks the source and chooses **Download and open**. No agent key is needed.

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

Elias says “Turn that thing off!” Then Mara says “But you’re dead.” Listen for how their delivery changes.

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

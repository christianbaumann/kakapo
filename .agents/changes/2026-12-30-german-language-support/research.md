# German model gaps: research (2026-12-30)

Sources are model cards, papers and repo manifests. Nothing was downloaded or run. "Unconfirmed" = no source found. Sizes are download sizes, not measured memory.

## Verdict

| Gap | Result | Follow-up |
|---|---|---|
| Line editing | Not available: no released editor found that states German editing | 13 (optional probe) |
| Mood scoring | Not available: one small German-only classifier | 12 |
| Built-in voices | Candidates exist, none tested | 10, 11 |

## Today

| Plugin | Languages | Source |
|---|---|---|
| `dots.tts-edit` | "supports English and Mandarin speech editing" | [card](https://huggingface.co/dots-studio/dots.tts.edit), [manifest](../../../src/kakapo/plugins/dots.tts-edit/plugin.toml) |
| `astar.meralion-ser` | English, Chinese, Malay, Tamil; "Limited support for Thai, Indonesian, and Vietnamese" | [card](https://huggingface.co/MERaLiON/MERaLiON-SER-v1), [manifest](../../../src/kakapo/plugins/astar.meralion-ser/plugin.toml) |
| `hexgrad.kokoro-82m` | no German voice | [VOICES.md](https://huggingface.co/hexgrad/Kokoro-82M/blob/main/VOICES.md) |

## Runtimes with `de`

From [audio.cpp](../../../src/kakapo/plugins/kakapo.audio-cpp/families.toml), [transcribe.cpp](../../../src/kakapo/plugins/kakapo.transcribe-cpp/families.toml) and [diffusers](../../../src/kakapo/plugins/kakapo.diffusers/families.toml) `families.toml`:

- Speech, own voices (no cloning): `supertonic`, `voxtral_tts` (`de_male`, `de_female`; CC BY-NC), `lfm3_audio` (`german_female`, `german_male`; conditional), `magpie_tts`, `sanotts` German package (GPL-3.0, community), `libra_tts`, `gradium_phonon`, `kitten_tts` (last three: Apache-2.0, experimental or community; German sound of their presets not researched).
- Speech, cloning: `audio8_tts`, `chatterbox`, `confucius4_tts`, `cosyvoice3`, `kitten_tts2`, `kugelaudio`, `m5_tts`, `ming3_tts`, `moss_tts_local`, `moss_tts_nano`, `pocket_tts` (German package), `qwen3_tts`, `sopro_tts`, `voxcpm2`, `zonos2`, `zonos3`; non-commercial: `outetts`, `reverb`, `xtts_v2`
- Transcription (many) and ACE-Step lyrics: not relevant to these gaps
- No runtime family serves line editing or mood scoring

## Line editing

| Candidate | German, quoted | Editing languages | Licence | Platforms, memory |
|---|---|---|---|---|
| [FireRedTTS3-Instruct](https://huggingface.co/FireRedTeam/FireRedTTS3) | "Multilingual — 24 Languages", German [listed](https://github.com/FireRedTeam/FireRedTTS3), stated for FireRedTTS3-Base cloning, not Instruct | [evaluated zh, en only](https://arxiv.org/html/2608.17492); German editing unconfirmed. Words, speed, pitch, volume; no emotion edit listed | Apache-2.0 | PyTorch; GPU memory unconfirmed; [repo 20.8 GB](https://huggingface.co/FireRedTeam/FireRedTTS3/tree/main) (both variants) |
| [VoiceCraft-X](https://arxiv.org/html/2511.12347v1) | 11 languages incl. German | editing results for en, fr, it, pt, es; none for German | unconfirmed | 613M parameters. Weights: authors say they "will release"; no release confirmed |

Ruled out:

- [Step-Audio-EditX](https://huggingface.co/stepfun-ai/Step-Audio-EditX): Mandarin, English, Sichuanese, Cantonese, Japanese, Korean
- [Ming-UniAudio-Edit](https://arxiv.org/pdf/2511.05516): evaluated in Chinese and English
- [AuK](https://github.com/Tencent-Hunyuan/AuK): no language list; examples Chinese and English; about [25 GiB VRAM, 17 with offload](https://raw.githubusercontent.com/Tencent-Hunyuan/AuK/main/README.md); MIT

The runtime's `fireredtts3` family lists `zh` only and serves speech, not editing.

## Mood scoring

| Candidate | German | Licence | Platforms, memory | Limits |
|---|---|---|---|---|
| [padmalcom/wav2vec2-large-emotion-detection-german](https://huggingface.co/padmalcom/wav2vec2-large-emotion-detection-german) | name "german"; "trained on the emo-DB dataset" | Apache-2.0 | PyTorch; [1.27 GB](https://huggingface.co/padmalcom/wav2vec2-large-emotion-detection-german/tree/main); memory unconfirmed | accuracy not stated; EmoDB is small and acted ([535 utterances](https://github.com/emo-box/emobox)); labels have boredom, no surprised, so `emotion/1` needs a mapping |
| [emotion2vec+ large](https://huggingface.co/emotion2vec/emotion2vec_plus_large) | unconfirmed for the + classifier. German is named only for the [base representation model](https://github.com/ddlBoJack/emotion2vec) ("Mandarin, French, German, Italian") | "model-license" (terms not read) | PyTorch; [1.95 GB](https://huggingface.co/emotion2vec/emotion2vec_plus_large/tree/main) | studio replaced it with MERaLiON after a Chinese comparison ([emotion.py](../../../src/kakapo/emotion.py)) |

Ruled out:

- [SenseVoiceSmall](https://huggingface.co/FunAudioLLM/SenseVoiceSmall): "supports Mandarin, Cantonese, English, Japanese and Korean"
- Audio LLMs: best German macro F1 0.33 (Qwen2-Audio) in [CAMEO](https://arxiv.org/html/2505.11051), Table 4

## Built-in voices

| Candidate | German, quoted | Voices | Licence | Platforms, size | In Kakapo |
|---|---|---|---|---|---|
| [Supertonic 3](https://huggingface.co/Supertone/supertonic-3) | "`de` \| German" | [10 presets](https://huggingface.co/Supertone/supertonic-3/tree/main/voice_styles), not German-specific | OpenRAIL-M | ONNX, no GPU; 99M parameters; [GGUF 193 MB q8](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/main/Supertonic-3-GGUF) | audio.cpp family lists `de` |
| [Pocket TTS German](https://huggingface.co/kyutai/pocket-tts) | "english, french, german, ..." | [`juergen`](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning) (German) | model CC-BY-4.0; voice licence unconfirmed | CPU, 100M parameters; [GGUF 128 MB q8](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/main/PocketTTS-GGUF/german), includes [`juergen`](https://huggingface.co/audio-cpp/audio.cpp-gguf/tree/main/PocketTTS-GGUF/german/embeddings) | audio.cpp German package; family is set up as cloning |
| [Canora German](https://huggingface.co/empiriolabsai/canora-german) | "German only" | `lena`, `jonas`, "designed voices" | Apache-2.0; needs espeak-ng (GPL) | ONNX 115 MB int8, 82M parameters | needs runtime work (audio.cpp Kokoro has no `de`) |
| [Kikiri Martin](https://huggingface.co/kikiri-tts/kikiri-german-martin), [Kokoro-de GGUF](https://huggingface.co/cstr/kokoro-de-hui-base-GGUF) (`df_victoria`, `dm_martin`) | "German single-speaker TTS model" | 1 to 4 | Apache-2.0 | GGUF 135 MB q8 (CrispASR runtime) | needs runtime work |
| [apptor-tiny-tts](https://huggingface.co/apptor/apptor-tiny-tts) | "A tiny German text-to-speech model" | `F2`, `M2` | Apache-2.0, vocoder MIT | CPU, ONNX: 21 MB model, 17 MB vocoder, 12 MB G2P | needs a plugin |
| [KugelAudio-0-Open](https://huggingface.co/kugelaudio/kugelaudio-0-open) | German among "strongest representation" | `default`, `clear` | MIT | "~19GB VRAM" | audio.cpp family, experimental |
| [LFM3-Audio-2B](https://huggingface.co/LiquidAI/LFM3-Audio-2B) | German in the speech language list | female, male | LFM Open License v1.0 (conditions not read) | CPU, GPU, MLX; memory unconfirmed | audio.cpp family, experimental |
| [Voxtral 4B TTS](https://huggingface.co/mistralai/Voxtral-4B-TTS-2603) | "... German, Italian ..." | 20 presets | CC BY-NC 4.0 | ">= 16GB" GPU | audio.cpp family; non-commercial |

Ruled out: [Magpie](https://huggingface.co/nvidia/magpie_tts_multilingual_357m) lists German but its 5 speakers are English; [Piper Thorsten](https://huggingface.co/rhasspy/piper-voices/blob/main/de/de_DE/thorsten/high/MODEL_CARD) (dataset CC0) is good data but audio.cpp ships only the English Piper package and Piper needs a new runtime path.

## Proposed follow-up tasks

10. **Listen to Supertonic 3 German.** Smallest step: runtime already lists `de`. Check long sentences, numbers, names; OpenRAIL-M use restrictions. Pass: add as German built-in voices.
11. **Listen to Pocket TTS German (`juergen`).** Confirm voice licence first; check that the preset is selectable through the runtime.
12. **Measure German mood scoring.** padmalcom, emotion2vec+ large and MERaLiON on German clips not from EmoDB, relative to each voice. Pass none: stays unavailable.
13. **Optional, low priority: probe FireRedTTS3-Instruct German editing.** Word substitution, speed, pitch on German lines. No emotion editing, so it would not replace dots.tts.edit fully.

Canora only if 10 and 11 fail: best-documented German-only option, but needs runtime work.

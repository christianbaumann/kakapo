# What has been verified

Hardware, software versions and model choices affect all measurements.

## Sound for picture

On Apple silicon, two independent MCP sessions used the same silent 43.7-second video and brief with a local Sony Woosh effects plugin. One client reviewed WAV excerpts and the other reviewed measurements. A test harness approved previews and applied the selected drafts in disposable projects. Both projects reopened with the same mix. MP4 exports preserved the original video stream and showed no measurable audio offset in the sampled windows.

This checks the [editing and review workflow](SOUND_FOR_PICTURE.md). Clients differ in their ability to hear audio. Neither run tested other GPUs or live cloud vision. No test recordings or model weights are bundled.

## Desktop preview installers

On Apple silicon, a test build exercised **Download Editor** in an empty workspace. The packaged app reopened the four-track *Last Train Home* project offline with a saved gain change. Exporting and reopening the project created a second copy. Both copies retained that change after installing the optional AI tools from cache. This test did not exercise Gatekeeper on a notarized download.

The Linux setup flow passed a simulated dependency install, cancellation and repeat installation. [Native desktop tests](https://github.com/xiaozealer/kakapo/actions/runs/52416487031) exercised installation, project saves, upgrade and rollback on GitHub’s Windows and Ubuntu runners.

## One set of builds for Linux and Windows (2026-12-25)

`scripts/runtimes_check.py` sets models up from their locks and runs one item on each: a line is spoken, then written down, cloned, edited, separated, translated and scored by the others.

On a rented Windows Server 2025 machine with an NVIDIA Tesla T4 (15 GB, driver 621.40), from the published desktop app's own Python with this source:

| Job | Model | Runtime | Device | GPU memory in use | Set-up | Run | Result |
| --- | --- | --- | --- | --- | --- | --- | --- |
| speech | `audio-cpp/audio.cpp-gguf/Kokoro-82M-GGUF` | kakapo.audio-cpp (vulkan) | vulkan | 1.1 GB | 3.3 s | 8.5 s | passed |
| speech | `kakao-enterprise/vits-ljs` | kakapo.transformers (cuda) | cuda | 0.4 GB | 17.7 s | 24.7 s | passed |
| listening | `openai/whisper-tiny.en` | kakapo.transformers (cuda) | cuda | 0.4 GB | 20.1 s | 23.5 s | passed |
| listening | `Systran/faster-whisper-tiny.en` | kakapo.faster-whisper (cuda) | cuda | 0.4 GB | 3.9 s | 9.7 s | passed |
| listening | `handy-computer/whisper-tiny.en-gguf` | kakapo.transcribe-cpp (vulkan) | Vulkan0 | 0.3 GB | 2.4 s | 5.5 s | passed |
| speech | `openbmb.voxcpm2` | voxcpm (cuda) | cuda | 5.6 GB | 20.3 s | 94.3 s | passed |
| listening | `qwen.qwen3-asr` | voxcpm (cuda) | – | 5.9 GB | 0.3 s | 32.5 s | passed |
| speakers | `nvidia.nemotron3-diarization` | voxcpm (cuda) | – | 0.7 GB | 0.3 s | 9.7 s | passed |
| separating | `kimberleyjensen.mel-band-roformer` | separate (cuda) | pytorch | 1.5 GB | 38.8 s | 36.5 s | passed |
| editing | `dots.tts-edit` | edit (cuda) | cuda | 5.7 GB | 12.6 s | 208.3 s | passed |
| translating | `qwen.qwen3.5-translate` | its own (cuda) | – | 8.3 GB | 16.2 s | 40.7 s | passed |
| mood | `astar.meralion-ser` | pipeline (cuda) | cuda | 1.6 GB | 23.4 s | 69.9 s | passed |
| quality | `sarulab.utmos22-strong` | pipeline (cuda) | cuda | 0.9 GB | 5.9 s | 6.7 s | passed |
| speech | `openbmb.voxcpm2` | voxcpm (cuda) | cuda | 5.6 GB | 0.2 s | 62.0 s | passed |
| listening | `funasr.paraformer-zh` | pipeline (cuda) | cuda | 1.1 GB | 11.8 s | 40.7 s | passed |
| directing | `kakapo.director-0.8b` | pipeline (cuda) | – | 1.8 GB | 27.9 s | 31.8 s | passed |
| directing | `kakapo.director-2b` | pipeline (cuda) | – | 3.9 GB | 0.2 s | 20.5 s | passed |
| cleaning | `rikorose.deepfilternet3` | its own (cpu-x86) | – | 0.2 GB | 52.4 s | 9.4 s | passed |
| music | `acestep.ace-step-1.5` | its own (cuda) | cuda | 11.9 GB | 151.4 s | 117.8 s | passed |

The two directors failed on their first run, because xgrammar needs Triton on an NVIDIA GPU and Triton has no Windows build. The table shows their second run, after Kakapo stopped using that part. A speech recognizer heard the spoken, cloned, edited, cleaned and Chinese lines as written. Nobody listened to the audio.

The desktop app's own backend was also started as the app starts it, in an empty workspace, and driven through the requests the Models and Voices pages make. Director 0.8B was set up, chosen, answered a chat and planned an edit:

| Computer | Set-up | Chat | Edit planned |
| --- | --- | --- | --- |
| Windows Server 2025, NVIDIA Tesla T4 | 26 s, model already downloaded | 27 s | 22 s |
| Windows 11 on Arm (emulating x64), no NVIDIA GPU | 140 s | 95 s | 84 s |
| Ubuntu 24.04 on Arm (x86-64 app under Rosetta), no NVIDIA GPU | 197 s | 30 s | 32 s |

The times include loading the model. On the T4 and on Ubuntu, a five-second recording was then uploaded as a new voice, and its clip came back with the right words, quality, pitch and mood. That took 163 s on the T4. On Ubuntu it needed more than 8 GB of memory, because Qwen3-ASR alone takes about 6 GB without a GPU.

On virtual machines without an NVIDIA GPU, the five small models passed on Windows 11 and Ubuntu 24.04, and DeepFilterNet 3 cleaned a noise recording on both. Stable Audio 3's packages install and load on both. Its weights need Stability's terms accepted, so it was not run.

Not tested: Linux with an NVIDIA GPU for the builds new there (ACE-Step 1.5, Stable Audio 3), GeForce cards, Windows 11 with an NVIDIA GPU, recording from a microphone, and waking from sleep.

## Local model setup

The source installer completed with model downloads disabled in fresh Ubuntu 22.04 containers on an NVIDIA RTX 5090 and an RTX PRO 6000. PyTorch detected both GPUs. Studio's import, connection and worker tests passed using temporary files and a loopback test server. These tests do not measure Drama 3 inference quality or verify the Windows launcher.

On the RTX 5090, [these settings](MODELS.md#drama-3-on-a-32-gb-rtx-5090) brought up the real `fishaudio/drama-3-int4` server with CUDA 13.0 and PyTorch 2.14.1. GPU memory use at readiness was 29,279 MiB. Studio detected the CUDA plugin, connected to the healthy server and listed it for narration without downloading another copy of the weights. We checked startup with and without an explicit narrator choice, then disconnected. No speech was generated in this test.

Chrome tests exercised local folder selection and the speech server connection, including retry after a failed health check. The browser tests use simulated model endpoints. Package manager tests use stand-ins for apt, dnf and yum.

## Runtime management on Apple silicon (2026-12-19)

In a disposable workspace, Settings installed MLX Audio 0.6.10 and Transformers 5.27.0.
Their workers loaded small synthetic Whisper and Wav2Vec2 models. Wav2Vec2 also ran on MPS.
The UI checks covered switching versions, pinning and unpinning a model, rollback and reactivation.
MLX-LM 0.32.2 was installed, rolled back and removed. MiniCPM5 answered an AI Kakapo prompt
through MLX-VLM 0.8.5. CUDA selection was simulated.
Real NVIDIA hardware remains unverified.

In the web UI, installing MLX Audio with local VoxCPM2 weights loaded the model in its worker.
The Speech picker enabled VoxCPM2 while it stayed open, Model library offered it for narration and the
editor accepted it. This check covered model loading and selection. It did not evaluate speech quality.
With Gemma 4 E4B as Reviewer, Studio blocked a rollback to a version without its audio support.
Pinning Gemma through the recovery action allowed rollback and kept audio input available after reload.

The rebuilt UI installed MLX-LM commit `7b35ab57159442082a64f0a8282ea61b4940cd17` through Experimental.
Gemma 4 E4B answered the validation prompt and passed the tool check before activation. Rollback restored
the bundled version. In separate AI Kakapo chats, MiniCPM5 and Gemma 4 E4B returned the expected
answers to short arithmetic prompts. These checks used existing weights and disposable role assignments.

Clean Apple silicon worker environments installed the Dots and IndexTTS text modules from pinned sources.
IndexTTS tokenized an English and Mandarin sample with the 2.0 checkpoint. Dots loaded its weights and
prepared a word substitution using a synthetic clip. Neither worker imported PyTorch.

The managed Reviewer returned finite scores for a synthetic voiced clip with Director 4B on Stable and
Experimental MLX-LM and with Gemma 4 E4B through the Stable environment’s MLX-VLM library. The Director 4B test
also switched from bundled to Experimental, requested delivery, word and background checks through the
Reviewer and rolled back. When the test forced the Director 4B worker to report audio as unsupported, the bundled
adapter completed that review. The next request ran on the managed worker again. Gemma completed a review
in the Stable worker and Studio blocked a rollback that would have removed its audio capability.
These checks verify audio processing. They do not measure accuracy on real takes.

## VoxCPM2 in German (2026-12-30)

On an M4 Max (128 GB), `mlx-community/VoxCPM2-bf16` spoke `tests/data/german_listening.txt` (13 lines: the opening of
Kafka's "Die Verwandlung", with modern punctuation (one comma more than Gutenberg #22367); numbers, dates and abbreviations; dialogue) through the plugin's worker, default steps and
guidance. It cloned two synthetic voices (female, male) from clips its own voice design made speaking German, three
seeds each. A voice whose clip is in another language was not checked.

**The author listened to the German audio and accepted it. NVIDIA (`cuda`) was not checked in German.**

- **Recognition.** Qwen3-ASR 1.7B (MLX bf16) heard 5.3% of words wrong (52 of 990, numbers compared as
  `spoken_words.comparison` does for `de`): 1.4% for Kafka, 12.7% for numbers and abbreviations, 0% for dialogue.
  Per voice and seed 3.0–7.9%. These count correct readings that the comparison does not match (`ca.` read as
  "circa", `bzw.` as "beziehungsweise", `7:45` in words, "ungeheuren"); with those four accepted it is 30 of 996
  words (3.0%), 1.0% for Kafka and 6.9% for numbers and abbreviations. Repeated differences: `z. B.` and `Goethestr.`
  garbled, `Uhr` missing after `7:45` in five of six takes. In one take `3. Stock` was heard as "Eichte Stock"; the
  comparison does not count "drei Stock" for it. The male voice also said an extra "Punkte" before the third line in two
  of three seeds. The recogniser's own mistakes are in these figures.
- **Volume.** RMS level over the 39 lines of a voice, standard deviation: female 1.7 dB, male 2.4 dB. The same voices
  speaking an English translation of the text: 1.5 dB and 2.4 dB. Within one run of the 13 German lines, loudest and
  quietest were 4.4–9.9 dB apart. No sample clipped. The mean of the three German sentences a volume target is relative
  to was 0.2 dB (female) and 1.2 dB (male) from the mean of the lines.
- **Direction words.** One German sentence, four seeds, level and length against no words. English `angry, loud` was
  louder (+1.8 and +5.0 dB); `sad, quiet` and `whisper` were quieter (−0.7 to −2.5 dB). German `wütend, laut`,
  `traurig, leise`, `flüsternd` and `schnell, hastig` showed no such pattern: the female voice stayed within 0.6 dB of
  no words, and the male voice was 1.3–1.6 dB louder with each of the four, `flüsternd` included. English
  `fast, hurried` shortened the takes a little (by up to 8%); German `schnell, hastig` made the female takes about 15%
  longer (2.7 s against 2.3 s) and left the male ones about the same. Acoustic measures only, on a small sample with
  large differences between seeds. The recogniser heard none of the direction words spoken. The Director writes its
  words in the line's language, so for German lines expect them to have little effect.
- **Strength.** These takes gave the model the words as written. There is no German degree vocabulary, and Studio
  (`tts/degree.py`) applies its English rules to German words: at the default strength of 0.8, `wütend, laut` is sent
  as `slightly wütend, laut`. German words changed that way were not measured.

## CosyVoice3 in German (2026-12-30)

On the same M4 Max, `mlx-community/Fun-CosyVoice3-0.5B-2512-8bit` (with `mlx-community/S3TokenizerV3`) spoke the same
text through the plugin's worker, cloning the same two reference clips (which VoxCPM2 designed) with their words, with the
same seeds, recogniser and measures. Its set-up from the lock needed no fix.

**No preference between the two models for German: unverified. Nobody has listened to this CosyVoice3 audio.**
CosyVoice3 runs on Apple silicon only.

| Words heard wrong | VoxCPM2 | CosyVoice3 |
| --- | --- | --- |
| all 13 lines | 5.3% (52 of 990) | 7.9% (78 of 990) |
| Kafka / numbers and abbreviations / dialogue | 1.4% / 12.7% / 0% | 0.8% / 20.3% / 1.7% |
| with the four readings above accepted | 3.0% (30 of 996) | 5.0% (50 of 996) |
| also accepting `z. B.`, `usw.` and `19,90 Euro` read out in full | 3.0% (30 of 997) | 1.1% (11 of 1012) |

- **Recognition.** CosyVoice3 read `19,90 Euro` as "neunzehn Euro neunzig", `z. B.` as "zum Beispiel" and `usw.` as
  "und so weiter", which the comparison does not match; the last row accepts these for both models. Repeated differences
  left: `Goethestr.` garbled. Single cases: `3. Stock` heard as "achter Stock", "sieben Mars" for `7:45`, "so weiter"
  missing at the end of one take, an extra word in two dialogue takes.
- **Length.** The 13 German lines took 83 s (female) and 88 s (male); VoxCPM2 took 69 s and 72 s.
- **Volume.** RMS level over the 39 lines of a voice, standard deviation: female 1.9 dB, male 1.8 dB (VoxCPM2 1.7 and
  2.4). The English translation: 1.2 dB and 1.3 dB. Within one run of the German lines, loudest and quietest were
  4.5–7.4 dB apart. The model's vocoder limits its output to 0.99 of full scale (`audio_limit`), and 18 of the 78 German
  line files reach that limit. The mean of the three German sentences a volume target is relative to was 2.0 dB (female)
  and 0.5 dB (male) above the mean of the lines.
- **Direction words** go to the model's instruct mode as an English sentence around the words. Against no words (which
  uses another mode, zero-shot, so the mode is part of each difference), female / male voice:

  | Words | Level (dB) | Words | Level (dB) |
  | --- | --- | --- | --- |
  | `angry, loud` | +5.5 / +3.7 | `wütend, laut` | +4.0 / +2.3 |
  | `sad, quiet` | +0.8 / −1.4 | `traurig, leise` | −0.1 / −0.6 |
  | `whisper` | +4.5 / +2.8 | `flüsternd` | +0.8 / −0.8 |
  | `fast, hurried` | +5.2 / +2.7 | `schnell, hastig` | +4.6 / +2.2 |

  A directed line was also longer (3.5–5.0 s against 3.0–3.3 s), except `fast, hurried` (2.8 s). `whisper` did not get
  quieter. The recogniser heard none of the direction words spoken. Acoustic measures only, four seeds. Female and male
  directed takes are not independent: their lengths are identical per seed, likely because instruct mode omits the
  clip's words, so the two columns are not two samples.

## Historical Director model checks

Checked on 2026-12-01 on an M3 Max (48 GB), using local Director 0.8B and 2B copies. The test ran 8 held-out requests of each of six steps
through `llm.ask` (MLX), with no other model loaded.

| | Loaded | Peak | Tokens per second | Split | Summary | Words | Sheet | Edit plan | Clip choice |
|---|---|---|---|---|---|---|---|---|---|
| Director 0.8B | 1.4 GB | 2.6 GB | about 150 | 2.2 s | 2.0 s | 0.9 s | 4.8 s | 0.8 s | 0.18 s |
| Director 2B | 3.5 GB | 4.7 GB | about 75 | 4.4 s | 3.9 s | 1.8 s | 9.8 s | 1.4 s | 0.39 s |

- Both load in about 2 s, and all 48 answers of each fitted their schema with nothing repaired.
- **The download**: in a new, empty workspace the Models sheet listed both with Download and the 0.8B as the one to
  start with. Download on the 0.8B showed its progress and finished in about half a minute: 9 files, `model.safetensors`
  2,214,590,296 bytes with the published SHA-256. It was the chat model at once (In use, listed in the Models popover),
  and Split into Lines (4 lines, 4.0 s with the model's load) and an edit plan were answered by it. Use, In use and
  the refusal to remove the one in use were checked with both models' local copies (the same files) linked in.
- Not measured here: their accuracy (the speaker scores in MODELS.md are their makers'), the 2B in PyTorch, either on
  an NVIDIA GPU, and casting, voice cards or tagging with these versions. Not run: downloading the 2B.

## Audio checks

Use the same passage, voice and reference clips for each take. Compare the words, speaker identity,
timing and emotional delivery separately. Keep the original until you have listened to the edit.
A mood classifier can score a naturally rough voice as angry even at rest. Compare each voice
against its own neutral recordings. A high similarity score alone cannot establish performance quality.

For a local regression check, run `python -m pytest -q tests/test_reviewer_listener.py tests/test_cinematic.py`.
Those tests exercise the review interface and editing behavior with stand-ins. They do not measure model quality.

## Earlier audio measurements

These selected results come from the development logs. They describe particular inputs, models and hardware. The source preview omits private recordings, checkpoints and training data. We did not rerun these benchmarks for the preview.

### Voice matching and delivery

- **Reference length, December 2.** A Drama 3 comparison used three voices with eight lines each, fixed seeds and 12 separate comparison clips per voice. Mean CAM++ cosine similarity rose from 0.670 with one reference to 0.736 with three. It rose for 23 of the 24 lines. The three references also supplied more audio, so this test cannot isolate the effect of clip count.
- **Classification, December 2.** On 300 CSEMOTIONS clips from ten actors across six categories, balanced accuracy was 66% for MERaLiON-SER-v1 and 52% for emotion2vec+ large. Relative to the speaker baseline, the scores were 62% and 54%. Both struggled with fear. Classifier scores alone cannot establish how convincing a performance sounds.
- **Mood prompting, December 7.** With four synthetic voices, four sentences and two seeds, the VoxCPM2 mild direction setting passed the acoustic gate on 1 of 32 angry requests and 0 of 32 sad requests. The plain control scored the same. These results apply to this prompting method and checkpoint.
- **Speech edits.** On a single emotion edit, turning on speaker guidance at strength 1.5 raised CAM++ similarity to the original take from 0.47 to 0.79 on MLX and from 0.50 to 0.75 on PyTorch. In a separate comparison, using the voice’s recordings as the reference improved similarity on all four lines tested. Neither test establishes how much emotion listeners hear.

### Recognition, rendering and separation

- **Recognition, December 2.** From a 25-hour audiobook, 150 randomly chosen clips were aligned against the printed Chinese text. Character error rates were 8.1% for Qwen3-ASR 1.7B and 10.1% for Paraformer-zh. The reading sometimes differed from the printed text.
- **Speech batches, December 2.** On a 48 GB M3 Max, 32 Drama 3 lines took 245.5 seconds one at a time, 142.3 seconds in batches of four and 108.3 seconds in batches of eight. Peak memory was 28.7 GB. Batch composition can affect the takes.
- **Voice design, December 2.** Breeze TTS 2 with mlx-audio 0.6.5 in bf16 took 0.93 seconds per second of audio on an M3 Max and peaked at 10.7 GB. The PyTorch version took 11.7 seconds for the same 3.4-second take. A separate 60-take comparison measured word accuracy, UTMOS and CAM++ for 8-bit and bf16 outputs.
- **MLX parity.** For captured Paraformer-zh inputs, the MLX and PyTorch implementations produced the same tokens. On an eight-second stereo sample, the difference from the PyTorch vocal output measured 128 dB below the reference for Mel-Band RoFormer and 130 dB below for BS-RoFormer. These comparisons measure agreement between implementations, not separation quality.

## Local project awareness

In the native Mac app with Qwen3.5 4B through MLX, the same question identified an empty timeline and a four-track project with four clips. The last cue began at 8.25 seconds and lasted three seconds. AI Kakapo reported the correct timeline length of 11.25 seconds. Follow-ups tracked a music track being muted and unmuted while an individual clip stayed muted.

A separate Chinese request returned one track, one clip and ten seconds for a different recording. Asked to add three seconds of thunder at the end of that recording, the model selected an installed plugin and supplied the ten-second start time. We checked the saved take and restored the original with Undo. These checks cover editor state and tool use with one local model. They do not test recognition of spoken words.

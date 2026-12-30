---
datetime: 2026-12-30T19:31:50+01:00
author: Christian Baumann
tags: [german, i18n, tts, audiobook]
---

# German language support

Goal: German works like English and Chinese. First user-visible result: German ebook to German audiobook.

Related:
- [Upstream issue #35](https://github.com/xiaozealer/kakapo/issues/35) (posted, open)
- [CONTRIBUTING](../../../.github/CONTRIBUTING.md), [ARCHITECTURE](../../../docs/ARCHITECTURE.md), [PLUGINS](../../../docs/PLUGINS.md), [VERIFIED](../../../docs/VERIFIED.md)
- Model cards: [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2), [CosyVoice3](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512), [dots.tts.edit](https://huggingface.co/dots-studio/dots.tts.edit), [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2)

## Current state

From code and manifests. Run: splitter, heading pattern, language fallback. No German audio yet.

```text
ebook ──> split ──────> cast/direct ──> speak ─────────> check ──────────> export
ebook.py  script.py     director.py     plugin.toml      book_workflow.py  ok
headings  Nr./bzw./     English         VoxCPM2 says     zh recogniser;
missed    23. Mai,      prompts         zh/en only       Qwen3-ASR has de
          "ich"         (unmeasured)
```

- `„…“` and `»…«` already work
- EPUB carries `de` through to speech; text without a tag resolves to `en` (`language.py`)

## Scope and stages

One PR per stage, as listed in #35; the tasks in `tasks/` are commits on the stage 1 branch. Stage 2 (German UI) has no tasks until it has its own design.

```text
01 split rules      (script.py)       independent
02 headings         (ebook.py)        independent
03 detection        (language.py)     independent ──> 04 book language
05 speech check     (spoken_words.py) independent ──> 06 VoxCPM2 German ──┬─> 07 CosyVoice3
09 gap research     (docs)            independent                         └─> 08 voice design
```

## Interfaces

```text
language.detect(text) -> "de" | None          conservative; None keeps today's behaviour
language.resolve()    explicit hints, detect(), script default
Shelf.lang(bid, n)    user choice, book metadata, detect(chapter text)
```

- User choice is stored as `lang_set` on the book, or on the chapter for own chapters; absent or empty means automatic
- Set through `PATCH /api/books/{id}`: `lang`, or `chapters: [{n, lang}]`
- Detection is not stored, so books already imported benefit

## Key Decisions

### Parity, delivered in two stages

- **Decision:** German matches English and Chinese, including the UI. Content first, UI second, one PR each.
- **Reason:** No unnecessary upstream PRs. Upstream can take content without a third UI language.
- **Trade-offs:** German users keep an English UI until stage 2. Stage 2 adds a string to every later change.

### Two speech models, chosen by ear

- **Decision:** Measure VoxCPM2 and CosyVoice3 in German and compare by listening.
- **Reason:** VoxCPM2 is the default, Apache-2.0, German listed. CosyVoice3 already declares `de`.
- **Trade-offs:** More test work. CosyVoice3 is Mac only, its set-up never run, licence unverified. Drama 3 rejected: German not named, conditional licence, 27 GB.

Changes: add `"de"` to the VoxCPM2 `speak/1` op (affects `mlx` and `cuda`; `cuda` stays unmeasured), update its `[about]` text, `tests/test_capabilities.py`, `docs/MODELS.md`. Add German sentences to `USUAL_TEXTS` in `tts/engine.py`; check levels in the listening test.

### Check with Qwen3-ASR plus number normalisation

- **Decision:** Reuse Qwen3-ASR; normalise German numbers and dates in the comparison with a small own module.
- **Reason:** It declares `de`, `untimed`, `own_text`, so `judge` selection should pick it when installed. Digits against spoken words would raise false errors.
- **Trade-offs:** German number code to maintain. `num2words` rejected: it depends on `docopt`, published as source only, and the Windows setup installs with `--only-binary :all:`.

Apply to both sides in `spoken_words.comparison` for `de`. A test proves the recogniser fallback.

### Built-in split rules and headings

- **Decision:** Extend the built-ins in `script.py` and `ebook.py`.
- **Reason:** Works with no setup. `script_options` cannot fix date ordinals.
- **Trade-offs:** Global rules also apply to other languages. No per-language profiles (too much for one language).

| Rule | Where | Examples |
|---|---|---|
| Abbreviations | `ABBREVIATIONS` | `nr`, `bzw`, `ca`, `ggf`, `vgl`, `str` |
| Ordinals before known nouns | `sentences()` | `23. Mai`, `12. Jahrhundert`, `3. Stock`, `2. Kapitel`, `5. Mal` |
| First person, pronouns | `_first_person`, `PRONOUNS` | `ich`, `mich`, `mir` |
| Headings | `HEADING` | `Kapitel 3`, `Teil`, `Prolog`, `Epilog`, `Vorwort`, `Erstes Kapitel` |

Ordinal fix covers a list of nouns, tested against real book text; unlisted nouns after `12.` still split.

### Automatic German detection, selector to correct it

- **Decision:** Untagged German text is detected as `de`. The user can override the language.
- **Reason:** Parity: English and Chinese need no setting. TXT and pasted text carry no tag.
- **Trade-offs:** Detection can be wrong on short or mixed text; one more control. Rejected: detection only, selector only.

Precedence: line tag, user choice, book metadata, detection, today's default.

- Detection: umlauts, `ß`, common German words; judged over the whole chapter text for books. Words shared with English (`die`, `war`, `man`) are no evidence. Dutch must not count; a detection library only if tests show it must
- Selector beside the Simplified switch (`editor/books.js`) and in the own-chapter view; shows the detected language
- Assistant action so AI Kakapo can set it; passes `scripts/audit_editor_actions.py --check`
- Strings in English and Chinese

### Models without German

- **Decision:** Research replacements; add those that pass a German listening test; document the rest as not available.
- **Reason:** Parity where possible, no untested claims.
- **Trade-offs:** Some features may stay without German. Research not done yet.

| Feature | Today | First lead |
|---|---|---|
| Line editing | dots.tts.edit: English, Mandarin | none |
| Voice design, starter voices | Breeze: English, Chinese | VoxCPM2 `design_voice/1`, German design undocumented |
| Mood scoring | MERaLiON declares no `de` | none |
| Built-in voices | Kokoro: no German | none |
| Strength words | `degree` vocabulary `zh`/`en` | add `de` if the model follows German words |

New plugins: licence files and facts, `verified = false`.

### Fork branches ready for upstream

- **Decision:** One branch per stage from upstream `main` (`xiaozealer/kakapo`), pushed to the fork.
- **Reason:** Upstream contribution stays possible.
- **Trade-offs:** Upstream process overhead, CLA acceptance by the author.

The fork's `main` carries the design and task files. They, `CLAUDE.md` and its `.gitignore` line stay out of every PR.

## Verification

- TDD; stand-in workers; no model or network in tests
- `ruff check src tests sdk`, `scripts/test.py`, also with `KAKAPO_BACKEND=cuda`
- Listening test on M4 Max (128 GB): Kafka, "Die Verwandlung" (public domain) plus written sentences with numbers, dates, abbreviations and dialogue; both models, Qwen3-ASR error rate plus the author's judgement
- `docs/VERIFIED.md`: model, hardware, method, limitations. `de` is declared only after this
- `docs/USAGE.md` for the new setting

## Open points

- Issue #35 does not mention automatic detection yet: comment to post
- Upstream answer to #35
- Stage 2 design: `LANG === "zh"` branches in `editor/locale.js`, `{en, zh}` pairs in manifests and server messages, manifest rules (and SDK copy). Needs its own design

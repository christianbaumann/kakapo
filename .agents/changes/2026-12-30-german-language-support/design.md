---
datetime: 2026-12-31T09:35:27+01:00
author: Christian Baumann
tags: [german, i18n, tts, audiobook]
---

# German language support

Goal: German works like English and Chinese. First result: German ebook to German audiobook.

Related:
- [Upstream issue #35](https://github.com/xiaozealer/kakapo/issues/35), [maintainer reply](https://github.com/xiaozealer/kakapo/issues/35#issuecomment-8237891964), [our answer](issue-35-reply.md) (local file)
- [Delivery rule](../../../.claude/rules/delivery-workflow.md) (fork only)
- [CONTRIBUTING](../../../.github/CONTRIBUTING.md), [ARCHITECTURE](../../../docs/ARCHITECTURE.md), [VERIFIED](../../../docs/VERIFIED.md)
- Model cards: [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2), [CosyVoice3](https://huggingface.co/FunAudioLLM/Fun-CosyVoice3-0.5B-2512)
- [Gap research](research.md), task files [tasks/](tasks/) (10-15; 01-09 are the prototype's history)

## Never in an upstream PR

```text
.agents/   .claude/   CLAUDE.md   its .gitignore line
```

No file under these paths, in any commit of a PR branch. PR branches start at `upstream/main`; the fork's `main` is never merged into them. Before each PR:

```bash
git log --format= --name-only upstream/main..<branch> | grep -E '^(\.agents|\.claude|CLAUDE\.md|\.gitignore)'   # must print nothing
```

## Maintainer's answer

| Point | Effect |
|---|---|
| Stage 1 accepted, smaller PRs liked | series instead of one PR per stage |
| German UI welcome, English fallback | later PRs need no German strings |
| Detect from metadata or content, with override | built |
| Easy to add languages, build on `script.py` rules | one place per language |
| Untested models stay "unverified" | matches |

## Current state

Prototype built and tested, not yet in this structure.

| Where | Content |
|---|---|
| Branch `2026-12-30-german-language-support` | tasks 01-06, 09 |
| `task/...-07` | CosyVoice3 figures; no listening comparison |
| `task/...-08` | German voice design; no listening acceptance |
| `listening/` in this folder (local) | audio: `voxcpm2/`, `cosyvoice3/`, `voice_design/` |

- VoxCPM2 German: accepted by ear; word error 5.3 % (Qwen3-ASR, M4 Max)
- German data is spread over `script.py`, `ebook.py`, `language.py`, `german_numbers.py`
- `upstream/main` has moved since the branch started; trial merge was clean

## PR series

One task file, one branch. Five PRs as announced in issue #35: PR 4 comes from the branch of task 14, which is built on task 13.

| Task / PR | Content | Takes from prototype | Built on |
|---|---|---|---|
| [10](tasks/10-language-pack.md) | language pack, splitting, headings, `detect()` | 01 02 03 | - |
| [11](tasks/11-speech-check-numbers.md) | speech check: numbers, dates | 05 | 10 |
| [12](tasks/12-voxcpm2-speaks-german.md) | VoxCPM2 speaks `de`, measurements | 06 07 | - |
| [13](tasks/13-detection-live.md) | untagged German resolves to `de` | 03 | 10 |
| [14](tasks/14-book-language-selector.md) | book language, selector, usage docs | 04 09 | 10 |
| [15](tasks/15-voice-design.md) | voice design, starter voices (waits for listening) | 08 | 14 |

```text
build     10  ->  11, 13  ->  14 (on 13)  ->  15;  12 (on 11)
open PRs  10 -> 11 -> 12 -> 13+14 -> 15
```

The PR order is stricter than the build order: 12 follows 11, its error rates rely on the number comparison; 13 and 14 follow 12, detected German asks for a `de` speech model.

## Language pack

```text
src/kakapo/languages/
  __init__.py   registry: code -> pack
  de.py         abbreviations, ordinal nouns, pronouns, first person,
                headings, detection words
  de_numbers.py number normaliser

pack ──> script.Rules (built-ins + pack) <── book script_options
```

| Consumer | Uses the pack when |
|---|---|
| `script.py` splitting and casting | the text's language is that code (given, else `detect()`) |
| `ebook.py` headings | always: the language is unknown while the book is read |
| `language.detect` | scores each pack's words; guards against English, Dutch, Scandinavian stay in `language.py` |
| `spoken_words.comparison`, `audio_review`, `arena` | `lang` is that code |

Tables already keyed by language stay where they are (`tts/engine.USUAL_TEXTS`, `casting/reference_texts.json`, starter voices).

## Interfaces and behaviour

```text
language.detect(text)  -> "de" | None        conservative
language.resolve()        explicit hints, detect(), script default
language.script_hint()    writing system only: sfx prompts, music descriptions, lyrics
Shelf.lang(bid, n)        user choice, book metadata, detect(chapter)
Shelf.auto_lang(bid)      shown as "Automatic (x)"
Shelf.voice_lang(bid)     voice design: "de" only if most of the first chapters are German
PATCH /api/books/{id}     lang, or chapters: [{n, lang}]; stored as lang_set; empty = automatic
```

Behaviour found while building, to keep:
- Names, umlauts, `ß` and words shared with other languages alone are no evidence for German
- German pronouns `du/er/es/sie/mir` only in German text (`Du` is also a name)
- Number normalisation also in Studio Review and the listening test's error rate
- A book's automatic language is read from its first 5 chapters
- Lines with audio keep their request when the language changes
- Added strings in English and Chinese

## Key Decisions

### Series of small PRs

- **Decision:** Five PRs, one open at a time; the next one is prepared stacked on it.
- **Reason:** The maintainer likes small PRs. Feedback on one PR changes one branch.
- **Trade-offs:** Slower to the full feature. Rejected: one stage 1 PR; all five open at once. The fork rule is one task = one branch = one PR.

### Rebuild the branches, do not replay commits

- **Decision:** New branches from `upstream/main`; copy the tested code into them. The stage branch stays as source until PR 15 is merged.
- **Reason:** The 25 commits hold fixes to code that the pack refactor moves.
- **Trade-offs:** Prototype history is lost upstream. Each PR needs its own tests and checks. Rejected: cherry-pick.

### One Python module per language

- **Decision:** A pack in `src/kakapo/languages/` feeds `script.Rules` and the other consumers. German is the first. English and Chinese stay where they are.
- **Reason:** Maintainer asks for easy extension, built on the existing rules. A new language is mostly one or two files; numbers are separate so that tasks 10 and 11 do not collide.
- **Trade-offs:** Two styles until en/zh move. Rejected: data files (TOML), number rules need code; moving en/zh, large change to shared code.

### German split rules only for German text

- **Decision:** Pack rules apply to text in that language. `detect()` ships in PR 10 for this, but `resolve()` uses it only from PR 13.
- **Reason:** Global rules joined sentences in other languages (`in room 12. April was there.`); every new language would add such effects.
- **Trade-offs:** Short unclear German text gets no German rules. Rejected: global built-ins, as in the prototype.

### Automatic detection, selector to correct it

- **Decision:** Untagged German text is detected. Metadata and the user's choice come first. Selector in the book sheet and under own chapter text; AI Kakapo can set it.
- **Reason:** English and Chinese need no setting. Maintainer asks for exactly this.
- **Trade-offs:** Detection can be wrong on short or mixed text. No detection library.

### Check with Qwen3-ASR and number normalisation

- **Decision:** Reuse Qwen3-ASR; compare German numbers and dates with own code.
- **Reason:** It declares `de`. Digits against spoken words raised false errors.
- **Trade-offs:** Code to maintain; times, currency, units, `§` still differ. Rejected: `num2words`, its dependency `docopt` has no wheel for the Windows setup.

### VoxCPM2 is the German speech model

- **Decision:** VoxCPM2 stays default and declares `de`. PR 12 gives the CosyVoice3 figures, marked "no preference, unverified" unless the author compares by ear.
- **Reason:** VoxCPM2 is Apache-2.0, runs on both backends and passed listening.
- **Trade-offs:** The planned comparison by ear is now optional. CosyVoice3: Mac only, licence question open. NVIDIA not checked.

### Voice design waits for listening

- **Decision:** PR 15 opens only after the author accepts the designed voices.
- **Reason:** German descriptions measured worse than English: 9 of 39 takes outside the pitch limits, English 1 of 39.
- **Trade-offs:** PR 15 can lag. Rejected: ship as "unverified".

### Features without German

- **Decision:** Document line editing, mood scoring and built-in voices as not supported. Follow-ups only after a listening test.
- **Reason:** No untested claims. See [research.md](research.md).
- **Trade-offs:** German lacks features English has.

### German UI later

- **Decision:** Stage 2 gets its own design. Missing German strings fall back to English.
- **Reason:** Stage 1 is not merged. Fallback keeps the burden off other contributors.
- **Trade-offs:** German users keep an English UI until then.

## Verification

- Per PR: TDD, stand-in workers; `ruff check src tests sdk`; `scripts/test.py`, also with `KAKAPO_BACKEND=cuda`; second-agent review; green full CI run
- Claims go in `docs/VERIFIED.md`, settings in `docs/USAGE.md`
- PR opened only when the author asks; CLA acceptance posted by the author

## Decisions during implementation

- PR 1 opens only on a fully green run; retry while `mac-install` gets no runner
- PR 2 also reads `3mal`, `3-jährig` and currency amounts before it ships
- PR 3 keeps the model ranking, states it and asks the maintainer whether German should prefer VoxCPM2

## Open points

- Listening: designed voices (blocks PR 15); CosyVoice3 comparison (optional)
- Manual: language selector under own chapter; a real German ebook to audio; "Design a Voice" with VoxCPM2 in German
- Follow-ups: `1. Kapitel` headings; `ca.`, `bzw.`, `7:45 Uhr` still flagged by the check; `tts/degree.py` reads German direction words as English; Kokoro's German fallback includes Chinese voices; one stray `«` turns later dialogue into narration (older bug)

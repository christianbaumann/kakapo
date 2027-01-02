---
datetime: 2027-01-02T11:18:12+01:00
author: Christian Baumann
tags: [german, speech-check, pull-request]
---

# PR 2 of German support: speech check reads German numbers

Goal: task 11 ready to open as the next upstream PR. The code exists; this covers what is left.

## Related

- [Issue #35](https://github.com/xiaozealer/kakapo/issues/35): [maintainer reply](https://github.com/xiaozealer/kakapo/issues/35#issuecomment-8237891964), announced series of five PRs
- [PR 44](https://github.com/xiaozealer/kakapo/pull/44): PR 1, language pack
- [German support design](../2026-12-30-german-language-support/design.md), [task 11](../2026-12-30-german-language-support/tasks/11-speech-check-numbers.md)
- [Delivery rule](../../../.claude/rules/delivery-workflow.md), [CONTRIBUTING](../../../.github/CONTRIBUTING.md), [PR template](../../../.github/PULL_REQUEST_TEMPLATE.md), [CLA](../../../docs/CLA.md)

## State on 2027-01-02

- PR 44: approved, mergeable, not merged
- `task/2026-12-30-german-language-support-11`: `ffca052`, pushed, 3 commits on the old task 10 tip `e66ae04`
- Lacks the task 10 heading fix `b608504`; trial merge is clean. Tasks 12-15 lack it too
- `upstream/main`: only CLA and CI changes since task 10 branched

```text
upstream/main ── 10 (PR 44) ─┬─ 11 (PR 2) ── 12
                             └─ 13 ── 14 ── 15
```

## Fit with issue #35

| Decision in #35 | Task 11 |
|---|---|
| Qwen3-ASR check plus German number and date normalisation | yes; also counts (`3mal`) and money |
| Easy to add languages | optional `units()` in the language pack; shared code finds it by `lang` |
| Unverified until tested | no claim in `docs/VERIFIED.md` |
| Measurements | PR 3 (`de` for VoxCPM2) |
| UI strings | none added |
| Small PRs | 8 files, +670/-8, 312 of the lines are tests |

Docs in the PR: `docs/ARCHITECTURE.md`. No new command or setting.

## Steps

```text
1 rebase 11 onto 10, then 12..15 in order; force-push to the fork
2 relevant tests (also KAKAPO_BACKEND=cuda), ruff check src tests sdk, new venv
3 second-agent review of 11
4 stored-transcript check
5 PR description
   ── wait: PR 44 merged ──
6 rebase 11 onto upstream/main; check no fork-only files; full CI run on the fork
7 open PR when the author asks
```

PR description:
- Template; `See also: #35`; "second of five"
- Known limits from the message of `ffca052`, including: Studio Review accepts a wrong currency sign
- Not checked: human speech, NVIDIA

CLA: the v2.2 acceptance on PR 44 covers later PRs, no new comment.

## Key Decisions

### Ship task 11 unchanged in scope

- **Decision:** Numbers, dates, counts and money in one PR.
- **Reason:** One topic. Built, tested and reviewed.
- **Trade-offs:** Wider than the "numbers and dates" named in #35. Rejected: split out counts and money, more rework.

### No measurements in PR 2

- **Decision:** No figures, no `VERIFIED.md` entry, no listening.
- **Reason:** #35 places measurements in PR 3.
- **Trade-offs:** The maintainer gets no evidence from real audio in this PR.

### Check against stored transcripts before the PR

- **Decision:** Run the new comparison on the `text`/`heard` pairs in `../2026-12-30-german-language-support/listening/voxcpm2/asr.json`, as a bug check only.
- **Reason:** Real Qwen3-ASR output, no model run needed.
- **Trade-offs:** Synthetic speech from one model. Rejected: skip it; record a human reader, too much effort.

### Rebase now, CI after the merge of PR 44

- **Decision:** Steps 1-5 now, full CI once on the final base.
- **Reason:** Review does not depend on the merge; CI does count for the final commit.
- **Trade-offs:** A second rebase. Rejected: wait for the merge before any work.

### Rebase all later branches in one pass

- **Decision:** 12-15 are rebased together with 11.
- **Reason:** Delivery rule: a fix on a dependency rebases the branches built on it.
- **Trade-offs:** Force-push of five fork branches. Rejected: rebase each when its turn comes.

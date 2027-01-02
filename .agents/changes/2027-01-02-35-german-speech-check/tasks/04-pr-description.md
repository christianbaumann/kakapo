---
id: 04
dependencies:
- 01
- 02
status: done
---

# Task 04: PR 2 description is ready

**Outcome:** The maintainer can judge PR 2 from its description: what changes, how it was checked, what was not.

## References

* `../design.md#steps`, `../design.md#fit-with-issue-35`
* [PR template](../../../../.github/PULL_REQUEST_TEMPLATE.md), description of [PR 44](https://github.com/xiaozealer/kakapo/pull/44)
* Commit message of `ffca052` (before rebase): known limits
* Output: `../pr-description.md`
* Code only for bugs from task 02: as in task 01
* Feature files affected: none (the repository has none)

## Work

* [x] Fix bugs found by task 02: failing test first, then repeat the gates and review of task 01, rebase 12
* [x] Write the description: one-sentence summary, second of five, `See also: #35`, known limits, how checked
* [x] Name as not checked: human speech, NVIDIA; no measurement figures

## Verification

* [x] Every template section is filled
* [x] Each stated limit and check matches the code and a run that happened
* [x] No `VERIFIED.md` claim, no private path or audio

## Notes

- `../pr-description.md` checked by a second agent, corrections applied
- No bug from task 02, so no code change
- Before opening: replace `CI: PENDING`, tick the `ruff`/`pytest` box (task 05)

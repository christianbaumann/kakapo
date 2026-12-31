# mac-install check on a second Mac

For a Claude session on that Mac. GitHub has no runner for the `mac-install` job of PR 1; run it there and report.

## Start

```bash
git clone https://github.com/christianbaumann/kakapo && cd kakapo
claude "Follow .agents/changes/2026-12-30-german-language-support/mac-install-check.md"
```

## Needs

- Apple silicon, Xcode (CI uses 26.3), Node 24, `python3.13`, port 8770 free, network, a few GB of disk
- Something missing: ask the user before installing

## Run

From the clone, on `main`:

```bash
git worktree add --detach "$HOME/kakapo-pr1-check" e66ae04f365dd72fe6f97e880c0642a73c401e02
bash .agents/changes/2026-12-30-german-language-support/mac-install-check.sh "$HOME/kakapo-pr1-check" 2>&1 | tee "$HOME/kakapo-pr1-check.log"
```

- Run it in the background; it takes longer than one foreground command
- No model downloads, nothing added to Applications
- A step fails: do not change code or the script to get it through. Report it

## Report

Write `mac-install-report.md` next to this file:

- the `===== RESULT` block, verbatim
- on FAIL: the last 50 log lines of the failing step, without personal paths or names
- anything you did differently

The fork is public: check the report for private data. Then:

```bash
git add -f .agents/changes/2026-12-30-german-language-support/mac-install-report.md
git commit -m "The mac-install steps of PR 1 were run on a second Mac [skip ci]"
git pull --rebase && git push origin main
```

No push access: print the report; the user pastes it into the original session.

## Clean up

```bash
git worktree remove --force "$HOME/kakapo-pr1-check"
```

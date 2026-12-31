# mac-install check report (2026-12-31)

All steps passed, with the Command Line Tools instead of Xcode.

```
===== RESULT (<temp folder>/result.txt)
commit e66ae04f365dd72fe6f97e880c0642a73c401e02
macOS 27.3.1, 
node v24.24.0, Python 3.13.18
PASS prerequisites
PASS install without models or shortcuts
PASS native disk image
PASS Sparkle signatures of feed and disk image
PASS editor starts, packaged UI answers
PASS listening tests on Apple silicon
```

- Sparkle signature tests: 8 passed, 0 skipped
- Listening tests: 25 passed

## Done differently

- **No Xcode** (CI uses 26.3). Command Line Tools with Swift 6.4.4. The empty Xcode version in the result block comes from this
- **Not covered:** the Xcode icon step. Without `actool`, `scripts/make_app.sh` builds the flat icon, not the compiled one
- macOS 27.3.1
- `node@24` and `python@3.13` installed with Homebrew for this run; `node@24` put on `PATH` for the script only
- Run in the main checkout of the fork, not in a fresh clone
- Temp folder path in the `RESULT` header replaced

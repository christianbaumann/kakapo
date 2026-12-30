# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Kakapo: local AI audio studio (voice design, audiobooks, podcast and music editing). Python 3.13 / FastAPI backend, Vue 3 UI, Electron shell (Windows/Linux), Swift shell (Mac), iOS app. See [README.md](README.md), [CONTRIBUTING](.github/CONTRIBUTING.md), [ARCHITECTURE](docs/ARCHITECTURE.md).

## Commands

Setup (also needs `ffmpeg`, `poppler`):

```bash
uv venv && uv pip install -e ".[studio,books,dev]"
uv pip install torch==2.8.0 torchaudio==2.8.0   # Linux: add --torch-backend=cpu
```

Python:

```bash
.venv/bin/ruff check src tests sdk
.venv/bin/python scripts/test.py                        # one pytest per file, parallel
.venv/bin/pytest -q tests/test_books.py -k cover        # single file / test
KAKAPO_BACKEND=cuda .venv/bin/python scripts/test.py    # on a Mac, run what Linux CI runs
.venv/bin/python scripts/audit_editor_actions.py --check
```

CI lints more paths than the line above (`.github/scripts`, several `scripts/*`); see [ci.yml](.github/workflows/ci.yml).

Frontend (in `frontend/`, Node 24):

```bash
npm ci && npm run build        # type check + bundle
npm test                       # vitest
npx vitest run tests/waveform.test.ts
npm run e2e -- --project=chrome tests/studio.e2e.ts     # Playwright, starts its own server
npm run watch                  # alongside a running Studio
```

Desktop (in `desktop/`): `npm ci`, `npm test`, `npm run smoke`.

Run Studio at localhost:8770: `KAKAPO_APP=none bash scripts/install.sh` (downloads ~2 GB of models on a Mac), then `bash scripts/launch.sh start|stop|restart|status|log`.

## Rules that CI or tests enforce

- `src/kakapo/studio/web/` is the committed frontend build. After any change under `frontend/`, run `npm run build` and commit the output; CI diffs it.
- Every user-visible string needs English and Chinese: `src/kakapo/studio/editor/messages.html` (shared editor), `frontend/src/locales/messages.ts` (Vue).
- Studio code never interprets the user's chat request text. The model reads it; Studio checks typed arguments, scope, locks, licences, staleness, limits (`tests/test_request_text_ratchet.py`, `test_wording_invariance.py`).
- Importing the package, CLI or server loads no heavy library (torch, mlx, transformers, librosa, funasr). Import inside the function that needs it.
- Generated copies: edit `sdk/kakapo_plugin/_vs_worker.py`, then `python scripts/sync_shim.py`; edit `src/kakapo/runtime/manifest_rules.py`, then `python scripts/sync_rules.py`.
- Tests need no model, GPU, audio or network. Use the stand-in workers, `tests/helpers.py` (`WorkspaceCase`) and the fixtures in `tests/conftest.py`.

## Architecture

- **Workspace = repo root in a source checkout.** `.gitignore` ignores everything at the top level except an allowlist; a new tracked top-level path needs a `!` entry. Runtime data (`work/`, `studio/`, `clone/`, `outputs/`) stays local. `KAKAPO_WORKSPACE` overrides.
- **Models are plugins.** `src/kakapo/plugins/<id>/` has `plugin.toml`, lock files, `worker.py`. Workers run in their own Python environments and speak a JSON protocol over stdin/stdout (schemas in `src/kakapo/ops/`). `runtime/` handles registry, setup, worker pool, plan execution, licence policy. The Studio process loads no speech or pipeline model itself.
- **Two backends.** `mlx` (Apple silicon) and `cuda` (elsewhere), picked per plugin variant; `KAKAPO_BACKEND` forces one.
- **One GPU, shared memory budget.** `memory.make_room` unloads idle models before another loads; keep new model loads registered with it.
- **Studio server.** `studio/server.py` wires FastAPI routers (`studio/*_api.py`). Localhost only, no auth.
- **Assistant.** `studio/conversation/`: actions are registered once in `registry.py` with a typed schema and are shared by AI Kakapo, the Actions form and MCP ([ACTIONS.md](docs/ACTIONS.md)). Changes are previewed before they apply.
- **UI is half migrated.** `studio/index.html` lists `editor/` fragments that `studio/page.py` assembles into one page; those scripts share a global scope, so order matters. Vue (`frontend/src/`) mounts into that page and owns the visible controls of the newer features; the shared editor still owns playback clock, text selection, pending jobs, inspector. See [frontend/README.md](frontend/README.md).
- **Writes.** Use `storage.write_json` / `atomic_output` / `locked_update` and `WorkspaceSettings.update`; the page and child processes write concurrently.
- **Projects.** `project/` holds tracks, clips, artifact store, mixdown, `.vsproj` archive. Book chapters are stored as projects too.
- **Voice pipeline.** `pipeline/*` builds a voice bank from recordings; `script` -> `casting` -> `director` -> `tts` turns text into speech. Data flow and file formats are in ARCHITECTURE.md.
- **Licensing split.** Studio is AGPL-3.0, `sdk/` is Apache-2.0 ([LICENSING-SCOPE](docs/LICENSING-SCOPE.md), checked by `tests/test_license_boundaries.py`).

## Git

- Trunk is `main`. Upstream is `xiaozealer/kakapo`; this checkout is a fork, see `.claude/rules/delivery-workflow.md` for branches and PRs.
- Commit subject: one sentence that says what is true after the change. Fill in the PR template, including what was not checked.
- Docs follow commands, settings and claims: `docs/USAGE.md`; performance or quality claims go in `docs/VERIFIED.md`.
- A PR touching only Markdown (root, `.github/`, `docs/`) and `docs/` images skips all CI test jobs; document-reading tests then first run on `main`.

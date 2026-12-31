# From a model folder to a first preview

Design for [issue #34](https://github.com/xiaozealer/kakapo/issues/34). The implementation covers folder setup, Settings, one-voice reading and verified program reuse. External audio servers still require a compatible provider adapter.

## Implementation notes

- [Local setup](../../src/kakapo/runtime/local_setup.py) derives shared component identities from the selected builds and locks. The scan returns the components on each result for independent inspection. Matching IDs refer to the same setup work. The UI counts those IDs once. A completed registration survives a later installation failure.
- [Program inventories](../../scripts/program_inventory.py) describe the files that can be imported for a supported build. The [copy operation](../../src/kakapo/runtime/program_bundles.py) checks them against the provider's trusted archive digest. Installed Python packages vary by platform. The review leaves their size unknown when no reliable estimate exists.
- [Audio selections](../../src/kakapo/runtime/external.py) retain compatible tests from earlier releases. A new external chat selection needs [evidence](../../src/kakapo/runtime/chat_discovery.py) from a bounded test with the selected worker. Cancelling during configuration validation takes effect after the validation process returns.
- [One-voice reading](../../src/kakapo/studio/book_workflow.py) uses the existing text splitter without calling a language model. A provider can offer one fixed voice when the package explicitly identifies one speaker or the provider exposes a single preset. Saved lines retain their voice ID. When switching to a different model, choose a replacement voice for those lines.

**Success means someone with a compatible local voice can hear a passage from a prose book without visiting Runtimes, installing an external agent or choosing an LLM.** Someone with no compatible files should leave the scan knowing what failed and what to try.

## What the user sees

Open **Models** from the editor, first run or a book that needs a voice. Choose **Scan a folder**, **Browse models** or **Connect a server**. Show only the connection types that the installed providers actually support.

For example, a scan of a mixed library might show

> **10 voices found · 1 shared setup**\
> Keep the voice files where they are. These voices share one audio engine and a Python environment.\
> **Review setup**
>
> **2 incomplete packages** · Show missing files\
> **3 unrecognized files** · See details

The review identifies each missing component and its download size when known. It shows where files will live, any license conditions, memory estimates and what will be reused. The user confirms the plan once. No background install, copying or server probing on scan. No automatic downloads after a mismatch.

Keep progress and **Cancel** or **Retry** on the same row. Once the engine is ready, offer **Test voice** and a playable sample. Only **Use for narration** changes the current narrator. Return to the chapter with the passage still selected. The same flow presents an appropriate test and action for other tasks.

When no files can be used, lead with counts by reason and the most helpful next action. Show paths and diagnostics on expansion. Preserve the selected folder, search, scroll position and keyboard focus through review, setup and retry. Do not require another scan after installing a component.

## Scan results and setup

Extend [local inspection](../../src/kakapo/studio/local_models_api.py) using the [registry and capability report](DISCOVERY.md). Keep the existing scan and inspection fields compatible. Add a machine-readable reason, allowed actions and references to a shared list of components. A model can be recognized, installed and tested independently. A failed test must remain distinguishable from missing files.

| Result | Primary action | Details |
| --- | --- | --- |
| Already registered | Open in Models | Locate or recheck moved or changed files. |
| Compatible with everything installed | Add and test | Review the file location, verify it and use a task-specific sample. |
| Compatible with missing components | Review setup | Name each missing program or environment. Install only what was approved. |
| Incomplete package | Locate missing files | List required companion files and recheck the selected folder. |
| Recognized but unavailable here | Browse alternatives | Explain the specific platform, build or hardware limitation. |
| Identified chat model requiring a server | Connect a local chat server | Offer only with positive metadata evidence. An unknown GGUF alone is insufficient. |
| Unrecognized or ambiguous | See details | Explain what could not be matched. Offer the original layout, a compatible plugin or other models. No install button. |

Each component has a stable identity, kind, selected build or lock, state, estimated download and supported reuse options. Resolve these from the provider manifest, runtime family rules, selected variant and actual setup state. Never branch on model names, translated strings or an OS list in a view. Report an unknown size honestly.

Use the existing **model setup** job as the owner. A program install alone can leave the Python worker missing. Deduplicate components by resolved identity and build, serialize conflicting changes, refresh every dependent row after each step and retain completed work on retry. Revalidate file identity and plan changes before execution. A changed download or license needs renewed consent. Scanning stays offline and read-only.

For new selections of in-place models, check the passed test against the current files and runtime build on the server. Apply the same rule to UI, agent, MCP and direct API requests. Today [speech choices](../../src/kakapo/services/speak.py) check installation while [local tests](../../src/kakapo/studio/local_models_api.py) track the build separately. Keep bundled behavior and prior saved choices intact. Tests, cancellation and failed setup never switch roles.

## A book with or without a Director

- **Read with one voice** is an explicit new path. Use the existing rules split with language-model use disabled, assign every segment to the selected narrator and preview a passage. Do not infer characters or silently downgrade a cast job. Keep this choice distinct in saved job state and resume logic. A preview must not overwrite an existing cast, direction or take.
- **Set up a Director** chooses a compatible local language model for automatic prose splitting, casting and whole-book direction. The Director is the role a model plays. AI Kakapo is the built-in assistant that uses tools. An external agent is optional.
- Offer ambience, effects, scoring and audio review only as the project needs them. Show any unavailable capabilities and let the user proceed with a simpler preview. Keep project, license and consent checks.
- A local chat server handles conversation. The existing cloud flow is per chat on eligible projects and can direct a selected passage in a saved script. Neither currently supplies the whole-book Director. Explain that at selection time. Keep cloud credentials and consent in the existing chat dialog.

The current [book workflow](../../src/kakapo/studio/book_workflow.py) uses a strict split for prose. The lower-level [splitter](../../src/kakapo/script.py) supports a rules-only path. Expose the explicit choice without weakening strict behavior for directed jobs. Use existing book import support including EPUB and PDFs with a text layer and the required extractor.

## One home for each setting

| Destination | Owns |
| --- | --- |
| Models | Discover, add, locate, set up, test and remove. Each model owns its presets, tuning and project overrides. **Use for…** links to the same role or voice action used elsewhere. |
| AI assistant | Choose the chat model, a local Chat Completions server or the existing cloud flow. Explain the active Director and Reviewer with separate overrides under advanced options. Keep approvals and limits here. |
| Speech | Select a tested narrator and adjust pronunciation and delivery. Link to Models for more voices. |
| Skills & plugins | Manage skills and extensions. Link to Models for weights. |
| Advanced → Runtimes | Inspect dependencies, update, repair, pin and uninstall. Explain which models need each component. Link directly to a failing component from its setup error. |
| General | Application preferences and updates. |

Move all preset and override controls before retiring Model defaults. Redirect legacy settings targets, menu commands and deep links. Preserve unsaved edits, language selection and keyboard navigation. Generate worker names from actual consumers and operations. Avoid a shopping list of Python environments. Two builds of the same model family can have different requirements.

## Existing programs and servers

Keep model weights **in place**. Removing a registration must not touch the source. Use these distinct paths for software.

1. **Managed install** remains the default. Show why a program and its adapter environment may both be required. A working program never prompts for another copy when only its environment is missing.
2. **Copy from my installation** imports a matching program without downloading it. For supported providers, publish trusted, per-build file manifests listing paths, sizes and SHA-256 values. Copy only listed files into private staging, reject unsafe paths and links, verify the staged contents against the trusted bundle, then atomically activate. Ignore unrelated logs, models and configs. Never run the source, accept source receipts or write to the source folder. The user keeps their original installation. On mismatch, identify the required build and offer its size and download. Locally compiled or differently packaged builds may not match. This saves a program download, uses disk for a managed copy and may still require Python packages.
3. **Connect to a running audio server** needs a provider-specific adapter. The [audio.cpp worker](../../src/kakapo/plugins/kakapo.audio-cpp/worker.py) starts a private server per model and stops it on cancellation. An external service must expose model identity, available operations, request formats and safe cancellation or detachment. A health response alone is insufficient. Never stop, update, unload or uninstall someone else's service. Hide unsupported connection options.
4. **Local chat server** uses the existing [loopback provider](../../src/kakapo/llm_providers.py). Check a base URL and model ID on explicit connection. Explain which chat context is sent and retain the prior choice on failure. A chat endpoint cannot stand in for an audio backend.

## Delivery and acceptance

1. **Unblock first use.** Typed scan outcomes, grouped summary, inline setup and tests, server-side selection rules, local chat connection, role explanations and one-voice reading. A clean workspace must reach a playable prose-book passage with a compatible voice and no LLM. An all-unsupported scan must show a useful recovery and no bogus install. Test a chat GGUF separately from an unidentified GGUF.
2. **Simplify navigation.** Consolidate model controls, move runtime maintenance under Advanced and redirect old links. Check existing presets, project overrides, the current narrator, keyboard focus, English and Chinese, narrow windows, WebKit and Chromium.
3. **Reuse verified program files.** Test an offline matching bundle, extra logs, missing or altered files, unsafe links, and user changes after import. Removing the managed copy must leave the source untouched. Test program-only and Python-only gaps, cancellation, retry and ten models sharing one install.
4. **Evaluate external audio servers separately.** Require verified capability and cancellation behavior before offering a connection. Arbitrary executable paths remain out of scope.

Run the first-preview, shared-install and bundle-reuse checks with real models on Apple silicon, native Windows and Linux. Keep simulated registry tests for coverage of missing and unsupported variants. Check that a local chat connection or cloud cancellation leaves the Director and Reviewer unchanged.

# AI Kakapo

[Try a clip](#adjust-a-clip-and-undo-the-edit) · [Score a chapter](#direct-a-book-from-script) · [Choose a model](#changing-the-model-for-a-draft) · [MCP](#connecting-an-outside-agent-mcp) · [HTTP API](#local-conversation-api)

## The assistant in the studio

Open **AI Kakapo** with **⌘J** on Mac or **Ctrl+J** elsewhere. Ask “What’s in this project?” Mute a clip and ask “What’s muted now?” Kakapo checks the open timeline again. For feedback on a performance, ask it to review the saved take. A script discussion can use text alone.

### Start a cloud chat

On the computer running Studio, open **AI Kakapo → Use cloud model…**. Pick OpenAI or Anthropic, enter a provider API key and click **List models**. Choose a model that supports tools. The provider's list can also include models unsuitable for chat. Review the selection, provider and usage limits before clicking **Start cloud chat**. A subscription to a chat app does not supply an API key.

Try selecting a recording with a saved timed transcript and asking “Cut the second segment.” The assistant can propose an edit, play its local preview and wait for approval. On a script, ask about a character’s delivery or propose a sound under a line. Each turn supports one reviewed action. The available actions depend on the current selection and installed audio models.

- Cloud chat starts fresh in interactive mode, scoped to this chat and its document. Local model preferences stay in effect elsewhere. Only personal projects are eligible. Select a chapter for book work.
- Your provider receives the new conversation text, selected skill guidance, relevant script lines or selected transcript, timing and track or speaker names. Any information typed into a message is sent as written. Attachments, audio, previous conversations, local library searches, automatic skill lookup and background agents are excluded. Speech, effects, music and listening use local models. Cloud direction needs separate approval.
- Each key stays in memory. Disconnect to end access, or start another chat. The connection expires after four hours at most. Saved chats reopen disconnected. Provider charges and retention terms apply. Stopping a request cannot retract the text already sent.
- The counter shows requests and tokens. A request reserves its estimated input and maximum output before sending, so it may stop short of the limit. If the final usage is unknown the estimate is kept. Set a spending limit with the provider for billing control. Studio never retries a failed cloud request or silently switches models.

### Direct a passage with the chat model

In a saved chapter script, start a cloud chat and choose **Direct passage…**. Select consecutive lines and an enabled skill. Add a brief if you have a particular performance or sound in mind.

- **Voice suggestions** gives you one description per speaker to try in Voice design. Current assignments stay in place.
- **Scene plan** creates an editable draft with delivery notes, pauses, ambience, effects and optional music. Choose lines without a plan. Check your local models and listen to the preview before applying anything.

**Review request** prepares the request locally and shows the passage, model and estimated token reservation. Check the consent box and choose **Send once** to share the displayed lines, speaker names, skill instructions and brief. Scene plans also include timing, duration limits and supported delivery controls. Each request uses the chat's limits. Changes to the selection or brief require a fresh review. A failed request may still be billed.

The regular Scene plan button, staged planning, whole-book jobs, preview refinement and audio generation continue to use local models. A saved cloud draft records its provider and model. A draft never authorizes another request.

Already use Claude Code or Codex? Connect it through [MCP](#connecting-an-outside-agent-mcp) instead. Your external client has its own data settings and may send tool results to its provider independently of cloud chat.

### Share a skill

Browse [community skills and plugins](COMMUNITY.md#community-registry) in **Settings → Skills & plugins**.
Open **AI Kakapo → Skills** to inspect, create, import, copy or export a Markdown skill.
Imported and plugin skills start disabled. Review the text before enabling and selecting one.
Type `/` in chat to open the picker. The selected revision stays visible in that conversation.
Changing a file requires another review. Only enabled built-in guidance is available for automatic selection.
Plugin operations remain discoverable independently.

A skill teaches the assistant how to make decisions. Exporting shares its Markdown, including any
private text you put in the file. Keep names and recordings in your project. The file limit is
16 KiB and the guidance limit is 8,000 characters. See the [cinematic example](../src/kakapo/skills/cinematic-storytelling.md).
An optional `needs` field lists required operations separated by commas. Missing requirements show as unchecked.

### Produce scenes from a book

1. Import a book, split it into lines and assign the cast. Open **Scene plan** in a saved chapter.
   Pick a passage and **Cinematic storytelling**, or choose your own enabled skill. Leave the brief empty
   to let the cinematic skill start with voices, surroundings and actions. A shoreline can sound like
   breaking surf alone. Music is optional. Ask for a continuous score if you want one.
   Add a brief to steer it, for example “Keep the last exchange voice only.”
   The selected assistant receives the skill, brief, roles, passage, line durations, pauses and any known
   local cue length limits. Unrecorded lines use estimated durations. Check how your model server handles
   text, including any forwarding from a local endpoint.
   **Plan in stages** is on by default. The assistant plans the scene, performances, ambience, actions and optional music
   in separate passes, then selects the layers and levels if there are cues. Turn it off for a faster
   single pass. Each pass uses the same assistant and skill.
2. Read the proposed directions, pauses and cues. Change timing by quoting a unique phrase from a line.
   For a setting that continues across lines, choose **Sound length** and the last line that should
   share that ambience. The sound starts at the anchor, plays through pauses and ends with that line.
   Studio trims the source or repeats it with crossfades to fit the recorded timing at preview.
   Only a setting can generate a repeating background. Check its end line whenever the location changes.
   For individual actions choose **Fixed duration**. Under **Play effect**, select the exact words for
   overlapping detail or play the effect before or after the line. Studio uses the available pause and
   extends it when the recorded sound needs more room. The quoted words still identify the event.
   Use the clear-line control when a line must be free of new effects and music. It checks overlapping
   cues too. Existing tracks remain yours to edit. Smaller models can miss instructions or misread a joke.
3. Choose whether to re-record directed lines. Otherwise Studio keeps existing takes and generates missing
   speech with the saved settings. Pauses apply independently. Check the selected local providers and
   choose a cue model manually when needed. Remove a cue to proceed without that sound.
   Studio uses the voice model’s supported controls, such as written instructions or a mood.
   Directions it cannot perform stay as notes.
4. Optionally select **Review and refine the preview**. Studio measures timing and checks whether
   other tracks could obscure the dialogue. In a personal project, an audio-capable model selected
   as **Reviewer** can also listen to individual speech takes. Its estimates of delivery, wording
   and fit are advisory. The assistant uses those results to propose one revision. With re-recording
   enabled, it can redirect eligible new takes and have the reviewer check those takes again.
   Locked lines stay protected. Without listening evidence, only levels and pauses can change.
   Compare **First preview** and **Revision** when available. Listen to the version you want and apply it.
   Cue levels are relative to speech. Timing is estimated from the recorded
   line length when word timestamps are unavailable. Moving a cue by hand takes precedence on a retake.
   Use **Undo apply** before making other changes. Applied audio stays editable on the chapter timeline.
5. For an imported book, choose **Continue with chapters** from an applied scene. Select prepared
   chapters and a maximum number of lines per scene. Review the new plans, providers and take counts.
   Batch production follows the planning mode of the example scene. Preview refinement is an
   individual scene choice and does not run automatically in a batch.
   **Approve and produce** renders and applies the listed scenes. Keep the window open while it runs.
   To resume after an interruption, reopen the approved scene with the same brief and choices.
   Finished scenes stay in place. An interrupted preview may need another render.

A saved plan belongs to its chapter. Studio keeps its cast and timeline as the source of truth.
Use the same skill with a different book to get new creative decisions. A skill alone cannot reproduce
the exact takes or mix of a finished project.

### Work with editor controls

| Start with | Ask | Check before applying |
| --- | --- | --- |
| A noisy interview | “Remove the false start but keep the first hello.” | Listen across the cut. |
| A music track | “Lower the piano by 6 dB.” | Compare the footsteps in both mixes. |
| A recording and [Nightfall](COMMUNITY.md#nightfall) | “Use Nightfall to add eight seconds of rain at 0:12.” | Check the start time and plugin in the proposal. |

### Adjust a clip and undo the edit

1. Right-click a clip and choose **Edit with AI**. For a smaller edit, Shift-drag a range first. Times start at the visible clip’s left edge.
2. Describe the change. Check the target and settings, then choose **Render preview** when offered.
3. Listen and **Apply** or **Dismiss**. Use **Undo** when available to restore the last version.

![The piano level preview in Last Train Home](media/studio-timeline.png)

### Model proposals and scope

For a phrase repair, quote the exact replacement. The original phrase must occur once in the selected take. In Script, a whole-line text edit keeps earlier recordings. For a timeline edit, check whether the action affects one clip or a full track.

A changed selection or replacement take can invalidate a proposal. Ask again against the current version. **Dismiss** retires the proposal. Closing chat leaves approved jobs running. Use **Check status** after a disconnect. Check for partial saves before retrying a failed action.

### Choose a voice reference

Select the isolated vocal and choose **Change Voice → Reference Voice**, or use **+ → Voice reference** in chat. Choose a recording you have permission to use. An ordinary attachment supplies context only.

### Direct a book from Script

Open a saved chapter and choose **Enhance with AI**. Ask “Play a radio click when Mara reaches for the dial. Bring in strings after her last line.” Check each cue in **Backing alone**, then hear **Preview mix** against **Before**. A long chapter can open on a 45-second sample. Choose **Full chapter** to hear the rest.

### Generating music with a local model

Try “Use the installed music model for 12 seconds of quiet piano under the opening.” Check the model, start time and duration. Apply adds an editable layer. For a song, supply lyrics and choose a provider with lyric support. To change who sings it, [convert the isolated vocal](USAGE.md#sing-with-a-saved-voice).

### Changing the model for a draft

Ask to try another installed model on a pending single operation. Kakapo rechecks its inputs, availability and license. The draft keeps its wording, duration and timing. Your default model stays the same. [Choose defaults by role](ASSISTANT_MODELS.md#choose-local-models-by-role).

### Give the assistant a goal

Try “Clean up this interview until both speakers are at the same level.” Check the stages above the conversation. **Pause**, **Resume** or **Stop** the goal there.

| Mode | What happens next |
| --- | --- |
| Plan | Inspect the steps. Approving a plan starts Interactive mode. |
| Interactive | Approve each private preview before it renders. This is the default. |
| Autonomous | The assistant can iterate on private drafts within the configured limits. |

Applying changes, exporting and deleting require confirmation. Check **Settings → AI → Assistant limits** for budget controls. Memory and disk safeguards apply even to approved work.

## Connecting an outside agent (MCP)

For video projects, see [Sound for picture](SOUND_FOR_PICTURE.md) for local analysis, optional frame sharing and synchronized cue proposals.

Choose the server by what the agent needs to do. The examples run from a checkout with a local `.venv`.

| Server | Use it for | Requires an open Studio |
| --- | --- | --- |
| `mcp-audio` | Make or process audio in a session folder | No |
| `mcp --context …` | Propose edits for a fixed selection | Yes |
| `mcp` | Manage projects, run plans and write exports | Yes |

### Standalone audio tools for Claude Code

```bash
claude mcp add --scope local kakapo_audio -e KAKAPO_WORKSPACE="$PWD" -- "$PWD/.venv/bin/kakapo" mcp-audio
claude mcp get kakapo_audio
```

If your library lives elsewhere, set `KAKAPO_WORKSPACE` to its absolute path. Ask “List the ready models, then make a two-second bell sound.” The tool list reflects installed plugins. Inputs and outputs stay under `mcp-audio/<session>` unless you grant extra folders with `--allow`. Remote models require an allowed host and an explicit model choice. Review the client’s own data policy separately.

Standalone audio tools prefer your workspace’s saved models among compatible, ready local workers. Automatic selection observes the workspace memory budget. The default licence policy is personal use. Add `--project ID` to use that project’s licence rules, remote restrictions and model options. This grants no access to project files. An explicit model name never switches to a different worker.

### Limit an agent to proposals for a selection

For editing, pass a fixed selection in `--context`. Replace the example project and clip IDs
with the saved IDs from your Studio. This mode needs a loopback Studio URL.

```sh
kakapo mcp --url http://127.0.0.1:8770 \
  --context '{"workspace":"timeline","project":"p-123456","clip":"c1"}'
```

The client's `tools/list` shows the current `studio_*` proposal tools for that selection.
Use `studio_preview_actions` for compatible steps. Each call needs the original user
request in `message`. The client receives a pending ID and expiry. Open **⌘K** or **Ctrl+K**
on the same selection within ten minutes, choose **External proposal**, inspect the exact
fields and either dismiss it or choose **Preview in Studio**. The app checks for stale
material and asks you to approve any resulting edit. An external proposal cannot approve
itself, install a tool or read private audio. A changed selection can hide a pending proposal.

The launcher fixes the widest editable selection. A request for one chapter may narrow
to a line in it. To address another chapter, select it and start the launcher with the
new context. Use `"enhance":"book"` for the included chapters of a book. A selected
clip allows edits to the clip and mix controls on its own track. Leave `clip` out to
offer project-wide operations. A selected voice permits reference edits for that voice.
Studio validates the resolved target and the fields again when you inspect the proposal.
Check the fields against what you asked for: Studio does not compare them with the request's
wording. Local Studio chat still lets the author explicitly choose a wider scope.

### Project administration for trusted clients

Omitting `--context` retains the broader legacy tools listed below. These include commands
that change projects and write files. Use this mode only for clients you trust with that access.
On loopback, proposal tools for the Studio workspace are available alongside them.

For Claude Desktop, add the server to the existing `mcpServers` section of
`claude_desktop_config.json`. Keep any other servers you already use.

```json
{
  "mcpServers": {
    "kakapo": {
      "command": "kakapo",
      "args": ["mcp", "--url", "http://127.0.0.1:8770"]
    }
  }
}
```

If the client cannot find `kakapo` on its `PATH`, use the full path to the executable
in your virtual environment, such as `/path/to/kakapo/.venv/bin/kakapo`.
For Claude Code, run `claude mcp add kakapo -- kakapo mcp`.

| Tool | Effect |
| --- | --- |
| `list_projects`, `get_project` | Read project details. |
| `create_project`, `import_audio` | Create a project or add a local file to one. |
| `list_intents` | List available tasks for a project or clip. |
| `plan_intent` | Return a plan and its plain-language preview without executing it. |
| `run_plan` | Apply the plan and change the project. |
| `job_status`, `cancel_job` | Follow or stop a job. |
| `licence_report` | Read the recorded model and licence information. |
| `export_project` | Write a WAV or MP3 mix to disk. |

Configure the client to show the preview from `plan_intent` and get approval before passing
that exact plan to `run_plan`. Review file writes and project changes in the client as well.
An external agent can receive project data through these tools. Check the client's privacy
settings before connecting it to a project with sensitive material.

## Local conversation API

Use the same local server as Studio. The request below assumes a timeline project with an
existing clip. Substitute its IDs. The range uses seconds within the visible clip.

```http
POST /api/assistant HTTP/1.1
Content-Type: application/json

{
  "message": "Lower this selection by 3 dB",
  "context": {
    "workspace": "timeline",
    "lang": "en",
    "project": "p-123456",
    "clip": "c1",
    "direct": true,
    "rangeStart": 1.25,
    "rangeEnd": 3.5
  }
}
```

| Request | Behavior |
| --- | --- |
| `GET /api/assistant?lang=en` | List the selected model and examples. A capability can require an additional local plugin. |
| `POST /api/assistant` | Send `message` and `context`. For a follow-up include the last response's `turn` as `previous` with matching context. Optional `mode` (`plan`, `interactive`, `autonomous`) sets the chat's mode; in `autonomous` the response can be a running `job` to poll, the private render the model proposed. With a `requestId` the request is also a live activity run of that name, and the response adds `activity`: what the turn did (labels, outcomes, counts, durations), also saved with the exchange. |
| `POST /api/assistant/advance` | If `canAdvance` is true, send the current `turn` and matching `context` to stage the next step. An assistant's plan asks its model for the next proposal; a form or external proposal replays its stored steps. |
| `POST /api/assistant/dismiss` | For a reply with a `token`, send its `turn` and matching `context` when the user dismisses it. The token stops working and the next turn records the proposal as declined. Returns `{"dismissed": true}`. |
| `POST /api/assistant/plan/cancel` | For a reply with `planReview`, send its `turn` and matching `context` when the user cancels the plan. Nothing ran; the next turn records the plan as declined. Returns `{"cancelled": true}`. To approve, send the next message with `planDecision: "approve"` and `previous` set to that turn. |
| `POST /api/assistant/audition` | For an active `auditions` menu, send the current `turn`, matching `context` and a zero-based item `index`. The response carries only `audio` for that chapter mix or line. Keep the existing approval and scope. |
| `POST /api/assistant/resume` | A reply with `resume` allows you to send its `turn` and the same `context` to reopen the audition or receipt. This never applies or undoes an edit. |
| `POST /api/assistant/confirm` | After approval, send `{"token":"…"}` using the latest `token`. If a preview returns a new confirmation, ask for approval again. |
| `GET /api/assistant/jobs/{key}` | Poll while the reply has a `job`. Use its value as the key. Read the final reply before acting. |
| `POST /api/assistant/jobs/{key}/cancel` | Request cancellation if `cancelable` is true. Poll for the final state. |
| `GET /api/assistant/runs/{key}/events` | Follow a turn (its `requestId`) or a job (its key) as Server-Sent Events: steps, measured progress, streamed text and the final card. Resume with `Last-Event-ID` or `?after=`. 204 when no such run starts within 10 s. Reading never runs anything. See [live activity](design/LIVE_ACTIVITY.md). |
| `POST /api/assistant/runs/{key}/steer` | Send `{"message":"…"}` to a running turn; the model reads it at its next decision. Returns `{"input":"…"}`; 409 when the turn is not running. An unread message comes back in the run's events. |
| `GET /api/assistant/runs?session=…` | Runs still working for a saved chat: `[{run, kind, title}]`. |
| `POST /api/assistant/undo` | After approval send `{"token":"…"}` using the response's `undo` value. |

For a book use `workspace: "script"`, the book ID, a one-based chapter and `enhance: "auto"`.
Send `playheadLine` for the playback position and reserve `line` for a deliberate selection.
With no deliberate selection or written address, sound design defaults to the current chapter.
The Script button uses `intent: "score"` to stage the registered score tool with its preset.
It requires the same render and apply approvals as a typed request.
An explicit `scene` takes `startLine` and `endLine`. Use `chapter` or `book` for broader work.
A direct edit takes `line` and `direct: true` without an `enhance` value. It cannot expand to other lines.

An audition menu's `selected` field is the initial item index. In a mix menu, a chapter
item carries `changes`, `duration` and `cues`. Times are seconds from the start of
that chapter, including any silent gaps. A `sample` interval describes the initial audio.
The first cue of each change has a `change` label. Multiple strikes share a chapter-local
`group` number, so selecting a later strike can highlight the original change.
The full mix URLs support single HTTP byte ranges. Reuse the same three players when
moving between cue points. A chapter without an audible backing can have just two players.
In a line menu, items carry the original one-based chapter and line numbers plus a label.
A stale menu cannot be used to approve a different proposal.

When a reply includes `canPlan`, the client can resubmit the user's message with
`intent: "preview"`, its original context and the latest `previous` turn. Never send the
assistant's prose as an instruction. Preview mode grants no execution authority.

Treat tokens and preview URLs as private. Confirmations and undo tokens are single-use.
The server keeps a bounded in-memory session for up to 30 minutes. A restart or eviction can
expire it sooner. On HTTP 409, read the reason and refresh the state before trying again.

### Connecting a new local model

The [assistant/1 contract](ASSISTANT_MODELS.md) describes local model selection, tool discovery,
read-only observations and the handoff to the editor. Existing schema-capable chat providers
continue to work through the standard adapter.

### Hooks

Hooks run your own commands when the assistant reaches certain points. The file format is the one
Claude Code uses, so a script you already have can usually be reused:

```json
{"hooks": {"PreToolUse": [{"matcher": "studio_apply", "hooks": [
  {"type": "command", "command": "~/bin/check-backup.sh", "timeout": 30}]}]}}
```

Studio reads two files:

* `hooks.json` in your configuration folder (`$KAKAPO_CONFIG_HOME`, else
  `$XDG_CONFIG_HOME/kakapo`, else `~/.config/kakapo`). These are yours and always run.
* `studio/hooks.json` in the workspace. It runs only after you trust it in Settings › AI, and only
  while its content stays exactly as trusted. Any change needs trusting again. Trust it on the
  computer that runs the studio: a phone or a forwarded request cannot.

Studio never reads hooks from a project archive or from any file the assistant's tools can write.

Events:

| Event | When | Can block |
| --- | --- | --- |
| `SessionStart` | A new chat begins | no |
| `UserPromptSubmit` | You send a message, before the model sees it | yes |
| `PreToolUse` | Before a model's read or proposal is prepared, and before an approved action runs (`studio_apply`, `studio_render`, `studio_undo`) | yes |
| `PostToolUse` | After a read or proposal was prepared | no |
| `Stop` | The assistant finished its turn | no |
| `RenderFinished`, `Applied`, `JobFinished`, `Exported` | After an approved action finished | no |

`matcher` is a regular expression for the tool's name. Leave it empty or use `*` to match every tool.
Each command runs in the workspace folder with a timeout (60 seconds unless `timeout` says otherwise),
as your own program, outside any sandbox. It reads one JSON object on stdin: `hook_event_name`,
`session_id`, `workspace`, and where they apply `tool_name`, `tool_input`, `tool_response` and `prompt`.

* Exit code 2 refuses. Its stderr is the reason. The model sees a refused result and can try another
  way, a refused message never reaches the model, and a refused approved action changes nothing.
* Exit code 0 with JSON on stdout can refuse with `{"decision": "block", "reason": "..."}`, or add a
  note for the model with `{"additionalContext": "..."}` or
  `{"hookSpecificOutput": {"additionalContext": "..."}}`. A note reaches the model in the same turn,
  or in the next one when the event comes after the turn.
* Any other result (another exit code, a timeout, a command that cannot start) is logged and ignored.

A hook can only tighten. Nothing it prints approves a proposal, widens its scope or changes its
arguments, and a refusal at a non-blocking event is ignored. Each run is logged in the saved chat as
`hook/invoked` and `hook/result`, with the outcome and a short reason only.

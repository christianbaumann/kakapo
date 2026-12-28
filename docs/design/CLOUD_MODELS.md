# Optional cloud models in AI Kakapo

Phase 1 implements foreground cloud chat. Phase 2 adds separately approved direction for a single passage. Account sign-in remains planned. See [the user guide](../ASSISTANT.md#start-a-cloud-chat) for the available controls.

### Phase 1 tool permissions

| Data or action | Policy |
| --- | --- |
| Selected timeline clip | Share playback settings, timing and transcript text. The first 80 timed segments may include speaker names. Share visible track names and levels. |
| Chapter | Share the editor's bounded script excerpt or manuscript opening, including speaker labels. No cross-chapter calls. |
| Skill | Include only the user's selected, still enabled revision. |
| Proposals | Allow the [reviewed actions](../../src/kakapo/studio/conversation/cloud_turn.py) only where the local editor offers them. Validate one operation against the normal Studio interface and keep approval local. |
| Other tools and results | No provider access. This includes background agents, hooks, code, global reads, attachments, listening reports, previous summaries, automatic skill discovery and third-party schema extensions. |

A new tool does not gain cloud access when installed. Review its fields and effects before adding it to the outbound menu.

Keep **AI Kakapo** as the agent. Let the user choose which language model interprets their request. Studio continues to own the timeline, installed skills and plugins, permission checks, previews, rendering and undo.

A podcast editor could ask “Keep the welcome and the question, cut the false start.” The chosen model reads the permitted transcript and proposes a cut. Kakapo produces a local preview. A storyteller could ask for the setting to change as a character moves indoors. The model can propose where to change the ambience. The installed audio models determine what can actually be rendered.

## User experience

Open AI Kakapo and select the model beside the message box. **Local** is the default. The local model settings remain unchanged. No second global model selector.

| Choice | What the user does | What happens |
| --- | --- | --- |
| Local | Keep the current model | Existing local behavior, with no cloud discovery or inference |
| OpenAI or Anthropic | Enter an API key, list models, choose one | Query the chosen provider for models without sending any project content |
| Continue with ChatGPT, later | Authorize an eligible plan in the system browser | Use the official open-source integration under the plan's limits |
| Claude Code or Codex | Connect from that client using [MCP](../ASSISTANT.md#connecting-an-outside-agent-mcp) | The external agent uses its own account and the tools exposed by the selected MCP mode |

**Start a cloud chat** opens a fresh conversation. Show the provider, model, project or book, covered text, enabled skill and usage limits before the first request. A visible indicator stays beside the composer with usage and **Disconnect**. Opening a saved conversation after restart shows **Disconnected** and requires a new choice.

Suggested first-use copy, with the actual provider and document filled in by Studio

> **Use [model] for a new chat about [document]?**
>
> [Provider] will receive your messages, selected skill instructions and the text needed for this task. This can include names, script passages, transcripts and written findings from local audio analysis. Earlier chats, audio files and voice samples stay on this computer.
>
> Your provider’s billing and retention terms apply. Disconnecting stops future requests. It can’t recall text already sent.
>
> **Start cloud chat** · **Stay local**

Show only categories the current tools can actually send. A user can still type sensitive information into their own message.

## Roles and rollout

1. **Chat first.** Support user-supplied keys for OpenAI Responses and Anthropic Messages in foreground chats under the personal project policy. The model can reason, read permitted context, use eligible skills and propose Studio operations. Keep the Director and Reviewer local. Where a proposal needs local direction, name the model on its card. If unavailable, explain the missing requirement before starting.
2. **Optional direction.** Add a separate, initially off **Use this model for direction too** choice. Show the passage or chapters, estimated request count and limit before sending manuscript text. Permit casting, delivery and cue planning initiated within the approved chat. Include the provider, model and role in the direction cache identity. Background jobs and unrelated scene tools keep their local choices. Compare the same passages with local direction before expanding support.
3. **Account sign-in.** Evaluate [OpenAI’s open-source flow](https://developers.openai.com/siwc/token-sharing-open-source) with its own consent, session lifecycle and [preview limits](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations). Plan access can have different controls from an API key. Hide modes whose limits cannot be enforced. Follow [Anthropic’s authentication rules](https://code.claude.com/docs/en/legal-and-compliance) for third-party apps. Never read a CLI’s credentials or accept copied account cookies.

An API key provides inference. Connecting an external agent is a separate route. Its client may send tool results to its provider even when cloud chat is off in Kakapo. Keep the existing distinction between generating audio, proposing edits on a selection and managing a project.

## Permission and data flow

- **Issue access in Studio.** Only an explicit action on the computer running Studio can authorize a particular chat, document, provider, model and role for this session. Check the authorization, document scope and policy immediately before every outgoing request, including continuations and retries. A new scope, model, provider or role requires new consent. Skills, plugins, hooks, tools, MCP callers and paired phones cannot issue or extend access.
- **Keep secrets short-lived.** After submission keep the key in the Studio backend’s memory only. Never echo it to the page, logs, errors, saved chats, projects, workers, subprocesses or exports. Use fixed official HTTPS destinations. Invalidate access on disconnect, expiry or shutdown. Never follow a redirect with a credential.
- **Separate text and plugin permissions.** The saved `project.remote` flag governs remote plugin execution. Neither permission enables the other. Keep remote plugins out of assistant execution. Update the broad local-only wording in [agent tools](../../src/kakapo/agent_tools.py) and [privacy documentation](../LICENSING.md#what-leaves-this-computer) when shipping.
- **Build a small, explicit outbound payload.** Start without earlier messages, compacted summaries, saved drafts or restored tool history. Include only authorized text from the new conversation. Inspect tool definitions, inputs, results and errors as well as the initial prompt. Use opaque handles in place of local paths. Exclude unrelated library items, other documents, raw recordings, voice references, attachments, hook output and secrets. Keep subagents and background work outside the grant.
- **Keep approvals local.** A skill supplies instructions and a provider can request tools. Studio still validates each action, rights, selection revision, budgets and approval. Consent to send text grants no edit, installation, export or code execution rights.
- **Bound usage.** Set per-chat request and token limits shared by all attempts. Reserve capacity before sending, account for actual usage, and display counts. Show no dollar estimate without reliable pricing. A missing key, refusal, rate limit, revoked access, unavailable model or uncertain charge pauses work with a clear explanation. Never silently switch providers or fall back to local inference.

## Phase 2 direction

[Direct passage](../ASSISTANT.md#direct-a-passage-with-the-chat-model) is available from the active cloud chat in a saved chapter script. The local review endpoint prepares a bounded request without contacting the provider. Each grant can hold one pending review. Its five-minute, single-use token binds the document revision, selected lines, skill, brief, model, role, usage estimate and exact outbound request. A new chat turn or review invalidates the token.

Sending consumes the token and rebuilds the request before making one call. The provider sees numbered lines, never internal identifiers. The casting role returns descriptions keyed to the existing speaker labels. The scene role uses the quick planner's schema, restores the original identifiers locally and saves a new editable draft after rechecking the source. There is no response cache. Provider, model and role identify the saved draft's origin. Neither role reads chat history or sends its reply to later turns.

## Integration points

Pass the selected provider explicitly into [the chat turn](../../src/kakapo/studio/conversation/director.py). A global entry in [the local picker](../../src/kakapo/llm_providers.py) could affect unrelated scene planning or background tasks. Reuse the existing tool and structured decision interfaces. Each adapter translates wire formats and reports its usable context, response allowance, capabilities, usage and safe errors. Unsupported capabilities remain unavailable. No workflow branches on a book, GPU or particular model name.

Enforce the same scope when [assembling messages](../../src/kakapo/studio/conversation/function_calls.py), [restoring sessions](../../src/kakapo/studio/conversation/sessions.py) and [advancing a plan](../../src/kakapo/studio/conversation/series.py). Check authorization independently of anything the model says.

## Release checks

- Inventory every tool and field eligible to reach a cloud request. Block unclassified tools and results by default. Exercise a newly installed plugin and a skill asking for another project. Inspect the final serialized request for leaks.
- Test with two simultaneous chats, separate documents, a private earlier exchange and its summary, a paired phone, a revoked key and a restart. Confirm no data crosses scopes and no cloud traffic occurs by default.
- Run a transcript edit through both adapters, preview, approve, undo and compare with the local path. Verify the response to a missing local Director, cancellation during a retry, failed requests and exhausted limits.
- Before enabling cloud direction, compare at least two books with different settings and casts. Hold audio models and source passages constant. Review speaker continuity, delivery, cue timing, ambience transitions, silence, unsupported effects, number of calls and tokens. Keep listening and audio rendering local.

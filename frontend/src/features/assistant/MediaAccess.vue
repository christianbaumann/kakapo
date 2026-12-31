<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import { useStudio } from '../../stores/studio'
import { onThisComputer } from './cloud'
import { request } from './protocol'

interface Access {
  allow: boolean
  include_audio: boolean
  include_cues: boolean
  expires_in: number
  pending?: { request_id: string; picture: string; scope: 'frames' | 'audio' | 'cues'; replacing: boolean }
}
declare const PJ: {
  id: string | null
  p?: { reference?: { artifact: string; name: string; kind: string } }
}
declare function pjShown(): boolean
declare function pjPause(): void

const studio = useStudio()
const ui = (en: string, zh: string) => (studio.lang === 'zh' ? zh : en)
const dialog = ref<HTMLDialogElement>()
const state = shallowRef<Access>()
const pending = computed(() => state.value?.pending)
const includeAudio = ref(false)
const includeCues = ref(false)
const busy = ref(false)
const error = ref('')
const current = () => (pjShown() && PJ.id && PJ.p?.reference?.kind === 'video' ? PJ.p.reference : null)
const picture = computed(() => (studio.project?.ready && onThisComputer() ? current() : null))
const base = (id: string) => '/api/projects/' + encodeURIComponent(id) + '/video/'
let session: AbortController | undefined
let decision = 0

// Only check the visible video. Never put client credentials in the renderer.
watch(
  [() => studio.project?.id, () => picture.value?.artifact],
  ([id, artifact], _, cleanup) => {
    state.value = undefined
    error.value = ''
    busy.value = false
    if (!id || !artifact) return
    const controller = (session = new AbortController())
    const signal = controller.signal
    const url = base(id)
    let timer: ReturnType<typeof setTimeout>
    cleanup(() => {
      clearTimeout(timer)
      controller.abort()
      dialog.value?.close()
    })
    async function check() {
      try {
        if (document.hidden || busy.value || current()?.artifact !== artifact || PJ.id !== id) return
        const before = decision
        const next = await request<Access>('consent', undefined, signal, url)
        if (decision !== before) return
        if (signal.aborted || busy.value || PJ.id !== id || current()?.artifact !== artifact) return
        if (next.pending && next.pending.picture !== artifact) return
        if (next.pending?.request_id !== pending.value?.request_id) {
          dialog.value?.close()
          error.value = ''
          includeCues.value =
            (!next.pending?.replacing && next.include_cues) || next.pending?.scope === 'cues'
          includeAudio.value =
            (!next.pending?.replacing && next.include_audio) || next.pending?.scope === 'audio'
        }
        state.value = next
        if (next.pending && !dialog.value?.open && !document.querySelector('dialog[open]')) {
          pjPause()
          await nextTick()
          if (!signal.aborted && pending.value === next.pending) dialog.value?.showModal()
        }
      } catch {
        // Keep the revoke control available during temporary connectivity failures.
      } finally {
        if (!signal.aborted) timer = setTimeout(check, 1250)
      }
    }
    void check()
  },
  { immediate: true },
)

async function decide(allow: boolean, revoke = false) {
  const signal = session?.signal
  const id = PJ.id
  const artifact = picture.value?.artifact
  const ask = pending.value
  if (!signal || signal.aborted || !id || !artifact || busy.value || (!revoke && !ask)) return
  if (id !== studio.project?.id || artifact !== current()?.artifact || (ask && ask.picture !== artifact))
    return
  decision++
  busy.value = true
  error.value = ''
  try {
    const result = await request<Access>(
      'consent',
      {
        picture: artifact,
        allow,
        ...(!revoke && { request_id: ask?.request_id }),
        ...(allow && includeCues.value && { include_cues: true }),
        ...(allow && includeAudio.value && { include_audio: true }),
      },
      signal,
      base(id),
    )
    if (signal.aborted) return
    state.value = result
    dialog.value?.close()
  } catch {
    if (!signal.aborted)
      error.value = ui('Access could not be updated. Try again.', '无法更新访问权限，请重试。')
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
</script>

<template>
  <button v-if="state?.allow" class="btn sharing" :disabled="busy" @click="decide(false, true)">
    {{ ui('Stop sharing', '停止共享') }} · {{ Math.max(1, Math.ceil(state.expires_in / 60)) }}
    {{ ui('min', '分钟') }}
  </button>
  <span v-if="error && !pending" role="alert">{{ error }}</span>
  <Teleport to="body">
    <dialog
      ref="dialog"
      class="media-access"
      aria-labelledby="media-title"
      @keydown.stop
      @cancel.prevent="decide(false)"
    >
      <template v-if="pending">
        <div class="sh-head">
          <h2 id="media-title">
            {{
              pending.replacing
                ? ui('Switch MCP connections?', '切换 MCP 连接？')
                : pending.scope === 'audio'
                  ? ui('Share generated effects?', '共享生成的音效？')
                  : pending.scope === 'cues'
                    ? ui('Share the sound cue sheet?', '共享音效表？')
                    : ui('Let an agent see this video?', '允许智能体查看此视频？')
            }}
          </h2>
          <p>{{ picture?.name }}</p>
        </div>
        <div class="sh-body">
          <p>
            {{
              pending.replacing
                ? ui(
                    'This will stop sharing with the previous connection. Only switch if you started a new request.',
                    '切换后将停止与上一个连接共享。仅在你发起了新请求时切换。',
                  )
                : ui(
                    'Only allow this if you asked your MCP agent to work on this video.',
                    '仅在你刚刚让 MCP 智能体处理此视频时允许。',
                  )
            }}
          </p>
          <p>
            {{
              ui(
                'The agent and its provider can see frames and descriptions. Original audio stays private.',
                '智能体及其服务商可能收到视频画面和描述。不会共享原始音频。',
              )
            }}
          </p>
          <label>
            <input
              type="checkbox"
              v-model="includeCues"
              :disabled="busy || (!pending.replacing && state?.include_cues) || pending.scope === 'cues'"
            />
            {{
              ui(
                'Share the saved cue sheet, including prompts, timing, mix settings and model details',
                '共享已保存的音效表，包括提示词、时间、混音设置和模型信息',
              )
            }}
          </label>
          <label>
            <input
              type="checkbox"
              v-model="includeAudio"
              :disabled="busy || (!pending.replacing && state?.include_audio) || pending.scope === 'audio'"
            />
            {{
              ui(
                'Share new effects from this agent, including measurements and clips up to 12 seconds each',
                '共享此智能体提案中新生成的音效，包括测量数据和每段最长 12 秒的片段',
              )
            }}
          </label>
          <p v-if="error" role="alert">{{ error }}</p>
        </div>
        <div class="sh-foot">
          <button autofocus class="btn" :disabled="busy" @click="decide(false)">
            {{ ui('Decline', '拒绝') }}
          </button>
          <button class="btn primary" :disabled="busy" @click="decide(true)">
            {{
              pending.replacing
                ? ui('Switch for 15 minutes', '切换并允许 15 分钟')
                : state?.allow
                  ? ui('Allow until access expires', '允许至原权限到期')
                  : ui('Allow for 15 minutes', '允许 15 分钟')
            }}
          </button>
        </div>
      </template>
    </dialog>
  </Teleport>
</template>

<style scoped>
.media-access {
  width: min(440px, calc(100vw - 32px));
  font-size: 13px;
}
.sh-body {
  gap: 14px;
}
.sh-body p,
.sh-head p {
  margin: 0;
  color: var(--label2);
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.sh-head p {
  margin-top: 5px;
}
.sh-body label {
  display: flex;
  gap: 9px;
  align-items: flex-start;
  line-height: 1.4;
}
.sh-body input {
  margin: 2px 0 0;
  flex-shrink: 0;
}
.sh-foot {
  flex-wrap: wrap;
}
.sharing {
  color: var(--accent-text);
}
</style>

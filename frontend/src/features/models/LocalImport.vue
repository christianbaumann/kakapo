<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import LocalServer from './LocalServer.vue'
import LocalSetup from './LocalSetup.vue'
import type { ImportRequest } from './reveal'
import { runtimeName } from './runtimes'
import FolderField from './FolderField.vue'
import { commands, type LocalModels, type ModelRow } from './catalog'
import {
  scanFolder,
  type Scan,
  inspectFolder,
  type ScanReason,
  useLocalJob,
  type Inspection,
} from './localModels'
import { fileSize } from './modelStorage'
import type { ModelRoles } from './modelRoles'
import { local as localized } from '../../api/shared'

const props = defineProps<{
  request?: ImportRequest
  lang: 'en' | 'zh'
  busy: boolean
  selection: ModelRoles
  servers: ModelRow[]
  requestedAction?: 'server'
}>()
const emit = defineEmits<{
  connected: [id: string]
  show: [id: string]
  chatServer: []
  browse: []
  runtimes: [id?: string | null]
  updated: []
}>()
const ui = (en: string, zh: string) => (props.lang === 'zh' ? zh : en)
const local = ref<LocalModels>()
const target = ref('')
let selectedRow: HTMLButtonElement | undefined
let selectedKey: string | undefined
const review = ref<HTMLElement>()
const list = ref<HTMLElement>()
const serverChoices = ref<HTMLDetailsElement>()
const working = ref(false)
const path = ref(props.request?.folder ?? '')
const checking = ref(false)
const { error, fail } = useLocalJob()
const inspected = ref<Inspection>()
const results = ref<Scan>()
const filter = ref('')
const matches = computed(() =>
  (results.value?.models ?? []).filter((m) =>
    [m.name, m.folder, m.filename, m.runtime_name, m.family, task(m.task)]
      .join(' ')
      .toLowerCase()
      .includes(filter.value.toLowerCase().trim()),
  ),
)
const reasons = computed(
  () =>
    ({
      ready: ui('Ready to test', '可测试'),
      needs_components: ui('Needs setup', '需要安装'),
      registered: ui('In My models', '已添加'),
      incomplete: ui('Missing files', '缺少文件'),
      chat_needs_server: ui('Possible chat models', '可能是对话模型'),
      unavailable_here: ui('Unavailable here', '当前设备不可用'),
      unrecognized: ui('Unrecognized', '无法识别'),
    }) satisfies Record<ScanReason, string>,
)
const groups = computed(() => {
  const byReason = new Map<ScanReason, Inspection[]>()
  for (const item of matches.value) {
    const key = item.reason
    if (!byReason.has(key)) byReason.set(key, [])
    byReason.get(key)!.push(item)
  }
  return (Object.keys(reasons.value) as ScanReason[]).flatMap((reason) => {
    const rows = byReason.get(reason)
    if (!rows) return []
    const needed = new Set(rows.flatMap((m) => m.components.filter((c) => !c.ready).map((c) => c.id)))
    return [{ reason, rows, needed: needed.size }]
  })
})
const canUse = computed(() =>
  groups.value.some((g) =>
    g.rows.some((m) => m.next_actions.includes('review') || m.next_actions.includes('open')),
  ),
)
const offersChat = computed(() => matches.value.some((m) => m.next_actions.includes('chat_server')))
const label = (m: Inspection) =>
  [task(m.task), m.runtime_name && runtimeName(m.runtime_name), m.bytes && fileSize(m.bytes)]
    .filter(Boolean)
    .join(' · ')
const keyOf = (m: Inspection) => JSON.stringify([m.folder, m.package, m.filename, m.name])
async function back() {
  inspected.value = undefined
  error.value = ''
  await nextTick()
  const row = Array.from(list.value?.querySelectorAll<HTMLElement>('[data-result]') ?? []).find(
    (candidate) => candidate.dataset.result === selectedKey,
  )
  const control = selectedRow?.isConnected ? selectedRow : row?.querySelector('button')
  ;(control ?? list.value)?.focus()
}
async function changed() {
  emit('updated')
  const folder = path.value.trim()
  const last = results.value
  if (!last || last.models.length < 2) return
  try {
    const fresh = await scanFolder(folder)
    if (!disposed && results.value === last && path.value.trim() === folder) results.value = fresh
  } catch (reason) {
    fail(reason)
  }
}
watch(
  () => props.requestedAction,
  async (action) => {
    if (action === 'server') {
      await nextTick()
      if (serverChoices.value) {
        serverChoices.value.open = true
        serverChoices.value.querySelector('summary')?.focus()
      }
    }
  },
  { immediate: true },
)
const audio = computed(() => local.value?.audio.find((m) => m.id === target.value))
const cached = computed(() => {
  if (audio.value) return audio.value.paths.map((folder) => ({ label: audio.value!.repo, folder }))
  const chat = (local.value?.chat ?? []).map((m) => ({
    label: [m.repo, m.runtime, m.folder.match(/[\\/]snapshots[\\/]([a-f0-9]{8})/i)?.[1]]
      .filter(Boolean)
      .join(' · '),
    folder: m.folder,
  }))
  const snapshots = (local.value?.snapshots ?? []).map((m) => ({
    label:
      [m.repo, m.name, m.revision.slice(0, 8)].filter(Boolean).join(' · ') +
      (m.complete ? '' : ui(' · incomplete', ' · 不完整')),
    folder: m.folder,
  }))
  return [...chat, ...snapshots].sort((a, b) => a.label.localeCompare(b.label))
})
const disabled = computed(() => props.busy || props.selection.saving || checking.value || working.value)
const offline = computed(() => !!audio.value && !!local.value?.offline)
const task = (kind: Inspection['task']) =>
  kind
    ? {
        speech: ui('Text to speech', '语音合成'),
        listening: ui('Transcription', '转录'),
        chat: ui('Chat', '对话'),
        music: ui('Music', '音乐'),
        sfx: ui('Sound effects', '音效'),
        convert: ui('Voice conversion', '声音转换'),
      }[kind]
    : ''
let disposed = false
async function scan() {
  try {
    local.value = await commands.localModels()
    if (local.value.problem) error.value = local.value.problem
    if (!audio.value) target.value = ''
  } catch (err) {
    fail(err)
  }
}
onMounted(async () => {
  await scan()
  const repo = props.request?.repo
  if (!repo || !local.value || path.value || disposed) return
  const requested = repo.split('#')[0]! + '/'
  const matches = [
    ...local.value.chat.filter((m) => m.repo === repo),
    ...(local.value.snapshots ?? []).filter((m) => requested.startsWith((m.ref || m.repo) + '/')),
  ]
  if (matches.length === 1) path.value = matches[0]!.folder
})
onUnmounted(() => {
  disposed = true
})
watch(
  () => props.busy,
  (busy) => {
    if (!busy) void scan()
  },
)
watch(target, () => {
  path.value = ''
})
watch([target, path], () => {
  error.value = ''
  inspected.value = undefined
  results.value = undefined
  filter.value = ''
})
function onCopyToggle(event: Event) {
  if (!(event.target as HTMLDetailsElement).open) target.value = ''
}
async function submit(selected?: Inspection, event?: Event) {
  if (event?.currentTarget instanceof HTMLButtonElement) {
    selectedRow = event.currentTarget
    selectedKey = selected && keyOf(selected)
  }
  const folder = path.value.trim()
  if (!folder || disabled.value || offline.value) return
  checking.value = true
  error.value = ''
  inspected.value = undefined
  try {
    if (audio.value) {
      await commands.localAudio(audio.value.id, folder)
      return
    }
    if (!selected) {
      results.value = undefined
      filter.value = ''
      const found = await scanFolder(folder)
      if (disposed || path.value.trim() !== folder) return
      results.value = found
      if (found.models.length !== 1) return
      selected = found.models[0]
    }
    const result =
      selected && selected.status !== 'ready'
        ? selected
        : await inspectFolder(selected?.folder ?? folder, selected?.package ?? undefined)
    if (disposed || path.value.trim() !== folder) return
    inspected.value = result
    await nextTick()
    review.value?.focus()
  } catch (err) {
    fail(err)
  } finally {
    checking.value = false
  }
}
</script>
<template>
  <div class="discover-panel import-local">
    <b v-if="request?.repo">{{ request.repo }}</b>
    <span class="hint" v-if="offline">{{
      ui(
        'Verification needs internet access. Close Verify and copy to scan offline.',
        '验证需要联网。收起“验证并复制”即可离线扫描。',
      )
    }}</span>
    <span class="hint" v-else-if="audio"
      >{{
        ui(
          'Kakapo contacts Hugging Face to check file hashes and copies verified files for',
          'Kakapo 会连接 Hugging Face 核对哈希并复制已验证的文件，模型为',
        )
      }}
      <b>{{ audio.repo }}</b>.</span
    >
    <span class="hint" v-else>{{
      ui(
        'Choose a model or a whole library, including ComfyUI, audio.cpp or Hugging Face folders. Files stay in place.',
        '选择单个模型或整个模型库，包括 ComfyUI、audio.cpp 或 Hugging Face 目录。文件保留在原处。',
      )
    }}</span>
    <div class="picker">
      <FolderField v-model="path" :lang="lang" :disabled="disabled" @error="fail" @submit="submit()" />
      <button
        type="button"
        class="btn primary"
        :disabled="disabled || offline || !path.trim()"
        @click="submit()"
      >
        {{
          checking
            ? ui('Checking…', '正在检查…')
            : audio
              ? ui('Verify and copy', '验证并复制')
              : ui('Scan folder', '扫描目录')
        }}
      </button>
    </div>
    <template v-if="results">
      <span v-if="results.truncated || results.skipped" class="small warn">
        {{
          ui(
            'Some folders were skipped or the scan limit was reached. Select a smaller folder or the original location of a linked folder.',
            '已跳过部分目录或达到扫描上限，请选择更小的目录或链接指向的原始目录。',
          )
        }}
      </span>
      <span v-if="!results.models.length" class="hint" role="status">
        {{
          ui(
            'No models found. Try a folder containing model files.',
            '未发现模型。请选择包含模型文件的目录。',
          )
        }}
      </span>
      <template v-if="results.models.length > 1">
        <button v-if="inspected" type="button" class="linkbtn" :disabled="disabled" @click="back">
          {{ ui('Back to results', '返回扫描结果') }} ({{ results.models.length }})
        </button>
        <div v-show="!inspected" class="scan-results">
          <input
            v-if="results.models.length > 5"
            v-model="filter"
            class="field"
            type="search"
            :placeholder="ui('Filter results', '筛选结果')"
            :aria-label="ui('Filter results', '筛选结果')"
          />
          <div class="summary small" role="status">
            <span v-if="!matches.length">{{ ui('No matching files', '无匹配文件') }}</span>
            <span v-for="group in groups" :key="group.reason"
              >{{ reasons[group.reason] }} · {{ group.rows.length }}</span
            >
          </div>
          <template v-if="matches.length && !canUse">
            <button v-if="offersChat" class="btn" type="button" @click="emit('chatServer')">
              {{ ui('Connect a local chat server', '连接本机对话服务') }}
            </button>
            <button
              v-else-if="matches.some((m) => m.next_actions.includes('locate'))"
              class="linkbtn"
              type="button"
              @click="
                submit(
                  matches.find((m) => m.next_actions.includes('locate')),
                  $event,
                )
              "
            >
              {{ ui('Show missing files', '查看缺少的文件') }}
            </button>
            <button v-else class="linkbtn" type="button" @click="emit('browse')">
              {{ ui('Browse compatible models', '浏览兼容模型') }}
            </button>
          </template>
          <div class="matches" ref="list" tabindex="-1">
            <section v-for="group in groups" :key="group.reason">
              <div v-if="group.needed" class="hint">
                {{
                  ui(
                    `Required components · ${group.needed}. Shared components install once.`,
                    `${group.rows.length} 个模型共需 ${group.needed} 个组件，共享组件只安装一次。`,
                  )
                }}
              </div>
              <div v-for="m in group.rows" :key="keyOf(m)" :data-result="keyOf(m)" class="match">
                <div>
                  <b>{{ m.name }}</b>
                  <span class="hint">{{ label(m) }}</span>
                  <span v-if="m.problem" class="small warn">{{ localized(m.problem) }}</span>
                  <details>
                    <summary class="small">{{ ui('File details', '文件详情') }}</summary>
                    <span class="hint">{{ m.folder }} {{ m.filename }}</span>
                  </details>
                </div>
                <button
                  v-if="m.next_actions.includes('setup')"
                  type="button"
                  class="btn"
                  :disabled="disabled"
                  @click="submit(m, $event)"
                >
                  {{
                    m.reason === 'needs_components'
                      ? ui('Review setup', '查看安装项')
                      : ui('Review', '查看')
                  }}
                </button>
                <button
                  v-else-if="m.existing"
                  type="button"
                  class="linkbtn"
                  @click="emit('show', m.existing)"
                >
                  {{ ui('In My models', '已添加') }}
                </button>
                <button
                  v-else
                  type="button"
                  class="linkbtn"
                  :disabled="disabled"
                  @click="submit(m, $event)"
                >
                  {{ m.reason === 'incomplete' ? ui('Missing files', '缺少文件') : ui('Details', '详情') }}
                </button>
              </div>
            </section>
          </div>
        </div>
      </template>
    </template>
    <section v-if="inspected" class="review" ref="review" tabindex="-1">
      <b>{{ inspected.name }}</b>
      <span v-if="inspected.task" class="hint">{{ label(inspected) }}</span>
      <span v-if="inspected.problem" class="small warn">{{ localized(inspected.problem) }}</span>
      <span v-if="inspected.missing.length" class="small">{{ inspected.missing.join(', ') }}</span>
      <span class="hint">{{ inspected.folder }} {{ inspected.filename }}</span>
      <LocalSetup
        v-if="inspected.next_actions.includes('setup')"
        :info="inspected"
        :lang="lang"
        :busy="busy"
        :role="request?.role"
        :selection="selection"
        @show="emit('show', $event)"
        @updated="changed"
        @working="working = $event"
        @recheck="submit(inspected)"
        @runtimes="emit('runtimes', $event)"
      />
      <button
        v-else-if="inspected.existing"
        type="button"
        class="linkbtn"
        @click="emit('show', inspected.existing)"
      >
        {{ ui('Show in My models', '在我的模型中查看') }}
      </button>
      <button
        v-else-if="inspected.next_actions.includes('chat_server')"
        type="button"
        class="btn"
        @click="emit('chatServer')"
      >
        {{ ui('Connect a local chat server', '连接本机对话服务') }}
      </button>
      <button
        v-else-if="inspected.next_actions.includes('rescan')"
        type="button"
        class="btn"
        :disabled="disabled"
        @click="submit()"
      >
        {{ ui('Rescan after adding missing files', '补齐文件后重新扫描') }}
      </button>
      <button
        v-if="inspected.next_actions.includes('browse')"
        type="button"
        class="btn"
        @click="emit('browse')"
      >
        {{ ui('Browse compatible models', '浏览兼容模型') }}
      </button>
    </section>
    <span v-if="error" class="small warn" role="alert">{{ error }}</span>
    <details ref="serverChoices">
      <summary class="small">{{ ui('Connect a local server', '连接本机服务器') }}</summary>
      <button class="linkbtn" type="button" @click="emit('chatServer')">
        {{ ui('Use a local chat server…', '使用本机对话服务…') }}
      </button>
      <section
        v-for="s in servers"
        :key="s.id"
        class="from-server"
        :data-server="s.id"
        :aria-label="s.name"
      >
        <b>{{ s.name }}</b>
        <template v-if="s.server?.set_up">
          <span class="hint">{{ ui('Connected', '已连接') }} · {{ s.server.host }}</span>
          <button type="button" class="linkbtn" @click="emit('show', s.id)">
            {{ ui('Show in My models', '在我的模型中查看') }}
          </button>
        </template>
        <template v-else-if="s.server">
          <span class="hint">{{
            ui(
              'Already downloaded or running? Kakapo uses it through your own server, with no second download. Start the server with your model folder, then connect.',
              '已下载或正在运行？Kakapo 会通过你自己的服务使用它，无需重复下载。请先用模型目录启动服务，再连接。',
            )
          }}</span>
          <LocalServer
            :id="s.id"
            :name="s.name"
            :lang="lang"
            :server="s.server"
            :busy="busy"
            :active="false"
            @connected="emit('connected', $event)"
          />
        </template>
      </section>
    </details>
    <label class="small" v-if="cached.length"
      >{{ ui('Found in Hugging Face cache', '在 Hugging Face 缓存中找到') }}
      <select
        class="field"
        :value="cached.some((m) => m.folder === path) ? path : ''"
        :disabled="disabled"
        @change="path = ($event.target as HTMLSelectElement).value"
      >
        <option value="">{{ ui('Select a folder…', '选择目录…') }}</option>
        <option v-for="m in cached" :key="m.folder" :value="m.folder" :title="m.folder">
          {{ m.label }}
        </option>
      </select></label
    >
    <details v-if="local?.audio.length" @toggle="onCopyToggle">
      <summary class="small">{{ ui('Verify and copy into Kakapo', '验证并复制到 Kakapo') }}</summary>
      <label class="small"
        >{{ ui('Use files for', '使用方式') }}
        <select v-model="target" class="field" :disabled="disabled">
          <option value="">{{ ui('Use in place · Detect model', '直接使用 · 自动识别模型') }}</option>
          <optgroup :label="ui('Verify and copy into Kakapo', '验证并复制到 Kakapo')">
            <option v-for="m in local.audio" :key="m.id" :value="m.id">{{ m.name }} · {{ m.repo }}</option>
          </optgroup>
        </select></label
      >
    </details>
  </div>
</template>
<style scoped>
.picker,
.match {
  display: flex;
  gap: 10px;
  align-items: end;
  flex-wrap: wrap;
}
.picker > :first-child {
  flex: 1 1 210px;
  min-width: 0;
}
.scan-results {
  display: grid;
  gap: 8px;
  grid-template-columns: minmax(0, 1fr);
}
.summary {
  display: flex;
  gap: 6px 16px;
  flex-wrap: wrap;
}
.matches {
  max-height: 38vh;
  overflow: auto;
}
.match {
  padding: 10px 4px;
  border-bottom: 1px solid var(--sep);
  align-items: center;
}
.match > div {
  flex: 1 1 180px;
  min-width: 0;
}
.match span {
  display: block;
}
summary {
  cursor: pointer;
}
details[open] > summary {
  margin-bottom: 8px;
}

.import-local,
.review {
  display: grid;
  gap: 8px;
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
}
.review {
  border: 1px solid var(--sep);
  border-radius: 9px;
  padding: 12px;
  background: var(--insp);
}
.import-local :deep(label .field) {
  display: block;
  width: 100%;
  margin-top: 4px;
}
.import-local button {
  justify-self: start;
}
.from-server {
  min-width: 0;
  padding-bottom: 12px;
  border-bottom: 0.5px solid var(--sep);
}
.from-server .hint {
  display: block;
  margin-top: 2px;
}
</style>

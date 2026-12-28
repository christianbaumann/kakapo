<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import LocalServer from './LocalServer.vue'
import HardwareBadge from './HardwareBadge.vue'
import FolderField from './FolderField.vue'
import { commands, type LocalModels, type ModelRow, type Role } from './catalog'
import {
  scanFolder,
  type Scan,
  inspectFolder,
  addExternal,
  useLocalJob,
  type Inspection,
} from './localModels'
import { fileSize } from './modelStorage'
import type { ModelRoles } from './modelRoles'
import { local as localized } from '../../api/shared'

const props = defineProps<{
  request?: { repo: string; role?: Role }
  lang: 'en' | 'zh'
  busy: boolean
  selection: ModelRoles
  servers: ModelRow[]
}>()
const emit = defineEmits<{ connected: [id: string]; show: [id: string] }>()
const ui = (en: string, zh: string) => (props.lang === 'zh' ? zh : en)
const local = ref<LocalModels>()
const target = ref('')
const role = ref<Role>(props.request?.role ?? 'assistant')
const path = ref('')
const checking = ref(false)
const applied = ref(false)
const { current, fraction, error, fail, follow, cancel } = useLocalJob()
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
const language = ref('')
const name = ref('')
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
const disabled = computed(() => props.busy || props.selection.saving || checking.value)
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
  applied.value = false
  inspected.value = undefined
  results.value = undefined
  filter.value = ''
})
watch(role, () => {
  applied.value = false
})
function onCopyToggle(event: Event) {
  if (!(event.target as HTMLDetailsElement).open) target.value = ''
}
async function submit(selected?: Inspection) {
  const folder = path.value.trim()
  if (!folder || disabled.value || offline.value) return
  checking.value = true
  error.value = ''
  applied.value = false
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
    language.value = ''
    name.value = result.name
  } catch (err) {
    fail(err)
  } finally {
    checking.value = false
  }
}
async function useFiles() {
  const info = inspected.value
  if (!info?.token || disabled.value || info.status !== 'ready') return
  error.value = ''
  checking.value = true
  try {
    if (info.task === 'chat') {
      const result = await commands.localChat(info.folder)
      if (disposed || props.busy || info !== inspected.value) return
      await props.selection.apply(role.value, result.folder)
      applied.value = !props.selection.error
    } else {
      const result = await follow(
        await addExternal(
          info.token,
          name.value.trim(),
          info.needs_language ? language.value.trim().toLowerCase() : undefined,
        ),
      )
      if (!result?.id) return
      await commands.refreshPluginModels()
      if (!disposed) emit('show', result.id)
    }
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
          checking && !current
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
        <button
          v-if="inspected"
          type="button"
          class="linkbtn"
          :disabled="disabled"
          @click="inspected = undefined"
        >
          {{ ui('Back to results', '返回扫描结果') }} ({{ results.models.length }})
        </button>
        <template v-else>
          <input
            v-if="results.models.length > 5"
            v-model="filter"
            class="field"
            type="search"
            :placeholder="ui('Filter results', '筛选结果')"
            :aria-label="ui('Filter results', '筛选结果')"
          />
          <span class="small" role="status">{{ matches.length }} {{ ui('results', '项结果') }}</span>
          <div class="matches">
            <div v-for="m in matches" :key="m.folder + (m.package || m.name)" class="match">
              <div>
                <b>{{ m.name }}</b>
                <span class="hint">{{
                  [task(m.task), m.runtime_name, m.bytes && fileSize(m.bytes)].filter(Boolean).join(' · ')
                }}</span>
                <span class="hint">{{ m.folder }} {{ m.filename }}</span>
                <span v-if="m.problem" class="small warn">{{ localized(m.problem) }}</span>
                <span v-else-if="!m.runtime_ready" class="hint">{{
                  ui('Needs runtime', '需安装运行环境')
                }}</span>
              </div>
              <button v-if="m.existing" type="button" class="linkbtn" @click="emit('show', m.existing)">
                {{ ui('In My models', '已添加') }}
              </button>
              <button
                v-else-if="m.status !== 'unsupported'"
                type="button"
                class="btn"
                :disabled="disabled"
                @click="submit(m)"
              >
                {{ m.status === 'ready' ? ui('Review', '查看') : ui('Missing files', '缺少文件') }}
              </button>
            </div>
          </div>
        </template>
      </template>
    </template>
    <section v-if="inspected" class="review">
      <b>{{ inspected.name }}</b>
      <span v-if="inspected.task" class="hint"
        >{{ task(inspected.task) }} · {{ inspected.runtime_name }} · {{ fileSize(inspected.bytes) }}</span
      >
      <span v-if="inspected.problem" class="small warn">{{ localized(inspected.problem) }}</span>
      <span v-if="inspected.missing.length" class="small">{{ inspected.missing.join(', ') }}</span>
      <span class="hint">{{ inspected.folder }} {{ inspected.filename }}</span>
      <button
        v-if="inspected.existing"
        type="button"
        class="linkbtn"
        @click="emit('show', inspected.existing)"
      >
        {{ ui('Show in My models', '在我的模型中查看') }}
      </button>
      <template v-else-if="inspected.status === 'ready'">
        <HardwareBadge :hardware="inspected.hardware" />
        <span v-if="!inspected.runtime_ready" class="hint">{{
          ui('Runtime setup requires a separate download.', '运行环境需单独下载。')
        }}</span>
        <label v-if="inspected.task === 'chat'" class="small"
          >{{ ui('Use for', '用于') }}
          <select v-model="role" class="field" :disabled="disabled">
            <option v-for="(label, id) in selection.names" :key="id" :value="id">{{ label }}</option>
          </select></label
        >
        <template v-else>
          <label class="small"
            >{{ ui('Library name', '模型名称')
            }}<input class="field" v-model="name" maxlength="80" :disabled="disabled"
          /></label>
          <label v-if="inspected.needs_language" class="small"
            >{{ ui('Language code', '语言代码')
            }}<input class="field" v-model="language" placeholder="en" maxlength="3" :disabled="disabled"
          /></label>
          <span class="hint">{{
            ui(
              'Kakapo will check the files without copying them. Test the model in My models before using it.',
              'Kakapo 会检查文件且不复制。使用前请在“我的模型”中测试。',
            )
          }}</span>
        </template>
        <template v-if="current">
          <span class="hint" role="status">{{ ui('Checking files…', '正在核对文件…') }}</span>
          <progress :value="fraction" max="1" :aria-label="ui('Checking files', '核对文件')" /><button
            type="button"
            class="linkbtn"
            @click="cancel"
          >
            {{ ui('Cancel', '取消') }}
          </button>
        </template>
        <button
          v-else
          type="button"
          class="btn primary"
          :disabled="
            disabled ||
            (inspected.needs_language && !/^[a-z]{2,3}$/i.test(language.trim())) ||
            (inspected.task !== 'chat' && !name.trim())
          "
          @click="useFiles"
        >
          {{
            checking
              ? ui('Checking…', '正在检查…')
              : inspected.task === 'chat'
                ? ui('Use this folder', '使用此目录')
                : ui('Add to library', '添加到我的模型')
          }}
        </button>
      </template>
    </section>
    <span v-if="error" class="small warn" role="alert">{{ error }}</span>
    <span v-else-if="applied" class="small ok" role="status">{{
      ui('Using this folder.', '已使用此目录。')
    }}</span>
    <details v-if="servers.length">
      <summary class="small">{{ ui('Connect a local server', '连接本机服务器') }}</summary>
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
.import-local label .field {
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

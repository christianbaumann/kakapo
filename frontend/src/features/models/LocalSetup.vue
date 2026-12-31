<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref } from 'vue'
import { commands, type Role } from './catalog'
import { fileSize } from './modelStorage'
import {
  addExternal,
  checkExternal,
  chooseTranscription,
  setupLocal,
  testChat,
  useLocalJob,
  type Inspection,
  type JobResult,
} from './localModels'
import type { ModelRoles } from './modelRoles'
import FolderField from './FolderField.vue'
import HardwareBadge from './HardwareBadge.vue'

const props = defineProps<{
  info: Inspection
  lang: 'en' | 'zh'
  selection: ModelRoles
  role?: Role
  busy: boolean
}>()
const emit = defineEmits<{
  show: [id: string]
  working: [busy: boolean]
  updated: []
  recheck: []
  runtimes: [id?: string | null]
}>()
const ui = (en: string, zh: string) => (props.lang === 'zh' ? zh : en)
const name = ref(props.info.name)
const language = ref('')
const role = ref<Role>(props.role ?? 'assistant')
const copy = ref(false)
const source = ref('')
const pending = ref<'setup' | 'register' | 'test' | 'use'>()
const prepared = ref<JobResult>()
const sample = ref<JobResult>()
const applied = ref(false)
const stopped = ref(false)
const status = ref<HTMLElement>()
const { current, fraction, error, fail, follow, cancel } = useLocalJob()
const chat = computed(() => props.info.task === 'chat')
const components = computed(() => props.info.components.filter((c) => !c.ready))
// A private model environment has no standalone controls. Only link to a row the server can manage.
const runtimeTarget = computed(() => {
  const candidates = prepared.value ? props.info.components : components.value
  return candidates.find((part) => part.runtime_target)?.runtime_target
})
const program = computed(() => components.value.find((c) => c.reusable && c.copy))
const disabled = computed(() => !!pending.value || props.busy || props.selection.saving)
const valid = computed(
  () =>
    !!props.info.token &&
    (chat.value || !!name.value.trim()) &&
    (!props.info.needs_language || /^[a-z]{2,3}$/i.test(language.value.trim())),
)
const action = computed(() => {
  if (prepared.value) return ui('Retry test', '重新测试')
  if (components.value.length) return ui('Set up and test', '安装并测试')
  return chat.value || props.info.existing ? ui('Test model', '测试模型') : ui('Add and test', '添加并测试')
})
let disposed = false
onUnmounted(() => {
  disposed = true
})

async function run(mode: 'register' | 'setup' | 'use') {
  if (disabled.value || !valid.value || !props.info.token) return
  const token = props.info.token
  const code = props.info.needs_language ? language.value.trim().toLowerCase() : undefined
  stopped.value = false
  error.value = ''
  pending.value = mode
  emit('working', true)
  try {
    if (mode === 'use') {
      const result = prepared.value
      if (!result || !sample.value) return
      if (result.speech) await commands.narrate(result.speech)
      else if (result.transcription) await chooseTranscription(result.id!, true)
      else if (result.folder) {
        const saved = await props.selection.apply(role.value, result.folder)
        if (!saved)
          throw new Error(
            props.selection.error ||
              ui('Try again after the current task finishes.', '请等待当前任务完成后重试。'),
          )
      } else return
      applied.value = true
      return
    }
    if (mode === 'register') {
      const result = await follow(await addExternal(token, name.value.trim(), code))
      if (!result?.id) {
        stopped.value = true
        return
      }
      await commands.refreshPluginModels()
      if (!disposed) emit('show', result.id)
      return
    }
    if (!prepared.value) {
      const result = await follow(
        await setupLocal({
          token,
          name: chat.value ? undefined : name.value.trim(),
          language: code,
          copy_from: copy.value ? source.value.trim() : undefined,
        }),
      )
      if (!result) {
        stopped.value = true
        return
      }
      if (disposed) return
      prepared.value = result
    }
    pending.value = 'test'
    const target = prepared.value
    if (chat.value && target.folder) {
      const response = await testChat(token)
      sample.value = {
        text: response.tools
          ? ui('Test passed with tool support.', '测试通过，支持工具调用。')
          : ui('Chat test passed.', '对话测试通过。'),
      }
    } else if (target.id) {
      sample.value = await follow(await checkExternal(target.id, 'test'))
      stopped.value = !sample.value
    } else throw new Error(ui('Check the model folder again.', '请重新检查模型目录。'))
  } catch (err) {
    fail(err)
  } finally {
    pending.value = undefined
    if (!disposed) {
      emit('working', false)
      emit('updated')
      await nextTick()
      status.value?.focus({ preventScroll: true })
    } else void commands.refreshPluginModels().catch(fail)
  }
}
</script>
<template>
  <HardwareBadge :key="lang" :hardware="info.hardware" />
  <template v-if="!prepared">
    <label class="small" v-if="!chat && !info.existing"
      >{{ ui('Library name', '模型名称')
      }}<input class="field" v-model="name" maxlength="80" :disabled="disabled"
    /></label>
    <label class="small" v-if="info.needs_language"
      >{{ ui('Language code', '语言代码')
      }}<input class="field" v-model="language" placeholder="en" maxlength="3" :disabled="disabled"
    /></label>
    <span class="hint">{{
      ui(
        'Model files stay in this folder. Testing leaves your current selections unchanged.',
        '模型文件保留在原目录中。测试不会改变当前设置。',
      )
    }}</span>
    <span v-if="info.license" class="hint">{{ ui('Model license', '模型许可') }} · {{ info.license }}</span>
    <div class="setup-parts" v-if="components.length">
      <b>{{ ui('Needed for this model', '此模型所需的组件') }}</b>
      <div v-for="part in components" :key="part.id" class="setup-part">
        <div>
          {{ part.name }} <span v-if="part.version" class="hint"> · {{ part.version }}</span>
          <div class="hint">
            {{
              part.kind === 'program' ? ui('Program', '程序') : ui('Python environment', 'Python 运行环境')
            }}<template v-if="part.license"> · {{ part.license }}</template>
          </div>
        </div>
        <span class="small">{{
          copy && part === program && part.copy
            ? ui('Copy ', '复制 ') + fileSize(part.copy.bytes)
            : part.download_bytes == null
              ? ui('Download size unknown', '下载大小未知')
              : ui('Download ', '下载 ') + fileSize(part.download_bytes)
        }}</span>
      </div>
      <template v-if="program?.copy">
        <label
          ><input type="checkbox" v-model="copy" :disabled="disabled" />
          {{ ui('Copy from my installation', '从已有安装中复制') }}</label
        >
        <template v-if="copy">
          <FolderField
            v-model="source"
            :lang="lang"
            :label="ui('Program folder', '程序目录')"
            :disabled="disabled"
            @error="fail"
          />
          <span class="hint">{{
            ui(
              'Only matching program files are copied. A different build stops setup without downloading a replacement.',
              '仅复制匹配的程序文件。版本不符时将停止安装，不会自动下载替代版本。',
            )
          }}</span>
        </template>
      </template>
      <div class="hint">
        {{
          ui(
            'Kakapo keeps these components in its own runtime folders. Python packages may have separate licenses.',
            'Kakapo 在独立的运行目录中管理这些组件。Python 软件包可能有各自的许可。',
          )
        }}
      </div>
    </div>
  </template>
  <div ref="status" tabindex="-1" class="setup-status" role="status">
    <template v-if="pending">
      {{
        pending === 'test'
          ? ui('Testing model…', '正在测试模型…')
          : pending === 'use'
            ? ui('Applying…', '正在应用…')
            : pending === 'register'
              ? ui('Checking files…', '正在核对文件…')
              : ui('Setting up…', '正在安装…')
      }}
      <span v-if="chat && pending === 'setup'" class="hint">{{
        ui(
          'If a configuration check is running, cancellation takes effect when it finishes.',
          '如正在检查配置，将在检查结束后取消。',
        )
      }}</span>
      <progress :value="fraction" max="1" v-if="current" />
      <button v-if="current" type="button" class="linkbtn" @click="cancel">
        {{ ui('Cancel', '取消') }}
      </button>
    </template>
    <span v-else-if="stopped">{{
      ui('Stopped. Your selection did not change.', '已停止，当前选择未更改。')
    }}</span>
    <span v-else-if="applied" class="ok">{{
      chat ? ui('Using this folder.', '已使用此目录。') : ui('Model selected.', '已选择模型。')
    }}</span>
    <span v-else-if="sample">{{ sample.text || ui('Test passed.', '测试通过。') }}</span>
  </div>
  <div v-if="error" class="small warn" role="alert">{{ error }}</div>
  <span v-if="(error || stopped) && !chat && !prepared && !pending" class="hint">{{
    ui(
      'Files already added to My models stay there. Retry here to finish setup.',
      '已添加到“我的模型”的文件会保留。可在此重试并完成安装。',
    )
  }}</span>
  <audio v-if="sample?.audio" controls :src="sample.audio" />
  <label class="small" v-if="sample && chat && !applied"
    >{{ ui('Use for', '用于') }}
    <select v-model="role" class="field" :disabled="disabled">
      <option v-for="(label, id) in selection.names" :key="id" :value="id">{{ label }}</option>
    </select>
  </label>
  <div v-if="!pending" class="setup-actions">
    <template v-if="!sample">
      <button
        type="button"
        class="btn primary"
        :disabled="disabled || !valid || (copy && !source.trim())"
        @click="run('setup')"
      >
        {{ action }}
      </button>
      <button
        v-if="!prepared && !chat && !info.existing"
        class="linkbtn"
        type="button"
        :disabled="disabled || !valid"
        @click="run('register')"
      >
        {{ ui('Add to library', '添加到我的模型') }}
      </button>
      <button v-if="error" type="button" class="linkbtn" :disabled="disabled" @click="emit('recheck')">
        {{ ui('Check again', '重新检查') }}
      </button>
      <button
        v-if="error && runtimeTarget"
        type="button"
        class="linkbtn"
        @click="emit('runtimes', runtimeTarget)"
      >
        {{ ui('Manage runtimes', '管理运行时') }}
      </button>
    </template>
    <button
      v-else-if="!applied && (chat || prepared?.speech || prepared?.transcription)"
      type="button"
      class="btn primary"
      :disabled="disabled"
      @click="run('use')"
    >
      {{
        chat
          ? ui('Use this folder', '使用此目录')
          : prepared?.speech
            ? ui('Use for narration', '用于旁白')
            : ui('Use for transcription', '用于转录')
      }}
    </button>
    <button
      v-if="!chat && prepared?.id"
      type="button"
      class="linkbtn"
      :disabled="disabled"
      @click="emit('show', prepared.id)"
    >
      {{ ui('Show in My models', '在我的模型中查看') }}
    </button>
  </div>
</template>
<style scoped>
.setup-parts {
  display: grid;
  gap: 9px;
  padding: 12px;
  background: var(--sheet);
  border-radius: 10px;
  font-size: 13px;
}
.setup-part,
.setup-actions,
.setup-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.setup-part {
  justify-content: space-between;
}
.setup-status:empty {
  display: none;
}
.setup-status {
  font-size: 13px;
}
.setup-status progress {
  min-width: 0;
  flex: 1;
}
audio {
  max-width: 100%;
  width: 100%;
}
</style>

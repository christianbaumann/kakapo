<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Cloud, Monitor, X } from '@lucide/vue'
import {
  activate,
  approve,
  cloud,
  discard,
  disconnect,
  listModels,
  onThisComputer,
  type Listing,
} from './cloud'
import ScenePlanDialog from '../chapters/ScenePlanDialog.vue'
import type { SkillPin } from '../../api/skills'
import type { Scope } from './scope'
import { documentKey } from './sessions'

const props = defineProps<{
  scope: Scope
  providers?: Record<string, string>
  skill?: SkillPin
  ui: (en: string, zh: string) => string
  busy: boolean
  local?: string
}>()
const emit = defineEmits<{ fresh: []; disconnect: [] }>()
const directing = ref(false)
const dialog = ref<HTMLDialogElement>()
const showing = ref(false)
// The assistant loads its provider list when opened. A Settings request belongs
// only to the current document and cannot outlive this mounted conversation.
const requested = ref(false)
defineExpose({
  requestPicker() {
    if (!props.busy && !cloud.value && onThisComputer()) requested.value = true
  },
})
async function openPicker() {
  if (props.busy || cloud.value || showing.value || !onThisComputer()) return
  showing.value = true
  await nextTick()
  dialog.value?.showModal()
}
function closePicker() {
  showing.value = false
  clear()
}
const defaults = ref({ requests: 0, tokens: 0 })
const provider = ref('')
const providerName = computed(() => props.providers?.[provider.value])
watch(
  () => props.providers,
  (available) => {
    if (available && !available[provider.value]) provider.value = Object.keys(available)[0] ?? ''
  },
  { immediate: true },
)
watch([requested, providerName, () => props.busy, cloud], ([wanted, available, busy, connected]) => {
  if (!wanted) return
  if (!available && !busy && !connected) return
  requested.value = false
  if (available && !busy && !connected) void openPicker()
})
const listing = ref<Listing>()
const key = ref<HTMLInputElement>()
const model = ref('')
const message = ref('')
const pending = ref(false)
let generation = 0
function leave() {
  disconnect()
  emit('disconnect')
}
function clear() {
  generation++
  pending.value = false
  message.value = model.value = ''
  if (key.value) key.value.value = ''
  if (listing.value) discard(listing.value.ticket)
  listing.value = undefined
}
watch(provider, clear)
watch(
  () => documentKey(props.scope.context),
  () => {
    requested.value = false
    directing.value = false
    clear()
    dialog.value?.close()
  },
)
onBeforeUnmount(clear)
async function submit() {
  if (pending.value || props.busy) return
  const current = ++generation
  pending.value = true
  message.value = ''
  try {
    const selected = listing.value
    if (!selected) {
      const value = key.value?.value.trim()
      if (!value || !/^[!-~]+$/.test(value))
        throw new Error(props.ui('Check your API key.', '请检查 API 密钥。'))
      if (key.value) key.value.value = ''
      const result = await listModels(provider.value, value)
      if (generation !== current) return discard(result.ticket)
      defaults.value = { requests: result.requests, tokens: result.tokens }
      listing.value = result
    } else {
      const usage = await approve(selected, model.value, props.scope.context)
      if (generation !== current || props.busy) {
        discard(selected.ticket)
        if (generation === current) clear()
        return
      }
      const label = providerName.value + ' · ' + model.value
      listing.value = undefined
      emit('fresh')
      activate(selected.ticket, {
        provider: provider.value,
        model: model.value,
        project: props.scope.context.project,
        label,
        usage,
      })
      dialog.value?.close()
    }
  } catch (error) {
    if (generation === current)
      message.value =
        error instanceof TypeError ? props.ui('Connection failed.', '连接失败。') : (error as Error).message
  } finally {
    if (generation === current) pending.value = false
  }
}
</script>

<template>
  <div
    v-if="onThisComputer() && (cloud || providerName)"
    class="provider-row"
    :class="{ connected: cloud }"
  >
    <template v-if="cloud">
      <Cloud :size="15" />
      <div class="summary">
        <b :title="cloud.label">{{ cloud.label }}</b>
        <small
          >{{ cloud.usage.requests }}/{{ cloud.usage.maxRequests }} {{ ui('requests', '次请求') }} ·
          {{ cloud.usage.estimated ? '~' : '' }}{{ cloud.usage.tokens.toLocaleString() }}/{{
            cloud.usage.maxTokens.toLocaleString()
          }}
          tokens</small
        >
      </div>
      <template
        v-if="
          scope.context.workspace === 'script' &&
          scope.context.book &&
          scope.context.chapter &&
          !scope.context.project
        "
      >
        <button type="button" class="link" :disabled="busy" @click="directing = true">
          {{ ui('Direct passage…', '指导片段…') }}
        </button>
        <Teleport to="body">
          <ScenePlanDialog
            v-if="directing"
            cloud-direction
            :initial-skill="skill"
            @close="directing = false"
            @disconnect="leave"
          />
        </Teleport>
      </template>
      <button type="button" class="link" @click="leave">
        {{ ui('Disconnect', '断开连接') }}
      </button>
    </template>
    <template v-else>
      <span class="local" :title="local"><Monitor :size="13" />{{ ui('Local', '本地') }}</span>
      <button class="link" type="button" :disabled="busy" @click="openPicker">
        {{ ui('Use cloud model…', '使用云端模型…') }}
      </button>
    </template>
  </div>
  <dialog v-if="showing" ref="dialog" aria-labelledby="cloud-title" @close="closePicker" @keydown.stop>
    <form @submit.prevent="submit">
      <header>
        <h2 id="cloud-title">{{ ui('New cloud chat', '新建云端对话') }}</h2>
        <button class="ib" type="button" :aria-label="ui('Close', '关闭')" @click="dialog?.close()">
          <X :size="16" />
        </button>
      </header>
      <label
        >{{ ui('Provider', '服务商') }}
        <select v-model="provider" class="field" :disabled="pending">
          <option v-for="(name, id) in providers" :key="id" :value="id">{{ name }}</option>
        </select>
      </label>
      <template v-if="!listing">
        <label
          >{{ ui('API key', 'API 密钥') }}
          <input
            ref="key"
            type="password"
            spellcheck="false"
            autocapitalize="off"
            class="field"
            required
            autocomplete="off"
            :disabled="pending"
            maxlength="512"
          />
        </label>
        <p>
          {{
            ui(
              'Listing models sends your key to the provider without project content. The key stays in memory for this session only.',
              '查询模型时仅向服务商发送密钥，不发送项目内容。密钥仅保留在本次会话的内存中。',
            )
          }}
        </p>
      </template>
      <template v-else>
        <label
          >{{ ui('Model', '模型') }}
          <select v-model="model" class="field" required :disabled="pending">
            <option value="" disabled>
              {{ ui('Choose a model with tool support', '选择支持工具调用的模型') }}
            </option>
            <option v-for="name in listing.models" :key="name" :value="name">{{ name }}</option>
          </select>
        </label>
        <div class="limits">
          <label
            >{{ ui('Request limit', '请求次数上限') }}
            <input
              v-model.number="listing.requests"
              type="number"
              class="field"
              min="1"
              :max="defaults.requests"
              required
            />
          </label>
          <label
            >{{ ui('Token limit', 'Token 上限') }}
            <input
              v-model.number="listing.tokens"
              type="number"
              class="field"
              min="1"
              :max="defaults.tokens"
              required
            />
          </label>
        </div>
        <p>
          <b
            >{{ ui('This chat only', '仅当前对话') }} ·
            {{ scope.parent || scope.item || scope.context.workspace }}</b
          >
        </p>
        <p>
          <b>{{ providerName }}{{ model ? ' · ' + model : '' }}</b>
          {{
            ui(
              ' receives your new messages, selected skill and relevant script, timeline and transcript text, including speaker and track names. Earlier chats, voice samples and audio stay local. Cloud direction and video analysis each require separate approval. Rendering stays local.',
              ' 将收到新消息、选定技能及相关剧本、时间线和转写文字，包括说话人和轨道名称。历史对话、声音样本和音频保留在本机。云端导演和视频分析均需另行授权。渲染在本机完成。',
            )
          }}
        </p>
        <p>
          {{
            ui(
              'Provider charges and retention rules apply. Disconnecting stops new requests and cannot recall text already sent.',
              '服务商的计费和数据保留政策适用。断开连接会阻止新请求，但无法撤回已发送的文字。',
            )
          }}
        </p>
        <button type="button" class="link" :disabled="pending" @click="clear">
          {{ ui('Change API key', '更换 API 密钥') }}
        </button>
      </template>
      <p v-if="message" class="warn" role="alert">{{ message }}</p>
      <footer>
        <button class="link" type="button" @click="dialog?.close()">
          {{ ui('Stay local', '继续本地使用') }}
        </button>
        <button class="primary" type="submit" :disabled="pending || busy || (!!listing && !model)">
          {{
            pending
              ? ui('Connecting…', '正在连接…')
              : listing
                ? ui('Start cloud chat', '开始云端对话')
                : ui('List models', '查询模型')
          }}
        </button>
      </footer>
    </form>
  </dialog>
</template>

<style scoped>
.provider-row,
header,
footer,
.limits {
  display: flex;
  gap: 9px;
  align-items: center;
}
.provider-row {
  font-size: 12px;
  flex: none;
  gap: 6px;
}
.local {
  display: flex;
  align-items: center;
  gap: 3px;
  color: var(--label2);
}
.connected {
  order: -1;
  flex-basis: 100%;
  min-width: 0;
  padding: 5px 7px;
  background: var(--sel);
  border-radius: 6px;
}
.provider-row button {
  flex: none;
}
.summary,
.summary b {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: block;
}
.summary,
label {
  flex: 1;
}
small {
  display: block;
  font-variant-numeric: tabular-nums;
}
dialog {
  background: var(--insp);
  color: var(--label);
  border: 1px solid var(--sep);
  border-radius: 14px;
  width: min(420px, 92vw);
  padding: 20px;
  box-shadow: 0 16px 60px #0003;
}
dialog::backdrop {
  background: #0005;
}
form {
  display: grid;
  gap: 13px;
  font-size: 13px;
}
header {
  justify-content: space-between;
}
footer {
  justify-content: flex-end;
  padding-top: 6px;
  gap: 18px;
}
h2 {
  font-size: 16px;
}
label {
  min-width: 0;
  display: grid;
  gap: 5px;
  font-weight: 550;
}
.field {
  width: 100%;
  min-width: 0;
  font-weight: 400;
}
p {
  line-height: 1.5;
  overflow-wrap: anywhere;
}
form > button {
  justify-self: start;
}
.primary {
  padding: 7px 13px;
  border-radius: 7px;
  background: var(--accent);
  color: white;
}
</style>

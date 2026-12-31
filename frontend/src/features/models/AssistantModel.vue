<script setup lang="ts">
import { computed, nextTick, ref, toRefs, watch } from 'vue'
import { MessageCircle, Clapperboard, Headphones, ChevronDown } from '@lucide/vue'
import { messages } from '../../locales/messages'
import { serverText, tr } from '../../api/shared'
import type { Role } from './catalog'
import { localImportRequest, revealedRole } from './reveal'
import { roles, type ModelRoles } from './modelRoles'
import { reasoningLabel, type ModelOptionsState } from './modelOptions'
const emit = defineEmits<{ find: [role: Role]; tune: [id: string] }>()

const props = defineProps<{
  lang: 'en' | 'zh'
  selection: ModelRoles
  options: ModelOptionsState
  busy: boolean
}>()
const words = computed(() => messages[props.lang])
const { data, names, connecting, saving: choosing, error } = toRefs(props.selection)
const { profiles, dirty, saving: savingOptions, saveDefault } = props.options
const saving = computed(() => choosing.value || savingOptions.value)
const effort = computed(() => {
  const id = data.value?.assistant.current
  const profile = profiles.value.find((p) => p.op === 'chat/1' && p.model === id)
  const field = profile?.schema.properties.reasoning_effort
  if (!profile || !field?.enum?.length) return
  return {
    profile,
    levels: field.enum,
    current: profile.defaults.reasoning_effort ?? field.default,
  }
})
async function chooseEffort(event: Event) {
  const setting = effort.value
  if (!setting || dirty.value || saving.value || props.busy) return
  const select = event.target as HTMLSelectElement
  const value = select.value
  select.value = String(setting.current)
  error.value = ''
  try {
    await saveDefault(setting.profile, 'reasoning_effort', value)
  } catch (reason) {
    error.value = serverText(String(reason instanceof Error ? reason.message : reason))
  }
}
const { apply } = props.selection
const icons = { assistant: MessageCircle, llm: Clapperboard, reviewer: Headphones }
const descriptions = computed(() => {
  const review = data.value?.reviewer
  const listens = review?.options.find((x) => x.id === review.current)?.audio
  return {
    assistant: words.value.agentJob,
    llm: words.value.directorJob,
    reviewer: listens ? words.value.listenerJob : words.value.evidenceJob,
  }
})
const editingRoles = ref(false)
watch(
  [revealedRole, data],
  ([role, models]) => {
    if (!role || !models?.[role]) return
    if (role !== 'assistant') editingRoles.value = true
    revealedRole.value = undefined
    void nextTick(() => document.getElementById(role + '-model')?.focus())
  },
  { immediate: true },
)
const advancedSummary = computed(() =>
  roles
    .filter((role) => role !== 'assistant' && data.value?.[role])
    .map((role) => {
      const row = data.value![role]
      const name = row.follows
        ? words.value.followDirector
        : row.options?.find((item) => item.id === row.current)?.label
      return names.value[role] + ' · ' + (name || words.value.notSelected)
    })
    .join('   /   '),
)
const director = computed(
  () => data.value?.llm.options?.find((o) => o.id === data.value?.llm.current)?.label,
)
function selected(role: Role) {
  const row = data.value?.[role]
  if (role === 'assistant' && connecting.value) return 'server'
  return row?.follows ? '' : (row?.current ?? '')
}
function choose(role: Role, event: Event) {
  const field = event.target as HTMLSelectElement
  const id = field.value
  error.value = ''
  field.value = selected(role)
  if (id === 'online') return emit('find', role)
  const candidate = data.value?.[role]?.options.find((row) => row.id === id)
  if (id === 'folder' || candidate?.needs_test) {
    localImportRequest.value = { repo: '', role, folder: candidate?.id }
    return
  }
  if (role === 'assistant') {
    connecting.value = id === 'server'
    if (connecting.value) return
  }
  void apply(role, id)
}
const base = ref('')
const model = ref('')
function cancelCustom() {
  connecting.value = false
  error.value = ''
}
const canConnect = computed(
  () => !saving.value && !props.busy && !!base.value.trim() && !!model.value.trim(),
)
function connect() {
  if (canConnect.value) void apply('assistant', 'endpoint:' + base.value.trim() + '#' + model.value.trim())
}
</script>
<template>
  <div v-if="error" class="small warn" role="alert">{{ error }}</div>
  <div class="heading">
    <h3>{{ words.activeModels }}</h3>
    <span class="small">{{ saving ? words.modelSaving : words.autoSaved }}</span>
  </div>
  <div v-if="data" class="roles">
    <template v-for="role in roles" :key="role">
      <button
        v-if="role === 'llm'"
        class="role-toggle"
        type="button"
        @click="editingRoles = !editingRoles"
        :aria-expanded="editingRoles"
      >
        <span
          >{{ words.advancedRoles }}<small class="hint">{{ advancedSummary }}</small></span
        ><ChevronDown :size="15" />
      </button>
      <div
        v-if="data[role]"
        v-show="role === 'assistant' || editingRoles"
        class="role"
        :class="role + '-model'"
      >
        <component :is="icons[role]" :size="18" aria-hidden="true" />
        <div>
          <label :for="role + '-model'"
            ><b>{{ names[role] }}</b
            ><span class="small">{{ descriptions[role] }}</span></label
          >
          <button
            v-if="profiles.some((p) => p.model === data?.[role]?.current && p.op === 'chat/1')"
            type="button"
            class="linkbtn configure"
            :disabled="busy || saving || dirty"
            :aria-label="names[role] + ' · ' + words.modelSettings"
            @click="emit('tune', data[role].current)"
          >
            {{ words.modelSettings }}…
          </button>
        </div>
        <select
          :id="role + '-model'"
          :aria-label="names[role]"
          class="field"
          :disabled="busy || saving"
          :value="selected(role)"
          @change="choose(role, $event)"
        >
          <option v-if="role !== 'llm'" value="">
            {{ words.followDirector }}{{ director ? ' · ' + director : '' }}
          </option>
          <option v-else-if="!data.llm.current" disabled value="">
            {{ tr('None yet: Manage Models…') }}
          </option>
          <option
            v-for="row in data[role].options"
            :disabled="row.needs_setup && !row.needs_test"
            :key="row.id"
            :value="row.id"
            :title="row.id"
          >
            {{ row.label
            }}{{
              data[role].options.some((other) => other.label === row.label && other.id !== row.id)
                ? ' · ' + row.id
                : ''
            }}{{ 'audio' in row && row.audio ? ' · ' + words.audioInput : ''
            }}{{ row.needs_test ? ' · ' + words.testFirst : '' }}
          </option>
          <option value="online">{{ words.findChat }}…</option>
          <option v-if="role === 'assistant'" value="server">{{ words.chatServer }}…</option>
          <option value="folder">{{ words.localModel }}</option>
        </select>
        <p
          v-if="role === 'llm' && data.llm.selection === 'previous_unavailable'"
          class="small"
          role="status"
        >
          {{ words.modelAutoReplaced }}
        </p>
        <p v-else-if="role === 'llm' && data.llm.selection === 'unremembered'" class="small" role="status">
          {{ words.modelAutoUnsaved }}
        </p>
        <template v-if="role === 'assistant' && !connecting && effort">
          <label for="agent-reasoning" class="reasoning"
            >{{ words.reasoning }}
            <span class="small" id="agent-effort-help">{{
              dirty ? words.reasoningUnsaved : words.reasoningHint
            }}</span>
          </label>
          <select
            id="agent-reasoning"
            class="field"
            :aria-label="words.reasoning"
            aria-describedby="agent-effort-help"
            :disabled="busy || saving || dirty"
            :value="effort.current"
            @change="chooseEffort"
          >
            <option v-for="level in effort.levels" :key="String(level)" :value="level">
              {{ reasoningLabel(String(level), lang) }}
            </option>
          </select>
        </template>
        <form v-if="role === 'assistant' && connecting" class="chat-server" @submit.prevent="connect">
          <span class="hint">{{ words.chatServerHint }}</span>
          <label
            >{{ words.serverUrl }}
            <input
              v-model="base"
              class="field"
              type="url"
              pattern="[^?#]+"
              :title="words.serverBaseHint"
              spellcheck="false"
              placeholder="http://127.0.0.1:1234/v1"
              :disabled="saving || busy"
              required
            />
          </label>
          <label
            >{{ words.serverModel }}
            <input v-model="model" class="field" spellcheck="false" :disabled="saving || busy" required />
          </label>
          <button type="submit" class="btn primary" :disabled="!canConnect">
            {{ words.connectServer }}
          </button>
          <button type="button" class="linkbtn" :disabled="saving || busy" @click="cancelCustom">
            {{ tr('Cancel') }}
          </button>
        </form>
      </div>
    </template>
  </div>
</template>
<style scoped>
.configure {
  font-size: 12px;
  margin-top: 4px;
}
.heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin: 18px 1px 8px;
}
.heading h3 {
  font-size: 14px;
  margin: 0;
}
.roles {
  border: 1px solid var(--sep);
  border-radius: 12px;
  padding: 0 14px;
}
.role {
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr) minmax(0, 1fr);
  align-items: center;
  gap: 8px 12px;
  padding: 11px 0;
}
.role-toggle {
  display: flex;
  width: 100%;
  min-width: 0;
  padding: 10px 0;
  border: 0;
  border-top: 1px solid var(--sep);
  background: none;
  color: var(--label);
  align-items: center;
  justify-content: space-between;
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.role-toggle .hint {
  display: block;
  margin-top: 3px;
  overflow-wrap: anywhere;
}
.role-toggle svg {
  flex: none;
}
.role-toggle[aria-expanded='true'] svg {
  transform: rotate(180deg);
}
.role + .role {
  border-top: 1px solid var(--sep);
}
.role > svg {
  color: var(--label2);
}
label {
  display: grid;
  gap: 2px;
}
.role :is(input, select) {
  width: 100%;
  min-width: 0;
}
.reasoning {
  grid-column: 2;
}
.chat-server {
  grid-column: 2 / -1;
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 10px;
  font-size: 12px;
}
.chat-server .hint {
  flex-basis: 100%;
}
.chat-server label {
  flex: 1 1 160px;
  min-width: 0;
}
.warn {
  margin: 8px 0;
}
@media (max-width: 570px) {
  .role {
    grid-template-columns: 20px minmax(0, 1fr);
  }
  select {
    grid-column: 2/-1;
  }
}
</style>

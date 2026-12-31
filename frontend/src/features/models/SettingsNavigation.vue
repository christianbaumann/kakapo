<script setup lang="ts">
import { computed, nextTick, watch } from 'vue'
import { Settings2, MessagesSquare, AudioLines, Library, Boxes, Puzzle } from '@lucide/vue'
import { settingsSection as section, type SettingsSection } from './preferences'
import { tr } from '../../api/shared'
const props = defineProps<{ lang: 'en' | 'zh'; dirty: boolean; adding: boolean }>()
const ui = (en: string, zh: string) => (props.lang === 'zh' ? zh : en)
const sections = computed(
  () =>
    ({
      general: [Settings2, ui('General', '通用')],
      library: [Library, ui('My models', '我的模型')],
      ai: [MessagesSquare, ui('AI assistant', 'AI 助手')],
      speech: [AudioLines, ui('Speech', '语音合成')],
      extensions: [Puzzle, ui('Skills & plugins', '技能与插件')],
      runtimes: [Boxes, ui('Runtimes', '运行时')],
    }) as const satisfies Record<Exclude<SettingsSection, 'defaults'>, readonly [unknown, string]>,
)
let libraryScroll = 0
watch(
  () => props.adding,
  (adding) => {
    libraryScroll = 0
    document.getElementById('setupsheet')!.dataset.adding = String(adding)
    document.getElementById('setupbody')!.scrollTop = 0
  },
  { immediate: true },
)
// Legacy 'defaults' links open the editor inside My models, with one mounted draft.
const active = computed(() => (section.value === 'defaults' ? 'library' : section.value))
const heading = computed(() => {
  if (section.value === 'defaults') return ui('Presets & tuning', '预设与参数')
  if (section.value === 'library' && props.adding) return ui('Add model', '添加模型')
  return sections.value[active.value][1]
})
const emit = defineEmits<{ home: [] }>()
// Legacy speech controls remain mounted so editor refreshes never lose their bindings.
watch(
  section,
  (current, previous) => {
    document.getElementById('speech-settings-panel')!.hidden = current !== 'speech'
    document.getElementById('setupsheet')!.dataset.section = current
    const body = document.getElementById('setupbody')!
    if (previous === 'library') libraryScroll = body.scrollTop
    body.scrollTop = 0
    if (current === 'library' && libraryScroll) {
      void nextTick(() => {
        if (section.value === current) body.scrollTop = libraryScroll
      })
    }
  },
  { immediate: true, flush: 'sync' },
)
function navigate(id: SettingsSection) {
  if (section.value === id && id === 'library') emit('home')
  section.value = id
}
</script>
<template>
  <Teleport to="#settings-nav">
    <nav :aria-label="tr('Settings')">
      <template v-for="([icon, title], id) in sections" :key="id">
        <span v-if="id === 'runtimes'" class="advanced-label">{{ ui('Advanced', '高级') }}</span>
        <button :aria-current="active === id ? 'page' : undefined" :data-section="id" @click="navigate(id)">
          <component :is="icon" :size="16" aria-hidden="true" />{{ title
          }}<span
            v-if="dirty && id === 'library'"
            aria-hidden="true"
            :title="ui('Unsaved changes', '更改未保存')"
            >•</span
          >
        </button>
      </template>
    </nav>
  </Teleport>
  <h2 aria-live="polite">
    {{ heading }}
  </h2>
</template>
<style scoped>
nav {
  display: grid;
  gap: 3px;
}
button {
  display: flex;
  align-items: center;
  text-align: left;
  padding: 9px 10px;
  gap: 9px;
  border: 0;
  border-radius: 8px;
  background: none;
  color: var(--label);
  font: inherit;
}
.advanced-label {
  font-size: 11px;
  color: var(--secondary);
  border-top: 1px solid var(--sep);
  margin-top: 10px;
  padding: 12px 10px 4px;
}
button:hover {
  background: var(--hover);
}
button[aria-current] {
  background: var(--sel);
  color: var(--accent-text);
  font-weight: 600;
}
h2 {
  font-size: 18px;
  margin: 0 0 18px;
}
@media (max-width: 700px) {
  nav {
    display: flex;
    overflow-x: auto;
  }
  .advanced-label {
    margin: 0 0 0 4px;
    border-top: 0;
    border-left: 1px solid var(--sep);
    padding: 0 0 0 10px;
    align-self: center;
    white-space: nowrap;
  }
  button {
    white-space: nowrap;
    flex-shrink: 0;
  }
}
</style>

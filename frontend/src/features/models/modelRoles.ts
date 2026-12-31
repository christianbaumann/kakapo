import { computed, reactive, ref, watch } from 'vue'
import { messages } from '../../locales/messages'
import { serverText, tr } from '../../api/shared'
import { commands, type Models, type Role } from './catalog'

export const roles = ['assistant', 'llm', 'reviewer'] as const

// The picker, local library and download results share a single saved selection.
export function useModelRoles(lang: () => 'en' | 'zh', busy: () => boolean) {
  const words = computed(() => messages[lang()])
  const data = ref<Models>()
  const connecting = ref(false)
  const saving = ref(false)
  const error = ref('')
  const names = computed(() => ({
    assistant: words.value.assistantModel,
    llm: tr('Director'),
    reviewer: tr('Reviewer'),
  }))
  let generation = 0
  function fail(reason: unknown) {
    error.value = reason instanceof Error ? serverText(reason.message) : words.value.assistantUnavailable
  }
  async function refresh() {
    const request = ++generation
    try {
      const models = await commands.models()
      if (request === generation && models.assistant) {
        data.value = models
        error.value = ''
      }
    } catch (reason) {
      if (request === generation) fail(reason)
    }
  }
  watch(
    busy,
    (busy) => {
      if (!busy && !saving.value) void refresh()
    },
    { immediate: true },
  )

  async function save(update: () => Promise<Models>) {
    if (saving.value || busy()) return
    generation++
    saving.value = true
    error.value = ''
    try {
      data.value = await update()
      return true
    } catch (reason) {
      fail(reason)
    } finally {
      saving.value = false
    }
  }
  async function apply(role: Role, value: string) {
    if (role === 'assistant' && value && value === data.value?.llm.current) value = 'folder:' + value
    const saved = await save(() => commands.chooseRole(role, value))
    if (saved && role === 'assistant') connecting.value = false
    return !!saved
  }
  const translateLocally = (on: boolean) => save(() => commands.localTranslation(on))
  return reactive({
    data,
    names,
    connecting,
    saving,
    error,
    refresh,
    apply,
    translateLocally,
  })
}
export type ModelRoles = ReturnType<typeof useModelRoles>

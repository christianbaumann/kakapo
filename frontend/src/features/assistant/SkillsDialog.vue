<script setup lang="ts">
import { computed, nextTick, onMounted, ref, shallowRef } from 'vue'
import { Check, Copy, Download, Plus, Upload, X } from '@lucide/vue'
import {
  changeSkill,
  getSkills,
  pinSkill,
  skillSource,
  type Skill,
  type SkillChange,
  type SkillPin,
} from '../../api/skills'
import { serverText } from '../../api/shared'
import { exportSkill, searchSkills } from './skillPicker'

const props = defineProps<{
  ui: (en: string, zh: string) => string
  active?: SkillPin
  manage?: string
  query: string
  initial?: Skill[]
}>()
const emit = defineEmits<{ close: []; choose: [pin: SkillPin]; stale: [] }>()
const dialog = ref<HTMLDialogElement>()
const file = ref<HTMLInputElement>()
const editor = ref<HTMLTextAreaElement>()
const library = shallowRef<Skill[]>([])
const query = ref(props.query)
const picked = ref(props.manage || props.active?.id)
const matches = computed(() => searchSkills(library.value, query.value))
const current = computed(() => matches.value.find((s) => s.id === picked.value) ?? matches.value[0])
const busy = ref(false)
const loaded = ref(false)
const error = ref('')
const confirmRemove = ref(false)
const draft = ref<string>()
const editing = computed(() => draft.value !== undefined)
const template = () =>
  '---\nname: my-skill\ndescription: ' +
  props.ui('Describe when to use this skill.', '描述使用场景。') +
  '\n---\n\n' +
  props.ui(
    'Explain your approach and what to check before finishing.',
    '写下你的方法，以及完成前要检查的内容。',
  )
function edit(text?: string) {
  draft.value = text
  error.value = ''
  nextTick(() => editor.value?.focus())
}
function update(skills: Skill[]) {
  loaded.value = true
  library.value = skills
  const pin = props.active
  if (pin && !skills.some((s) => s.id === pin.id && s.revision === pin.revision && s.enabled)) emit('stale')
}
function select(id: string) {
  picked.value = id
  confirmRemove.value = false
  error.value = ''
}
async function run(task: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await task()
  } catch (e) {
    error.value =
      e instanceof Error && e.message
        ? serverText(e.message)
        : props.ui('Could not open Skills.', '无法打开技能库。')
  } finally {
    busy.value = false
  }
}
async function save(change: SkillChange) {
  const result = await changeSkill(change)
  if (change.action === 'import') {
    draft.value = undefined
    query.value = ''
  }
  update(result.skills)
  select(result.id)
  await nextTick()
  dialog.value?.querySelector('.skill-list [aria-pressed="true"]')?.scrollIntoView({ block: 'nearest' })
}
function change(skill: Skill, action: 'enable' | 'disable' | 'remove') {
  void run(() => save({ action, id: skill.id, revision: skill.revision }))
}
function importFile() {
  const chosen = file.value?.files?.[0]
  if (!chosen) return
  file.value!.value = ''
  void run(async () => {
    if (!/\.md$/i.test(chosen.name) || chosen.size > 16 * 1024)
      throw new Error(
        props.ui(
          'Choose one Markdown (.md) file up to 16 KB.',
          '请选择一个不超过 16 KB 的 Markdown (.md) 文件。',
        ),
      )
    const markdown = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(
      await chosen.arrayBuffer(),
    )
    await save({ action: 'import', markdown })
  })
}
function load() {
  void run(async () => update(await getSkills()))
}
function choose(skill: Skill) {
  emit('choose', pinSkill(skill))
  dialog.value?.close()
}
onMounted(() => {
  dialog.value?.showModal()
  if (props.initial) update(props.initial)
  else load()
})
</script>
<template>
  <dialog
    ref="dialog"
    class="skill-library"
    aria-labelledby="skills-title"
    @close="emit('close')"
    @cancel="busy && $event.preventDefault()"
  >
    <div class="sh-head">
      <header>
        <h2 id="skills-title">{{ editing ? ui('Write a skill', '编写技能') : ui('Skills', '技能库') }}</h2>
        <button
          type="button"
          class="ib"
          :disabled="busy"
          :aria-label="ui('Close', '关闭')"
          @click="dialog?.close()"
        >
          <X :size="16" />
        </button>
      </header>
      <p>
        {{
          ui(
            'Skills guide AI Kakapo and scene planning. Your instructions and approval settings take priority.',
            '技能为 AI Kakapo 和场景规划提供指导。你的指令和审批设置优先。',
          )
        }}
      </p>
    </div>
    <section class="sh-body" :aria-busy="busy">
      <template v-if="editing">
        <p>
          {{
            ui(
              'Use a lowercase name with letters, numbers or hyphens. Save a new copy, then review it before enabling.',
              '名称可使用小写英文字母、数字和连字符。保存新副本后，请检查内容再启用。',
            )
          }}
        </p>
        <textarea
          ref="editor"
          v-model="draft"
          :aria-label="ui('Skill Markdown', '技能 Markdown')"
          spellcheck="false"
          :disabled="busy"
        />
      </template>
      <template v-else-if="loaded">
        <div class="toolbar-row">
          <input
            v-model="query"
            type="search"
            :placeholder="ui('Search skills', '搜索技能')"
            :aria-label="ui('Search skills', '搜索技能')"
            :disabled="busy || confirmRemove"
            autofocus
          />
          <button class="btn" :disabled="busy || confirmRemove" @click="edit(template())">
            <Plus :size="14" />{{ ui('Create', '新建') }}
          </button>
          <button class="btn" :disabled="busy || confirmRemove" @click="file?.click()">
            <Upload :size="14" />{{ ui('Import', '导入') }}
          </button>
          <input ref="file" type="file" accept=".md" hidden @change="importFile" />
        </div>
        <div v-if="current" class="skill-grid">
          <div class="skill-list" :aria-label="ui('Installed skills', '已安装技能')" role="group">
            <button
              v-for="s in matches"
              :key="s.id"
              :disabled="busy || confirmRemove"
              :aria-pressed="s.id === current.id"
              @click="select(s.id)"
            >
              <strong>{{ s.title || s.name }}</strong>
              <small>{{ skillSource(s, ui) }} · {{ s.revision.slice(0, 8) }}</small>
              <small v-if="!s.enabled">{{ ui('Disabled', '未启用') }}</small>
              <small v-else-if="s.id === active?.id && s.revision === active.revision"
                ><Check :size="12" /> {{ ui('In use', '使用中') }}</small
              >
            </button>
          </div>
          <article :key="current.id">
            <div>
              <h3>{{ current.title || current.name }}</h3>
              <small v-if="current.listing"
                >{{ current.listing.repository }} · {{ current.listing.version }} ·
                {{ current.listing.revision.slice(0, 8) }}</small
              >
              <small
                >{{ skillSource(current, ui) }} · /{{ current.name }} ·
                {{ current.revision.slice(0, 8) }}</small
              >
            </div>
            <p>{{ current.description }}</p>
            <div class="requirements">
              <small v-if="!current.needs.length">{{
                ui('Requirements unchecked', '尚未检查所需能力')
              }}</small>
              <small
                v-for="need in current.needs"
                :key="need.id"
                :class="{ warn: need.status !== 'ready' }"
              >
                {{ need.id }} ·
                {{
                  need.status === 'ready'
                    ? ui('Ready', '可用')
                    : need.status === 'unknown'
                      ? ui('Unknown', '未知')
                      : ui('Unavailable · Check Models', '不可用 · 请检查模型设置')
                }}
              </small>
            </div>
            <p v-for="warning in current.warnings" :key="warning" class="warn">{{ serverText(warning) }}</p>
            <pre tabindex="0" dir="auto">{{ current.markdown }}</pre>
            <div class="skill-tools">
              <button class="btn" :disabled="busy || confirmRemove" @click="edit(current.markdown)">
                <Copy :size="13" />{{ ui('Edit a copy', '编辑副本') }}
              </button>
              <button
                class="btn"
                :disabled="busy || confirmRemove"
                :title="current.name + '.md'"
                @click="exportSkill(current)"
              >
                <Download :size="13" />{{ ui('Export .md', '导出 .md') }}
              </button>
              <button
                v-if="current.source === 'user'"
                class="linkbtn remove"
                :disabled="busy || confirmRemove"
                @click="confirmRemove = true"
              >
                {{ ui('Remove', '移除') }}
              </button>
            </div>
          </article>
        </div>
        <p v-else role="status">{{ ui('No matching skills.', '没有匹配的技能。') }}</p>
        <p v-if="current && !confirmRemove">
          {{
            ui(
              'Review the Markdown before use or export. Your chat model receives the guidance and may forward it, even through a local server.',
              '使用或导出前请检查 Markdown。聊天模型会接收这些内容，即使是本地服务也可能将其转发。',
            )
          }}
        </p>
      </template>
      <p v-else-if="busy" role="status">{{ ui('Loading skills…', '正在加载技能…') }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
    </section>
    <div class="sh-foot">
      <template v-if="editing">
        <button class="btn" :disabled="busy" @click="edit()">{{ ui('Cancel', '取消') }}</button>
        <button
          class="btn primary"
          :disabled="busy || !draft?.trim()"
          @click="run(() => save({ action: 'import', markdown: draft! }))"
        >
          {{ ui('Save new skill', '保存新技能') }}
        </button>
      </template>
      <template v-else-if="!loaded">
        <button class="btn" :disabled="busy" @click="load">{{ ui('Retry', '重试') }}</button>
      </template>
      <template v-else-if="current && confirmRemove">
        <span>{{ ui('Remove this local copy?', '移除此本地副本？') }}</span>
        <button class="btn" :disabled="busy" @click="confirmRemove = false">
          {{ ui('Cancel', '取消') }}
        </button>
        <button class="btn danger" :disabled="busy" @click="change(current, 'remove')">
          {{ ui('Remove skill', '移除技能') }}
        </button>
      </template>
      <template v-else-if="current">
        <button v-if="current.enabled" class="btn" :disabled="busy" @click="change(current, 'disable')">
          {{ ui('Disable', '停用') }}
        </button>
        <button
          v-if="current.enabled && manage === undefined"
          class="btn primary"
          :disabled="busy || current.needs.some((n) => n.status !== 'ready')"
          @click="choose(current)"
        >
          {{ ui('Use in chat', '在对话中使用') }}
        </button>
        <button
          v-else-if="!current.enabled"
          class="btn primary"
          :disabled="busy"
          @click="change(current, 'enable')"
        >
          {{ ui('Enable skill', '启用技能') }}
        </button>
      </template>
    </div>
  </dialog>
</template>
<style scoped>
.skill-library {
  width: min(760px, calc(100vw - 32px));
}
header,
.toolbar-row,
.skill-tools,
.requirements {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
header {
  justify-content: space-between;
}
h3,
p {
  margin: 0;
}
h3 {
  font-size: 15px;
}
p,
small {
  color: var(--label2);
  font-size: 12px;
  line-height: 1.45;
}
.toolbar-row input {
  flex: 1;
  min-width: 100px;
}
.btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  justify-content: center;
}
.skill-grid {
  display: grid;
  grid-template-columns: minmax(170px, 31%) minmax(0, 1fr);
  gap: 16px;
  height: clamp(250px, 50vh, 480px);
  overflow-wrap: anywhere;
}
.skill-list,
article {
  overflow-y: auto;
  min-height: 0;
}
.skill-list {
  padding: 4px;
  background: var(--side);
  border-radius: 10px;
}
.skill-list button {
  display: grid;
  width: 100%;
  text-align: start;
  padding: 9px;
  border-radius: 7px;
  background: none;
  border: 0;
  gap: 3px;
}
.skill-list button:hover {
  background: var(--hover);
}
.skill-list [aria-pressed='true'] {
  background: var(--sel);
  color: var(--accent-text);
}
.skill-list small {
  font-size: 11px;
}
article {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 4px;
}
pre,
textarea {
  font:
    12px/1.5 ui-monospace,
    monospace;
  background: var(--fill);
  padding: 12px;
  border: 0;
  border-radius: 8px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
pre {
  flex: 1;
  min-height: 112px;
  margin: 0;
  overflow-y: auto;
  user-select: text;
}
textarea {
  width: 100%;
  height: 42vh;
  resize: vertical;
}
.warn {
  color: var(--orange);
}
[role='alert'],
.remove {
  color: var(--red);
  overflow-wrap: anywhere;
}
.sh-foot {
  flex-wrap: wrap;
  min-height: 56px;
}
@media (max-width: 570px) {
  .skill-grid {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: 130px minmax(260px, 1fr);
    height: auto;
  }
}
</style>

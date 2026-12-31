<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { BookOpen, Boxes } from '@lucide/vue'
import { changeSkill, getSkills, type Skill } from '../../api/skills'
import { request } from '../assistant/protocol'
import SkillsDialog from '../assistant/SkillsDialog.vue'

type Listing = {
  id: string
  name: string
  version: string
  description: string
  sha256: string
  repository: string
  code_licence: string
}
type Plugin = Listing & { kind: 'worker' | 'workflow'; operations: string[]; backends: string[] }
type Catalog = { skills: Listing[]; plugins: Plugin[] }
type Local = { id: string; name: string; version: string; source: string; operations: string[] }
type Preview = { token: string; listing: Listing; markdown: string; warnings: string[] }
type Staged = { token: string | null }
declare function plugAddOpen(): void
declare function plugAddReview(item: Staged): void
const props = defineProps<{ lang: 'en' | 'zh' }>()
const ui = (en: string, zh: string) => (props.lang === 'zh' ? zh : en)
const local = shallowRef<Local[]>([])
const skills = shallowRef<Skill[]>([])
const catalog = shallowRef<Catalog>()
const online = ref(false)
const query = ref('')
const link = ref('')
const preview = shallowRef<Preview>()
const manage = ref<string>()
const busy = ref(false)
const error = ref('')
let closed = false
const search = (...text: string[]) =>
  text.join(' ').toLowerCase().includes(query.value.trim().toLowerCase())
const isPlugin = (row: Listing): row is Plugin => 'kind' in row
const results = computed(() => [
  ...(catalog.value?.skills ?? []).filter((s) => search(s.name, s.id, s.description, ui('Skill', '技能'))),
  ...(catalog.value?.plugins ?? []).filter((p) =>
    search(p.name, p.id, p.description, ...p.operations, ...p.backends, ui('Plugin', '插件')),
  ),
])
const installed = computed(() =>
  local.value.filter((p) => search(p.name, p.id, ...p.operations, ui('Plugin', '插件'))),
)
const guidance = computed(() =>
  skills.value.filter((s) => search(s.title, s.name, s.description, s.origin, ui('Skill', '技能'))),
)
const known = (s: Listing) => skills.value.find((x) => x.revision === s.sha256)
async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function refresh() {
  const [a, b] = await Promise.all([
    getSkills(),
    request<{ plugins: Local[] }>('/plugins/installed', undefined, undefined, '/api'),
  ])
  skills.value = a
  local.value = b.plugins
}
function reload() {
  manage.value = undefined
  void run(refresh)
}
function browse(value: boolean) {
  online.value = value
  error.value = ''
  if (value)
    void run(async () => {
      catalog.value = undefined
      catalog.value = await request<Catalog>('/plugins/marketplace', {}, undefined, '/api')
    })
}
function inspect(item: Listing) {
  const existing = known(item)
  if (existing) {
    manage.value = existing.id
    return
  }
  void run(async () => {
    preview.value = await request<Preview>(
      '/skills/preview',
      { id: item.id, sha256: item.sha256 },
      undefined,
      '/api',
    )
  })
}
function back() {
  preview.value = undefined
  error.value = ''
}
function save() {
  const skill = preview.value
  if (!skill) return
  void run(async () => {
    const added = await changeSkill({
      action: 'import',
      markdown: skill.markdown,
      preview_token: skill.token,
    })
    skills.value = added.skills
    preview.value = undefined
    manage.value = added.id
  })
}
function reviewPlugin(item?: Plugin) {
  void run(async () => {
    const data = item ? { id: item.id, sha256: item.sha256 } : { url: link.value.trim() }
    const staged = await request<Staged>('/plugins/add/link', data, undefined, '/api')
    if (closed || !document.getElementById('setupsheet')?.hasAttribute('open')) {
      if (staged.token)
        await fetch('/api/plugins/add/' + encodeURIComponent(staged.token), { method: 'DELETE' })
      return
    }
    plugAddReview(staged)
    link.value = ''
  })
}
onMounted(() => {
  reload()
  document.getElementById('plugaddsheet')?.addEventListener('close', reload)
})
onBeforeUnmount(() => {
  closed = true
  document.getElementById('plugaddsheet')?.removeEventListener('close', reload)
})
</script>
<template>
  <div class="extensions">
    <p class="hint">
      {{
        ui(
          'Skills guide the agent. Plugins add tools and models. Manage model downloads in My models.',
          '技能指导智能体。插件提供工具和模型。请在“我的模型”管理模型下载。',
        )
      }}
    </p>
    <div v-if="preview" class="review">
      <h3>{{ preview.listing.name }}</h3>
      <small
        >{{ preview.listing.repository }} · {{ preview.listing.version }} ·
        {{ preview.listing.code_licence }}</small
      >
      <pre>{{ preview.markdown }}</pre>
      <p v-for="warning in preview.warnings" :key="warning">{{ warning }}</p>
      <p>{{ ui('The copy stays disabled until you enable it.', '导入的副本默认停用，需手动启用。') }}</p>
      <div class="extension-controls">
        <button class="btn" :disabled="busy" @click="back">
          {{ ui('Back', '返回') }}
        </button>
        <button class="btn primary" :disabled="busy" @click="save">
          {{ ui('Import skill', '导入技能') }}
        </button>
      </div>
    </div>
    <template v-else>
      <div class="extension-controls">
        <button class="btn" :aria-pressed="!online" :disabled="busy" @click="browse(false)">
          {{ ui('Installed', '已安装') }}
        </button>
        <button class="btn" :aria-pressed="online" :disabled="busy" @click="browse(true)">
          {{ ui('Community', '社区') }}
        </button>
        <input
          type="search"
          v-model="query"
          :aria-label="ui('Search skills and plugins', '搜索技能和插件')"
          :placeholder="ui('Search skills and plugins', '搜索技能和插件')"
        />
      </div>
      <template v-if="online">
        <p class="hint">
          {{
            ui(
              'Kakapo reads the community registry on GitHub. Review the publisher and contents before adding anything.',
              'Kakapo 从 GitHub 读取社区目录。添加前请查看发布者与内容。',
            )
          }}
        </p>
        <div class="entry" v-for="item in results" :key="(isPlugin(item) ? 'plugin:' : 'skill:') + item.id">
          <component :is="isPlugin(item) ? Boxes : BookOpen" :size="17" />
          <div>
            <strong>{{ item.name }}</strong>
            <small
              >{{ isPlugin(item) ? ui('Plugin', '插件') : ui('Skill', '技能') }} · {{ item.id }} ·
              {{ item.version }} · {{ item.code_licence }}</small
            >
            <p>{{ item.description }}</p>
            <small>{{ item.repository }}</small>
            <small v-if="isPlugin(item)"
              >{{ item.operations.join(', ') }} · {{ item.backends.join(', ') }}</small
            >
          </div>
          <template v-if="isPlugin(item)">
            <small v-if="item.kind === 'workflow'">{{
              ui('Requires workflow support', '需要工作流支持')
            }}</small>
            <button v-else class="btn" :disabled="busy" @click="reviewPlugin(item)">
              {{ ui('Review plugin', '查看插件') }}
            </button>
          </template>
          <button v-else class="btn" :disabled="busy" @click="inspect(item)">
            {{
              known(item)
                ? ui('In library', '已在库中')
                : skills.some((s) => s.listing?.id === item.id)
                  ? ui('Review new copy', '查看新副本')
                  : ui('Review skill', '查看技能')
            }}
          </button>
        </div>
        <p v-if="!busy && !error && !results.length">
          {{ ui('No matching extensions.', '没有找到匹配项。') }}
        </p>
      </template>
      <template v-else>
        <div class="extension-controls">
          <button class="btn" :disabled="busy" @click="manage = ''">
            {{ ui('Manage skills', '管理技能') }}
          </button>
          <button class="btn" :disabled="busy" @click="plugAddOpen()">
            {{ ui('Local plugin…', '本地插件…') }}
          </button>
        </div>
        <form class="extension-controls" @submit.prevent="reviewPlugin()">
          <input
            v-model="link"
            type="url"
            required
            :disabled="busy"
            :aria-label="ui('Plugin link', '插件链接')"
            :placeholder="ui('GitHub repository or HTTPS plugin ZIP', 'GitHub 仓库或 HTTPS 插件 ZIP')"
          />
          <button class="btn" :disabled="busy || !link.trim()">{{ ui('Review link', '查看链接') }}</button>
        </form>
        <div v-for="s in guidance" :key="s.id" class="entry">
          <BookOpen :size="17" />
          <div>
            <strong>{{ s.title }}</strong><small
              >{{ ui('Skill', '技能') }} ·
              {{ s.listing ? s.listing.id + ' · ' + s.listing.version : s.origin }} ·
              {{ s.enabled ? ui('Enabled', '已启用') : ui('Disabled', '已停用') }}</small
            >
          </div>
          <button class="btn" :disabled="busy" @click="manage = s.id">{{ ui('Inspect', '查看') }}</button>
        </div>
        <div v-for="p in installed" :key="p.id" class="entry">
          <Boxes :size="17" />
          <div>
            <strong>{{ p.name }}</strong><small
              >{{ ui('Plugin', '插件') }} · {{ p.id }} · {{ p.version }} ·
              {{ p.source === 'bundled' ? ui('Built-in', '内置') : ui('Added', '已添加') }}</small
            ><small>{{ p.operations.join(', ') }}</small>
          </div>
        </div>
        <p v-if="!busy && !error && !guidance.length && !installed.length">
          {{ ui('No matching extensions.', '没有找到匹配项。') }}
        </p>
      </template>
    </template>
    <p v-if="busy" role="status">{{ ui('Loading…', '加载中…') }}</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <SkillsDialog
      v-if="manage !== undefined"
      :ui="ui"
      query=""
      :initial="skills"
      :manage="manage"
      @close="reload"
    />
  </div>
</template>
<style scoped>
.extensions {
  display: grid;
  gap: 12px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.extension-controls,
.entry {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.extension-controls input,
.entry > div {
  flex: 1 1 180px;
  min-width: 0;
}
.extension-controls input {
  padding: 7px 10px;
}
.extension-controls [aria-pressed='true'] {
  color: var(--accent-text);
  background: var(--sel);
}
.entry {
  border-bottom: 1px solid var(--line);
  padding: 6px 0 12px;
}
.entry > small {
  max-width: 140px;
}
small {
  display: block;
  color: var(--secondary);
  margin-top: 4px;
}
p {
  margin: 4px 0;
}
pre {
  white-space: pre-wrap;
  max-height: 40vh;
  overflow: auto;
  background: var(--hover);
  padding: 12px;
  border-radius: 8px;
}
</style>

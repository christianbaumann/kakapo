<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { Pause, Play, Undo2, X } from '@lucide/vue'
import { useStudio } from '../../stores/studio'
import { production } from '../production/workspace'
import { dirty, readScope, reloadChapter, saveDraft } from '../assistant/scope'
import { localAudio } from '../assistant/protocol'
import { serverText } from '../../api/shared'
import { getSkills, skillSource, skillFields, type Skill } from '../../api/skills'
import { seconds } from '../../components/audioTime'
import BookScenes from './BookScenes.vue'
import ScenePlanEditor from './ScenePlanEditor.vue'
import {
  availableRange,
  chapterPlans,
  editPlan,
  nextRange,
  sceneLines,
  type ChapterPlans,
  type Plan,
  type Preview,
  type Providers,
} from './scenePlan'

const emit = defineEmits<{ close: [] }>()
const studio = useStudio()
const ui = (en: string, zh: string) => (studio.lang === 'zh' ? zh : en)
const {
  context: { book, chapter },
  parent,
} = readScope('chapter')
const api = chapterPlans(book ?? '', chapter ?? 0)
const dialog = ref<HTMLDialogElement>()
const body = ref<HTMLElement>()
const view = shallowRef<ChapterPlans>()
const key = ref('')
const saved = computed(() => view.value?.scenes[key.value])
const skills = shallowRef<Skill[]>([])
const skillId = ref('studio:cinematic-storytelling')
const skill = computed(() => skills.value.find((s) => s.id === skillId.value))
const brief = ref('')
const first = ref(1)
const last = ref(1)
const lines = computed(() => {
  if (!view.value) return []
  if (saved.value) return sceneLines(view.value, saved.value.ids)
  return availableRange(view.value, first.value, last.value)
})
const startLine = (id: string) => (view.value?.lines.findIndex((l) => l.id === id) ?? -1) + 1
const plan = ref<Plan>()
const changed = computed(
  () => !!plan.value && JSON.stringify(plan.value) !== JSON.stringify(saved.value?.plan),
)
const providers = shallowRef<Providers>()
const preview = shallowRef<Preview>()
const direct = ref(false)
const audio = ref<HTMLAudioElement>()
const playing = ref(false)
const heard = ref(false)
const elapsed = ref(0)
const error = ref('')
const busy = ref('')
const stopping = ref(false)
const forget = ref(false)
const undoKey = ref('')
let disposed = false
function current() {
  if (disposed) return false
  const now = readScope('chapter').context
  return !!book && !!chapter && now.book === book && now.chapter === chapter
}
function discard() {
  audio.value?.pause()
  playing.value = heard.value = false
  providers.value = preview.value = undefined
}
watch([plan, direct], discard, { deep: true, flush: 'sync' })
function openScene(id: string) {
  discard()
  if (!id && view.value) {
    const range = nextRange(view.value, studio.selected)
    first.value = range.first
    last.value = range.last
  }
  key.value = id
  direct.value = false
  forget.value = false
  error.value = ''
  plan.value = saved.value && editPlan(saved.value.plan)
  if (body.value) body.value.scrollTop = 0
}
async function run(action: string, task: () => Promise<void>) {
  if (busy.value) return
  busy.value = action
  stopping.value = false
  error.value = ''
  audio.value?.pause()
  try {
    if (!current() || (action !== 'load' && dirty()))
      throw new Error(ui('Save the chapter and reopen Scene plan.', '请保存章节并重新打开场景计划。'))
    await task()
  } catch (e) {
    error.value =
      serverText((e as Error).message) ||
      ui('Could not complete this step. Reopen the plan.', '此步骤未完成，请重新打开场景计划。')
  } finally {
    busy.value = ''
  }
}
async function load() {
  await saveDraft()
  if (dirty() || !current()) throw new Error(ui('Save the chapter before planning.', '请先保存章节。'))
  const data = await api.read()
  view.value = data
  const selected = data.lines[studio.selected]
  const existing = Object.entries(data.scenes).find(([, scene]) => scene.ids.includes(selected?.id))
  openScene(existing?.[0] ?? '')
  skills.value = (await getSkills()).filter((s) => s.enabled)
}
function write(action: 'plan' | 'save' | 'apply' | 'undo' | 'forget') {
  void run(action, async () => {
    const params = {
      plan: { first: first.value, last: last.value, brief: brief.value, ...skillFields(skill.value) },
      save: { key: key.value, plan: plan.value },
      apply: { token: preview.value?.token },
      undo: { token: view.value?.undo },
      forget: { key: key.value },
    }
    const next = action === 'plan' ? lines.value[0].id : action === 'forget' ? '' : key.value
    const updated = await api.change(action, { revision: view.value!.revision, ...params[action] })
    view.value = { models: view.value?.models, ...updated }
    undoKey.value = updated.undo ? next : ''
    openScene(next)
    if (action === 'apply' || action === 'undo') {
      if (!(await reloadChapter(current)))
        throw new Error(
          ui(
            'Audio saved. Reopen the chapter to refresh the timeline.',
            '音频已保存，请重新打开章节刷新时间线。',
          ),
        )
    }
  })
}
const selection = () => ({ revision: view.value!.revision, key: key.value, direct: direct.value })
function check() {
  void run('check', async () => {
    discard()
    providers.value = await api.check(selection())
  })
}
function render() {
  void run('preview', async () => {
    const expected = providers.value
    discard()
    const result = await api.render({ ...selection(), providers: expected })
    if (stopping.value) return
    if (!localAudio(result.url) || !(result.end_s > result.start_s && result.start_s >= 0))
      throw new Error(ui('Invalid scene preview.', '场景试听无效。'))
    providers.value = expected
    elapsed.value = 0
    preview.value = result
  })
}
async function stop() {
  stopping.value = true
  try {
    if (!(await api.stop()).stopped) stopping.value = false
  } catch (e) {
    error.value = serverText((e as Error).message)
    stopping.value = false
  }
}
function play() {
  const player = audio.value
  const scene = preview.value
  if (!player || !scene) return
  if (!player.paused) return player.pause()
  if (player.ended || player.currentTime < scene.start_s || player.currentTime >= scene.end_s)
    player.currentTime = scene.start_s
  void player.play().catch(() => {
    if (player === audio.value) error.value = ui('Could not play the preview.', '无法播放试听。')
  })
}
function progress() {
  const player = audio.value
  const scene = preview.value
  if (!player || !scene) return
  elapsed.value = Math.min(player.currentTime, scene.end_s) - scene.start_s
  if (playing.value && elapsed.value > 0 && !player.seeking) heard.value = true
  if (player.currentTime >= scene.end_s) player.pause()
}
function close() {
  if (busy.value) return
  if (changed.value && !window.confirm(ui('Discard unsaved scene changes?', '放弃未保存的场景更改？')))
    return
  dialog.value?.close()
}
onMounted(() => {
  production.stop()
  dialog.value?.showModal()
  void run('load', load)
})
onBeforeUnmount(() => {
  disposed = true
  audio.value?.pause()
})
</script>
<template>
  <dialog
    ref="dialog"
    class="scene-plan"
    aria-labelledby="scene-title"
    @cancel.prevent="close"
    @close="emit('close')"
  >
    <header class="sh-head">
      <h2 id="scene-title">{{ ui('Scene plan', '场景计划') }}</h2>
      <button class="ib" :aria-label="ui('Close', '关闭')" :disabled="!!busy" @click="close">
        <X :size="16" />
      </button>
      <p>{{ parent }}</p>
    </header>
    <div v-if="view" ref="body" class="sh-body" :inert="!!busy || forget">
      <label
        >{{ ui('Saved scenes', '已保存场景') }}
        <select
          :value="key"
          :disabled="changed"
          @change="openScene(($event.target as HTMLSelectElement).value)"
        >
          <option value="">{{ ui('New scene', '新建场景') }}</option>
          <option v-for="(scene, id) in view.scenes" :key="id" :value="id">
            {{ startLine(id) || '—' }} · {{ scene.plan.intent.slice(0, 65) }}
            {{ scene.applied ? ui(' · Applied', ' · 已应用') : '' }}
          </option>
        </select>
      </label>
      <template v-if="!saved">
        <div class="row">
          <label
            >{{ ui('From line', '起始行')
            }}<input type="number" min="1" :max="view.lines.length" v-model.number="first"
          /></label>
          <label
            >{{ ui('Through line', '结束行')
            }}<input type="number" min="1" :max="view.lines.length" v-model.number="last"
          /></label>
          <label class="skill"
            >{{ ui('Skill', '技能') }}
            <select v-model="skillId">
              <option v-if="!skill" :value="skillId" disabled>
                {{ ui('Select a skill', '选择技能') }}
              </option>
              <option
                v-for="s in skills"
                :key="s.id"
                :value="s.id"
                :disabled="s.needs.some((n) => n.status !== 'ready')"
              >
                {{ s.title || s.name }} · {{ skillSource(s, ui) }} · {{ s.revision.slice(0, 8) }}
              </option>
            </select>
          </label>
        </div>
        <div v-if="lines.length" class="passage" tabindex="0">
          <p v-for="(line, i) in lines" :key="line.id">
            <b>{{ first + i }} · {{ line.role }}</b> {{ line.text }}
          </p>
        </div>
        <p v-else class="warn">
          {{
            ui(
              'Choose up to ' + view.limit + ' consecutive lines without an existing plan.',
              '请选择不超过 ' + view.limit + ' 行且尚未规划的连续台词。',
            )
          }}
        </p>
        <label
          >{{ ui('Your brief (optional)', '创作要求（可选）') }}
          <textarea
            v-model="brief"
            rows="4"
            maxlength="4000"
            :placeholder="
              ui(
                'Leave blank to let the skill direct the scene, or describe the mood, music and effects you want.',
                '留空让技能根据故事安排演绎，也可以描述你想要的氛围、配乐和音效。',
              )
            "
          />
        </label>
        <p>
          {{
            ui(
              'AI Kakapo uses the passage, timing, skill and brief to draft an editable plan. Your audio stays unchanged.',
              'AI Kakapo 根据选中的段落、时长、停顿、技能和创作要求生成可编辑的计划。音频保持不变。',
            )
          }}
        </p>
      </template>
      <template v-else-if="plan">
        <p>
          {{ saved.title }} · {{ saved.skill_revision.slice(0, 8) }}
          {{ saved.brief ? ' · ' + saved.brief : '' }}
        </p>
        <p v-if="saved.applied" role="status">
          {{
            ui(
              'Applied to the chapter. You can edit the audio on the timeline.',
              '已应用到章节。你可以在时间线上编辑音频。',
            )
          }}
        </p>
        <BookScenes
          v-if="saved.applied && lines.length && book && chapter && studio.chapter.mode === 'book'"
          :book="book"
          :chapter="chapter"
          :source="saved"
          :models="view?.models"
          @finish="close()"
        />
        <p v-if="!lines.length" class="warn">
          {{
            ui('These lines changed. Review the chapter before continuing.', '台词已改变。请先检查章节。')
          }}
        </p>
        <ScenePlanEditor
          v-else
          :ui="ui"
          :lines="lines"
          :plan="plan"
          :locked="saved.applied"
          :models="view.models"
          :direct="direct"
          :start="startLine(key)"
          :preview="preview"
        />
        <template v-if="!saved.applied && lines.length">
          <label class="row" v-if="plan.directions.length">
            <input type="checkbox" v-model="direct" />
            {{
              ui(
                'Record new takes for changed directions (up to 100 characters each)',
                '按更改后的指导重新录音（每条最多 100 字）',
              )
            }}
          </label>
          <p v-if="!direct">
            {{
              ui(
                'Keep existing takes and generate missing speech using current settings.',
                '保留现有录音，按当前设置生成缺失的语音。',
              )
            }}
          </p>
          <p v-if="plan.directions.some((d) => d.pause_before_s !== undefined)">
            {{
              ui(
                'Saved pauses apply even when keeping existing takes.',
                '保留原录音时仍会应用计划中的停顿。',
              )
            }}
          </p>
        </template>
      </template>
    </div>
    <section v-if="providers" class="review">
      <p>
        {{
          providers.speech
            ? ui('New speech takes', '新录音') + ' · ' + providers.lines + ' · ' + providers.speech
            : ui('Keep existing speech', '保留已有语音')
        }}
      </p>
      <p v-if="providers.notes?.length" class="warn">
        {{
          ui('Directions kept as notes only on lines ', '仅保留为备注的表演指导，所在行 ') +
          providers.notes.join(', ')
        }}
      </p>
      <p v-for="(provider, i) in providers.layers" :key="i">
        {{ i + 1 }} ·
        {{ plan?.cues[i].kind === 'music' ? ui('Music', '音乐') : ui('Sound effect', '音效') }} ·
        {{ provider }}
      </p>
      <div v-if="preview" class="row">
        <audio
          ref="audio"
          :src="preview.url"
          preload="metadata"
          @loadedmetadata="audio!.currentTime = preview.start_s"
          @playing="playing = true"
          @timeupdate="progress"
          @pause="playing = false"
          @ended="heard = true"
          @error="error = ui('Preview unavailable. Render again.', '无法试听，请重新生成。')"
        />
        <button class="btn" :disabled="!!busy" @click="play">
          <Pause v-if="playing" :size="12" /><Play v-else :size="12" />
          {{ playing ? ui('Pause', '暂停') : ui('Listen to scene', '试听场景') }}
        </button>
        {{ seconds(Math.max(0, elapsed)) }} / {{ seconds(preview.end_s - preview.start_s) }}
      </div>
    </section>
    <p v-if="error" class="notice warn" role="alert">{{ error }}</p>
    <div class="sh-foot">
      <template v-if="busy">
        <span role="status">{{
          busy === 'preview'
            ? ui('Rendering scene…', '正在生成场景…')
            : busy === 'plan'
              ? ui('Planning scene…', '正在规划场景…')
              : ui('Working…', '处理中…')
        }}</span>
        <button v-if="busy === 'preview' || busy === 'plan'" class="btn" :disabled="stopping" @click="stop">
          {{ ui('Stop', '停止') }}
        </button>
      </template>
      <template v-else-if="forget && saved">
        <span>{{ ui('Remove this saved plan?', '移除此计划？') }}</span>
        <button class="btn" @click="forget = false">{{ ui('Cancel', '取消') }}</button>
        <button class="btn danger" @click="write('forget')">{{ ui('Remove plan', '移除计划') }}</button>
      </template>
      <button v-else-if="!view" class="btn" @click="run('load', load)">{{ ui('Retry', '重试') }}</button>
      <button
        v-else-if="!saved"
        class="btn primary"
        :disabled="!lines.length || !skill || skill.needs.some((n) => n.status !== 'ready')"
        @click="write('plan')"
      >
        {{ ui('Create plan', '生成计划') }}
      </button>
      <template v-else>
        <button v-if="!saved.applied" class="linkbtn" @click="forget = true">
          {{ ui('Remove plan', '移除计划') }}
        </button>
        <template v-if="changed">
          <button class="btn" @click="openScene(key)">{{ ui('Revert', '还原') }}</button>
          <button class="btn primary" @click="write('save')">{{ ui('Save changes', '保存更改') }}</button>
        </template>
        <button
          v-else-if="saved.applied && (!view.undo || undoKey !== key)"
          class="btn primary"
          @click="close"
        >
          {{ ui('Done', '完成') }}
        </button>
        <button
          v-else-if="saved.applied && view.undo && undoKey === key"
          class="btn"
          @click="write('undo')"
        >
          <Undo2 :size="13" />{{ ui('Undo apply', '撤销应用') }}
        </button>
        <template v-else-if="!saved.applied && lines.length">
          <button v-if="!providers" class="btn primary" @click="check">
            {{ ui('Check models', '检查模型') }}
          </button>
          <template v-else>
            <button class="btn" @click="render">
              {{ preview ? ui('Render again', '重新生成') : ui('Render preview', '生成试听') }}
            </button>
            <button v-if="preview" class="btn primary" :disabled="!heard" @click="write('apply')">
              {{ ui('Apply scene', '应用场景') }}
            </button>
          </template>
        </template>
      </template>
    </div>
  </dialog>
</template>
<style scoped>
.scene-plan {
  width: min(690px, calc(100vw - 30px));
  font-size: 13px;
  overflow-wrap: anywhere;
}
.sh-head {
  display: grid;
  grid-template-columns: 1fr auto;
  align-items: center;
}
.sh-head p {
  margin: 0;
}
.row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 10px;
}
.skill {
  flex: 1;
  min-width: 160px;
}
label:not(.row) {
  display: grid;
  gap: 6px;
  color: var(--label2);
}
select,
textarea {
  width: 100%;
  min-width: 0;
  max-width: 100%;
}
textarea {
  resize: vertical;
  font: 13px/1.5 var(--font);
}
input[type='number'] {
  width: 78px;
}
p {
  margin: 0;
  line-height: 1.55;
  color: var(--label2);
}
.passage,
.review {
  overflow-y: auto;
  background: var(--fill);
  border-radius: 10px;
  padding: 10px;
}
.passage {
  max-height: 28vh;
  user-select: text;
}
.passage p {
  color: var(--label);
  margin: 5px;
}
.review {
  margin: 0 20px 10px;
  max-height: 23vh;
}
.review .row {
  margin-top: 8px;
}
.sh-foot {
  flex-wrap: wrap;
}
.sh-foot .linkbtn {
  margin-right: auto;
}
.warn {
  color: var(--orange);
}
.notice {
  margin: 0 20px 12px;
  max-height: 12vh;
  overflow: auto;
}
</style>

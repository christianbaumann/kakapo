<script setup lang="ts">
import { computed, onBeforeUnmount, ref, shallowRef } from 'vue'
import { useStudio } from '../../stores/studio'
import { request } from '../assistant/protocol'
import { dirty, readScope, reloadChapter } from '../assistant/scope'
import { chapterPlans, type ChapterPlans, type SavedScene } from './scenePlan'
import { planChapters, produceChapters, sharedModel, type Production } from './bookScenes'

const props = defineProps<{
  book: string
  chapter: number
  source: SavedScene
  models?: ChapterPlans['models']
}>()
const emit = defineEmits<{ finish: [] }>()
const studio = useStudio()
const ui = (en: string, zh: string) => (studio.lang === 'zh' ? zh : en)
type Chapter = { n: number; title: string; include: boolean; progress: { lines: number } }
const dialog = ref<HTMLDialogElement>()
const chapters = ref<Chapter[]>([])
const chosen = ref<number[]>([])
const size = ref(props.source.ids.length)
const brief = ref(props.source.brief)
const direct = ref(props.source.directed ?? false)
const kinds = ['sfx', 'music'] as const
const preferred = ref<Production['models']>({})
for (const kind of kinds) {
  const id = sharedModel(props.source, kind)
  if (id && props.models?.[kind]?.some((m) => m.id === id)) preferred.value[kind] = id
}
const error = ref('')
const status = ref('')
const running = ref(false)
const stopped = ref(false)
const finished = ref(false)
const checked = shallowRef<{ run: Production; batches: Awaited<ReturnType<typeof planChapters>> }>()
const pending = computed(() => checked.value?.batches.flatMap((b) => b.scenes) ?? [])
const providers = computed(() => [
  ...new Set(pending.value.flatMap(({ providers: p }) => [p.speech, ...p.layers]).filter(Boolean)),
])
let active = 0
let touched = false
let disposed = false
function current() {
  if (disposed) return false
  const { context } = readScope('chapter')
  return context.book === props.book && context.chapter === props.chapter && !dirty()
}
function checkpoint(n: number, first: number, rendering: boolean) {
  if (stopped.value || !current())
    throw new Error(
      ui('Stopped. Reopen to resume from the saved scenes.', '已停止。重新打开可从已保存的场景继续。'),
    )
  active = n
  status.value =
    ui(rendering ? 'Producing' : 'Planning', rendering ? '制作中' : '规划中') +
    ui(' · Chapter ', ' · 章节 ') +
    n +
    ui(' · Line ', ' · 台词 ') +
    first
}
async function work(task: () => Promise<void>) {
  error.value = status.value = ''
  running.value = true
  stopped.value = false
  try {
    await task()
  } catch (e) {
    error.value = (e as Error).message
    checked.value = undefined
  } finally {
    running.value = false
    active = 0
  }
}
function open() {
  dialog.value?.showModal()
  void work(async () => {
    const book = await request<{ chapters: Chapter[] }>(
      '/books/' + encodeURIComponent(props.book),
      undefined,
      undefined,
      '/api',
    )
    chapters.value = book.chapters.filter((c) => c.include)
    chosen.value = chapters.value.filter((c) => c.n === props.chapter && c.progress.lines).map((c) => c.n)
  })
}
function plan() {
  void work(async () => {
    const run = {
      book: props.book,
      chapters: chapters.value.filter((c) => chosen.value.includes(c.n)).map((c) => c.n),
      source: props.source,
      brief: brief.value,
      size: size.value,
      direct: direct.value,
      models: { ...preferred.value },
    }
    touched = true
    const batches = await planChapters(run, checkpoint)
    if (!stopped.value) checked.value = { run, batches }
    status.value = ''
  })
}
function produce() {
  const selection = checked.value
  if (!selection) return
  void work(async () => {
    await produceChapters(selection.run, selection.batches, checkpoint)
    checked.value = undefined
    finished.value = true
    status.value = ui(
      'The approved scenes are on the chapter timelines.',
      '已将确认的场景添加到各章时间线。',
    )
  })
}
async function close() {
  if (running.value) return
  dialog.value?.close()
  if (touched) {
    try {
      if (current()) await reloadChapter(current)
    } finally {
      emit('finish')
    }
  }
}
function stop() {
  stopped.value = true
  if (active)
    void chapterPlans(props.book, active)
      .stop()
      .catch(() => {})
}
onBeforeUnmount(() => {
  disposed = true
})
</script>
<template>
  <button class="btn" type="button" @click="open">
    {{ ui('Continue with chapters', '继续制作章节') }}
  </button>
  <Teleport to="body">
    <dialog ref="dialog" class="chapters-plan" aria-labelledby="book-scenes-title" @cancel.prevent="close">
      <h2 id="book-scenes-title">{{ ui('Produce chapters', '制作章节') }}</h2>
      <p>{{ source.title }} · {{ source.skill_revision.slice(0, 8) }}</p>
      <template v-if="!finished">
        <fieldset v-if="!checked" :disabled="running">
          <p>
            {{
              ui(
                'Choose chapters that already have a script and cast. Existing plans stay in place. Split and cast other chapters in the book queue first.',
                '请选择已有剧本和配音的章节。保留已有计划。请先在图书队列中为其他章节分段并分配声音。',
              )
            }}
          </p>
          <div class="chapters">
            <label v-for="c in chapters" :key="c.n"
              ><input type="checkbox" :disabled="!c.progress.lines" v-model="chosen" :value="c.n" />
              {{ c.n }} · {{ c.title }} ({{ c.progress.lines }})</label
            >
          </div>
          <label
            >{{ ui('Maximum lines per scene', '每个场景的最多台词数') }}
            <input type="number" min="1" max="64" v-model.number="size"
          /></label>
          <label
            >{{ ui('Direction for all selected chapters', '所选章节的创作要求')
            }}<textarea rows="3" v-model="brief" maxlength="4000" />
          </label>
          <template v-for="kind in kinds" :key="kind">
            <label v-if="models?.[kind]?.length">
              {{
                kind === 'music'
                  ? ui('Default music model', '默认音乐模型')
                  : ui('Default effects model', '默认音效模型')
              }}
              <select v-model="preferred[kind]">
                <option :value="undefined">{{ ui('Automatic', '自动') }}</option>
                <option v-for="model in models[kind]" :key="model.id" :value="model.id">
                  {{ model.name }}
                </option>
              </select>
            </label>
          </template>
          <label
            ><input type="checkbox" v-model="direct" />
            {{
              ui(
                'Perform new directions, including on previously recorded lines',
                '按新指导重新演绎，包括已有录音的台词',
              )
            }}</label
          >
          <p>
            {{
              ui(
                'Planning saves drafts for uncovered lines. You can review them before generating audio.',
                '规划时只为尚无计划的台词保存草稿。生成音频前可查看草稿。',
              )
            }}
          </p>
        </fieldset>
        <template v-else>
          <p>
            {{
              ui(
                'Pending scenes with this skill, version and brief',
                '使用此技能版本和创作要求的待制作场景',
              )
            }}
            · {{ pending.length }}
          </p>
          <p>
            {{ ui('Speech takes', '语音录制') }} ·
            {{ pending.reduce((sum, s) => sum + s.providers.lines, 0) }} &nbsp;
            {{ ui('New layers', '新增音层') }} ·
            {{ pending.reduce((sum, s) => sum + s.providers.layers.length, 0) }}
          </p>
          <p>{{ providers.join(' · ') }}</p>
          <div class="chapters">
            <template v-for="batch in checked.batches" :key="batch.n">
              <details v-for="item in batch.scenes" :key="item.key">
                <summary>
                  {{ batch.n }} · {{ item.first }}–{{ item.first + item.scene.ids.length - 1 }} &nbsp;
                  {{ item.scene.plan.intent }}
                </summary>
                <p v-if="item.providers.notes?.length">
                  {{ ui('Directions kept as notes on lines', '仅作为备注的表演指导行号') }}
                  {{ item.providers.notes.join(', ') }}
                </p>
                <p v-for="d in item.scene.plan.directions" :key="d.line_id">
                  {{ item.first + item.scene.ids.indexOf(d.line_id) }} · {{ d.delivery }}
                  {{ d.pause_before_s != null ? ' · ' + d.pause_before_s + 's' : '' }}
                </p>
                <p v-for="(cue, i) in item.scene.plan.cues" :key="i">
                  <template v-if="cue.through_line_id">
                    {{ ui('Ambience through line ', '环境声持续至第 ')
                    }}{{ item.first + item.scene.ids.indexOf(cue.through_line_id) }} ·
                  </template>
                  <template v-else-if="cue.placement">
                    {{
                      cue.placement === 'before'
                        ? ui('Before line ', '在此行之前 ')
                        : ui('After line ', '在此行之后 ')
                    }}{{ item.first + item.scene.ids.indexOf(cue.line_id) }} ·
                  </template>
                  {{ cue.anchor }} · {{ cue.prompt }} ·
                  {{ cue.through_line_id ? ui('Source ', '素材时长 ') : '' }}{{ cue.duration_s }}s ·
                  {{ cue.gain_db }} dB
                </p>
              </details>
            </template>
          </div>
          <p v-if="pending.length">
            {{
              ui(
                'Approval renders and applies each listed scene without another prompt. Stop keeps completed scenes. To edit one first, close and open its scene plan.',
                '确认后逐个制作并应用列出的场景，不再逐个提示。停止时保留已完成的场景。如需先编辑，请关闭后打开相应的场景计划。',
              )
            }}
          </p>
        </template>
      </template>
      <p role="status" v-if="status">{{ status }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <footer>
        <button v-if="running" class="btn" :disabled="stopped" @click="stop">
          {{ ui('Stop', '停止') }}
        </button>
        <template v-else>
          <button class="btn" @click="close">{{ ui('Close', '关闭') }}</button>
          <button class="btn primary" v-if="checked && pending.length" @click="produce">
            {{ ui('Approve and produce', '确认并制作') }}
          </button>
          <button
            class="btn primary"
            v-else-if="!checked && !finished"
            :disabled="!chosen.length || !Number.isInteger(size) || size < 1 || size > 64"
            @click="plan"
          >
            {{ ui('Plan and check models', '规划并检查模型') }}
          </button>
        </template>
      </footer>
    </dialog>
  </Teleport>
</template>
<style scoped>
.chapters-plan {
  width: min(560px, 94vw);
  max-height: 88vh;
  overflow: auto;
  background: var(--win);
  color: var(--label);
  border: 1px solid var(--sep);
  border-radius: 16px;
  padding: 24px;
  font-size: 13px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.chapters-plan::backdrop {
  background: rgb(0 0 0 / 32%);
}
.chapters-plan h2 {
  font-size: 19px;
  margin: 0;
}
.chapters-plan p {
  margin: 9px 0;
  color: var(--label2);
}
.chapters-plan fieldset {
  margin: 0;
  padding: 0;
  border: 0;
  min-width: 0;
}
.chapters {
  max-height: 26vh;
  overflow: auto;
  border-block: 1px solid var(--sep);
  margin: 14px 0;
}
.chapters-plan label,
.chapters-plan details {
  display: block;
  padding: 6px 0;
}
.chapters-plan summary {
  cursor: pointer;
}
.chapters-plan input[type='number'],
.chapters-plan textarea {
  background: var(--fill2);
  padding: 7px 10px;
  border-radius: 7px;
  border: 1px solid var(--sep);
  color: inherit;
  font: inherit;
}
.chapters-plan textarea {
  display: block;
  width: 100%;
  margin-top: 4px;
  resize: vertical;
}
.chapters-plan footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 18px;
}
</style>

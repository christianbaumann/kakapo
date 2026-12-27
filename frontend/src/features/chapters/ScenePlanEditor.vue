<script setup lang="ts">
import { Plus, Trash2 } from '@lucide/vue'
import {
  type ChapterPlans,
  type Cue,
  uniqueAnchor,
  type Plan,
  type SceneLine,
  type Preview,
} from './scenePlan'
import { seconds } from '../../components/audioTime'

const props = defineProps<{
  plan: Plan
  lines: SceneLine[]
  start: number
  direct: boolean
  locked: boolean
  preview?: Preview
  models?: ChapterPlans['models']
  ui: (en: string, zh: string) => string
}>()
const direction = (id: string) => props.plan.directions.find((d) => d.line_id === id)
function setPause(line_id: string, event: Event) {
  const input = event.target as HTMLInputElement
  const item = direction(line_id)
  if (!input.value) {
    if (item) {
      delete item.pause_before_s
      if (!item.delivery) props.plan.directions.splice(props.plan.directions.indexOf(item), 1)
    }
  } else if (item) item.pause_before_s = input.valueAsNumber
  else props.plan.directions.push({ line_id, delivery: '', pause_before_s: input.valueAsNumber })
}
function toggleClear(id: string) {
  const list = props.plan.clear_lines ?? []
  const updated = list.includes(id) ? list.filter((line) => line !== id) : [...list, id]
  if (updated.length) props.plan.clear_lines = updated
  else delete props.plan.clear_lines
}
function editDirection(line_id: string, event: Event) {
  const delivery = (event.target as HTMLTextAreaElement).value
  const directions = props.plan.directions
  const i = directions.findIndex((d) => d.line_id === line_id)
  if (i < 0 && delivery) directions.push({ line_id, delivery })
  else if (i >= 0 && !delivery && directions[i].pause_before_s === undefined) directions.splice(i, 1)
  else if (i >= 0) directions[i].delivery = delivery
}
function changeKind(cue: Cue) {
  delete cue.placement
  chooseModel(cue, '')
  setEnd(cue, '')
}
function changeLine(cue: Cue) {
  cue.anchor = cue.placement ? lineText(cue.line_id) : ''
  setEnd(cue, '')
}
function setEnd(cue: Cue, id: string) {
  if (id) {
    delete cue.placement
    cue.through_line_id = id
  } else delete cue.through_line_id
}
function setPlacement(cue: Cue, value: string) {
  if (value === 'before' || value === 'after') {
    cue.placement = value
    if (!cue.anchor) cue.anchor = lineText(cue.line_id)
  } else delete cue.placement
}
function chooseModel(cue: Cue, id: string) {
  if (id) cue.model = id
  else delete cue.model
}
function addCue() {
  props.plan.cues.push({
    kind: 'sfx',
    line_id: props.lines[0].id,
    anchor: '',
    prompt: '',
    duration_s: 2,
    gain_db: -18,
  })
}
const lineText = (id: string) => props.lines.find((line) => line.id === id)?.text ?? ''
</script>
<template>
  <fieldset :disabled="locked" class="scene-editor">
    <label
      >{{ ui('Scene intent', '场景意图') }}
      <textarea rows="2" maxlength="600" v-model="plan.intent" />
    </label>
    <details>
      <summary>
        {{ ui('Voice direction', '声音指导') }} · {{ plan.directions.length }} / {{ lines.length }}
      </summary>
      <section v-for="(line, i) in lines" :key="line.id" class="direction">
        <span>{{ start + i }} · {{ line.role }} — {{ line.text }}</span>
        <textarea
          rows="2"
          maxlength="300"
          :aria-label="ui('Direction for line ', '表演指导 · 第 ') + (start + i)"
          :placeholder="ui('Keep current delivery', '保留原有表演')"
          :value="direction(line.id)?.delivery"
          @input="editDirection(line.id, $event)"
        />
        <small v-if="direct && (direction(line.id)?.delivery.length ?? 0) > 100">{{
          ui(
            'This direction stays as a note. Shorten it to 100 characters to record it.',
            '这条表演指导仅作备注。要重新录音，请缩短至 100 字以内。',
          )
        }}</small>
        <div class="row">
          <label
            >{{ ui('Pause before (s)', '前置停顿（秒）') }}
            <input
              type="number"
              min="0"
              max="60"
              step="0.1"
              :placeholder="ui('Auto', '自动')"
              :value="direction(line.id)?.pause_before_s"
              @input="setPause(line.id, $event)"
            />
          </label>
          <label class="keep-clear">
            <input
              type="checkbox"
              :checked="plan.clear_lines?.includes(line.id)"
              @change="toggleClear(line.id)"
            />
            {{ ui('Keep new music and effects off this line', '此行不添加新音乐和音效') }}
          </label>
        </div>
      </section>
    </details>
    <div class="row">
      <strong>{{ ui('Music and sound effects', '音乐与音效') }} · {{ plan.cues.length }}</strong>
      <button v-if="!locked" class="btn" :disabled="plan.cues.length >= 12" @click="addCue">
        <Plus :size="13" />{{ ui('Add cue', '添加声音') }}
      </button>
    </div>
    <section v-for="(cue, i) in plan.cues" :key="i" class="cue">
      <div class="row">
        <select v-model="cue.kind" @change="changeKind(cue)" :aria-label="ui('Sound type', '声音类型')">
          <option value="sfx">{{ ui('Sound effect', '音效') }}</option>
          <option value="music">{{ ui('Music', '音乐') }}</option>
        </select>
        <select v-model="cue.line_id" :aria-label="ui('Cue line', '所在行')" @change="changeLine(cue)">
          <option v-for="(line, n) in lines" :key="line.id" :value="line.id">
            {{ ui('Line ', '第 ') + (start + n) }} · {{ line.role }}
          </option>
        </select>
        <select
          :aria-label="ui('Cue model', '声音模型')"
          :value="cue.model ?? ''"
          @change="chooseModel(cue, ($event.target as HTMLSelectElement).value)"
        >
          <option value="">{{ ui('Automatic', '自动') }}</option>
          <option
            v-if="cue.model && !models?.[cue.kind]?.some((m) => m.id === cue.model)"
            :value="cue.model"
            disabled
          >
            {{ cue.model }} · {{ ui('Unavailable', '不可用') }}
          </option>
          <option v-for="model in models?.[cue.kind]" :key="model.id" :value="model.id">
            {{ model.name }}
          </option>
        </select>
        <span v-if="preview?.cues[i]"
          >{{ seconds(preview.cues[i].start_s) }} ·
          {{ preview.cues[i].timing === 'estimated' ? ui('Estimated', '估计') : ui('Aligned', '已对齐') }}
          <span v-if="preview.cues[i].span_s != null">
            · {{ ui('Plays for', '播放时长') }} {{ seconds(preview.cues[i].span_s!) }}</span
          >
          <span v-if="preview.cues[i].under_db != null">
            · {{ ui('Measured', '实测') }} {{ -preview.cues[i].under_db! }} dB</span
          >
        </span>
        <button
          v-if="!locked"
          class="ib"
          :aria-label="ui('Remove cue', '移除声音')"
          @click="plan.cues.splice(i, 1)"
        >
          <Trash2 :size="14" />
        </button>
      </div>
      <label v-if="cue.kind === 'sfx'">
        {{ ui('Sound length', '音效时长') }}
        <select
          :value="cue.through_line_id ?? ''"
          @change="setEnd(cue, ($event.target as HTMLSelectElement).value)"
        >
          <option value="">{{ ui('Fixed duration', '固定时长') }}</option>
          <option
            v-for="(line, n) in lines"
            :key="line.id"
            :value="line.id"
            :disabled="n < lines.findIndex((l) => l.id === cue.line_id)"
          >
            {{ ui('Ambience through line ', '环境声持续至第 ') }}{{ start + n }} ·
            {{ line.text.slice(0, 40) }}
          </option>
        </select>
        <small v-if="cue.through_line_id">{{
          ui(
            'The sound repeats with crossfades or trims to fit the recorded lines and pauses.',
            '将根据录音与停顿时长，交叉淡化循环或裁剪环境声。',
          )
        }}</small>
      </label>
      <label v-if="cue.kind === 'sfx' && !cue.through_line_id">
        {{ ui('Play effect', '音效播放时机') }}
        <select
          :value="cue.placement ?? 'anchor'"
          @change="setPlacement(cue, ($event.target as HTMLSelectElement).value)"
        >
          <option value="anchor">{{ ui('At the selected words', '在指定词句处') }}</option>
          <option value="before">{{ ui('Before the line', '在此行之前') }}</option>
          <option value="after">{{ ui('After the line', '在此行之后') }}</option>
        </select>
        <small v-if="cue.placement">{{
          ui(
            'Studio extends the pause if needed so the effect plays between voices.',
            '必要时自动延长停顿，让音效在语音间隙播放。',
          )
        }}</small>
      </label>
      <p dir="auto">{{ lineText(cue.line_id) }}</p>
      <div class="row">
        <label class="anchor"
          >{{
            cue.placement ? ui('Related words', '相关词句') : ui('Start at these words', '从这些词开始')
          }}
          <textarea
            rows="1"
            v-model="cue.anchor"
            :aria-invalid="!uniqueAnchor(lineText(cue.line_id), cue.anchor)"
          />
        </label>
        <label
          >{{ cue.through_line_id ? ui('Source seconds', '素材秒数') : ui('Seconds', '秒')
          }}<input type="number" v-model.number="cue.duration_s" min="0.2" max="60" step="0.1"
        /></label>
        <label
          >{{ ui('Level relative to speech (dB)', '相对语音音量 (dB)')
          }}<input type="number" v-model.number="cue.gain_db" min="-60" max="0" step="0.1"
        /></label>
      </div>
      <small v-if="!uniqueAnchor(lineText(cue.line_id), cue.anchor)">{{
        ui('Copy a phrase that occurs once in the line above.', '请从上方台词中复制仅出现一次的词句。')
      }}</small>
      <label
        >{{ ui('Describe the sound', '描述声音')
        }}<textarea rows="2" v-model="cue.prompt" maxlength="400" />
      </label>
    </section>
  </fieldset>
</template>
<style scoped>
.scene-editor,
.cue,
label,
.direction {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.scene-editor {
  padding: 0;
  border: 0;
  margin: 0;
  gap: 14px;
}
.cue {
  background: var(--fill);
  padding: 12px;
  border-radius: 10px;
  gap: 9px;
}
.row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.row button {
  margin-left: auto;
}
.anchor {
  flex: 1;
  min-width: 160px;
}
label {
  color: var(--label2);
}
textarea {
  resize: vertical;
  width: 100%;
  font: 13px/1.45 var(--font);
}
input[type='number'] {
  width: 84px;
}
.keep-clear {
  display: flex;
  align-items: center;
  gap: 6px;
}
.direction {
  padding: 10px 0;
  border-top: 1px solid var(--sep);
}
select {
  max-width: 45%;
}
p {
  margin: 0;
  user-select: text;
  white-space: pre-wrap;
}
summary {
  cursor: pointer;
  color: var(--accent-text);
}
.direction {
  margin-top: 10px;
}
small {
  color: var(--orange);
}
</style>

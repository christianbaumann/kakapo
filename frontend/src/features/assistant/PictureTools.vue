<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { Eye, Sparkles } from '@lucide/vue'
import { useStudio } from '../../stores/studio'
import { dirty } from './scope'
import { request, type PictureApproval } from './protocol'
import { cloud, onThisComputer } from './cloud'
import { directedCues, type DirectedCue } from './cueSheet'
import type { VideoStep } from '../../actions/registry'

interface Picture {
  artifact: string
  name: string
  duration_s: number
}
interface Status {
  ready: boolean
  max_span_s?: number
  cloud?: { max_span_s: number; max_calls: number; max_frames: number }
  effects?: { id: string; name: string }[]
  label?: string
  problem?: string
  picture: string
  revision: string
}
interface Access {
  allow: boolean
  include_cues?: boolean
  include_audio?: boolean
  grant?: string
  expires_in: number
}

declare const PJ: {
  id: string | null
  p?: { reference?: Picture; name: string }
  t: number
  importErr: string
}
declare function pjShown(): boolean
declare function pjPause(): void
declare function pjImport(files: File[]): Promise<string | undefined>
declare function openProject(id: string, current?: () => boolean): Promise<void>
declare function loadProjects(): Promise<void>

const props = defineProps<{ busy: boolean }>()
const emit = defineEmits<{
  preview: [project: string, title: string, step: VideoStep | PictureApproval]
  audio: [file: File]
}>()
const studio = useStudio()
const ui = (en: string, zh: string) => (studio.lang === 'zh' ? zh : en)
const modal = ref<HTMLDialogElement>()
const pending = ref(false)
const mode = ref<'import' | 'sound' | 'share'>('sound')
const staged = shallowRef<File>()
const brief = ref('')
const cue = ref('')
const effectsModel = ref('')
const start = ref(0)
const end = ref(0)
const instant = ref(0)
const sheet = shallowRef<DirectedCue[]>()
const method = ref<'local' | 'manual' | 'cloud' | 'sheet'>('local')
const accepted = ref(false)
const project = ref('')
const name = ref('')
const picture = shallowRef<Picture>()
const status = shallowRef<Status>()
const access = shallowRef<Access>()
const includeCues = ref(false)
const includeAudio = ref(false)
const error = ref('')
const copied = ref(false)
const selected = computed(() =>
  status.value?.cloud && cloud.value?.project === project.value ? cloud.value : undefined,
)
const span = computed(() =>
  method.value === 'cloud' ? status.value?.cloud?.max_span_s : status.value?.max_span_s,
)
// Never carry permission from a previous edit, connection, or preview.
watch(
  [selected, method, brief, start, end, effectsModel, status],
  () => {
    accepted.value = false
  },
  { flush: 'sync' },
)
watch(method, () => {
  sheet.value = undefined
  error.value = ''
})
async function readSheet(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  const current = status.value
  sheet.value = undefined
  error.value = ''
  if (!file || !current || !picture.value || !onThisComputer()) return
  try {
    if (file.size > 2 * 1024 * 1024) throw new Error('size')
    const cues = directedCues(await file.text(), current.picture, picture.value.duration_s)
    if (current === status.value && input.isConnected && input.files?.[0] === file) sheet.value = cues
  } catch {
    if (current === status.value && input.isConnected && input.files?.[0] === file)
      error.value = ui(
        'Choose a valid JSON cue sheet for this video (up to 2 MB).',
        '请选择与本视频匹配的有效 JSON 音效表（最大 2 MB）。',
      )
  }
}
const valid = computed(() => {
  const duration = picture.value?.duration_s
  if (!duration || !status.value || pending.value || props.busy) return false
  if (method.value === 'sheet') return onThisComputer() && !!sheet.value?.length
  if (method.value === 'manual')
    return (
      cue.value.trim() && Number.isFinite(instant.value) && instant.value >= 0 && instant.value < duration
    )
  return (
    (method.value === 'cloud' ? selected.value && accepted.value : status.value.ready) &&
    brief.value.trim() &&
    Number.isFinite(start.value) &&
    Number.isFinite(end.value) &&
    start.value >= 0 &&
    start.value < end.value &&
    end.value <= duration &&
    end.value - start.value <= (span.value ?? Infinity)
  )
})
const base = () => '/api/projects/' + encodeURIComponent(project.value) + '/video/'
const timeline = () => (pjShown() ? PJ.id || '' : '')
const changed = () => ui('The timeline changed. Reopen the video.', '时间线已更改，请重新打开视频。')
let controller: AbortController | undefined
let timer: ReturnType<typeof setTimeout> | undefined

function release() {
  clearTimeout(timer)
  controller?.abort()
  controller = undefined
  sheet.value = undefined
  access.value = status.value = staged.value = undefined
  pending.value = false
  resetAccessChoices()
  error.value = effectsModel.value = cue.value = brief.value = ''
}
onBeforeUnmount(release)

function offer(file: File) {
  if (!modal.value || modal.value.open || props.busy) return
  mode.value = 'import'
  staged.value = file
  project.value = timeline()
  name.value = project.value ? (PJ.p?.name ?? '') : file.name
  modal.value.showModal()
}
defineExpose({ offer })
function audio() {
  if (staged.value) emit('audio', staged.value)
  modal.value?.close()
}

async function usePicture() {
  const file = staged.value
  if (!file || pending.value || props.busy) return
  pending.value = true
  try {
    let pid = project.value
    if (pid !== timeline() || dirty()) throw new Error(changed())
    if (!pid) {
      const created = await request<{ id: string }>(
        '/projects',
        { name: file.name.slice(0, 80) },
        undefined,
        '/api',
      )
      pid = created.id
      await loadProjects()
      if (timeline() || !modal.value?.open || dirty()) throw new Error(changed())
      await openProject(pid)
    }
    if (pid !== timeline() || !PJ.p || dirty()) throw new Error(changed())
    modal.value?.close()
    const key = await pjImport([file])
    if (key && pid === timeline() && !PJ.importErr && PJ.p?.reference?.artifact === key && !props.busy)
      await show('sound')
  } catch (e) {
    error.value = (e instanceof Error && e.message) || changed()
  } finally {
    pending.value = false
  }
}

function resetAccessChoices() {
  includeCues.value = false
  includeAudio.value = false
  copied.value = false
}
function showAccess(value: Access) {
  access.value = value
  resetAccessChoices()
  clearTimeout(timer)
  if (value.allow)
    timer = setTimeout(() => {
      showAccess({ allow: false, expires_in: 0 })
    }, value.expires_in * 1000)
}
async function share(allow?: boolean) {
  if (pending.value || !controller) return
  const { signal } = controller
  pending.value = true
  error.value = ''
  try {
    if (project.value !== timeline() || picture.value?.artifact !== PJ.p?.reference?.artifact)
      throw new Error(changed())
    const body =
      allow === undefined
        ? undefined
        : {
            allow,
            picture: picture.value?.artifact,
            ...(allow && includeCues.value && { include_cues: true }),
            ...(allow && includeAudio.value && { include_audio: true }),
          }
    const value = await request<Access>('consent', body, signal, base())
    if (!signal.aborted) showAccess(value)
  } catch (e) {
    if (!signal.aborted)
      error.value = (e instanceof Error && e.message) || ui('Cannot change access.', '无法更改访问权限。')
  } finally {
    if (!signal.aborted) pending.value = false
  }
}
async function copy() {
  const grant = access.value?.grant
  if (!grant) return
  try {
    await navigator.clipboard.writeText(grant)
    copied.value = access.value?.grant === grant
  } catch {
    error.value = ui('Clipboard unavailable.', '剪贴板不可用。')
  }
}
async function show(kind: 'sound' | 'share') {
  if (modal.value?.open || !PJ.p?.reference || !timeline()) return
  pjPause()
  release()
  mode.value = kind
  project.value = timeline()
  picture.value = PJ.p.reference
  const duration = picture.value.duration_s
  start.value = 0
  end.value = duration
  instant.value = Math.min(PJ.t, Math.max(0, duration - 0.001))
  brief.value = ui(
    'Add realistic sound effects. Keep the original dialogue clear.',
    '添加逼真的音效，保留清晰的原始对话。',
  )
  method.value = 'local'
  controller = new AbortController()
  const { signal } = controller
  await nextTick()
  modal.value?.showModal()
  if (kind === 'share') return share()
  try {
    const result = await request<Status>('status', undefined, signal, base())
    if (signal.aborted) return
    if (result.picture !== picture.value.artifact) throw new Error(changed())
    status.value = result
    if (result.max_span_s) end.value = Math.min(end.value, result.max_span_s)
    method.value = result.ready ? 'local' : 'manual'
  } catch (e) {
    if (!signal.aborted)
      error.value = (e instanceof Error && e.message) || ui('Video analysis unavailable.', '无法分析视频。')
  }
}
function preview() {
  if (!valid.value || !status.value) return
  if (timeline() !== project.value || picture.value?.artifact !== PJ.p?.reference?.artifact || dirty()) {
    error.value = changed()
    return
  }
  const manual = method.value === 'manual'
  const imported = method.value === 'sheet' ? sheet.value : undefined
  const text = imported
    ? ui(
        imported.length === 1 ? 'Preview imported cue' : 'Preview ' + imported.length + ' imported cues',
        '试听导入的 ' + imported.length + ' 个音效',
      )
    : (manual ? cue.value : brief.value).trim()
  const { picture: artifact, revision } = status.value
  const analysis = { brief: text, start_s: start.value, end_s: end.value }
  let step: VideoStep | PictureApproval
  if (method.value === 'cloud') {
    if (!selected.value || !accepted.value) return
    step = { selected: selected.value, picture: artifact, revision, ...analysis }
    accepted.value = false
  } else
    step =
      manual || imported
        ? {
            op: 'video_sound',
            picture: artifact,
            revision,
            cues: imported ?? [
              { id: crypto.randomUUID(), basis: 'requested', at_s: instant.value, sound: text },
            ],
          }
        : { op: 'sound_for_picture', ...analysis }
  if (effectsModel.value) step.effects_model = effectsModel.value
  modal.value?.close()
  emit('preview', project.value, text, step)
}
</script>

<template>
  <Teleport to="#picture-tools">
    <div class="picture-buttons">
      <button class="btn primary" :disabled="busy" @click="show('sound')">
        <Sparkles :size="14" />{{ ui('Add sound effects', '添加音效') }}
      </button>
      <button class="btn" @click="show('share')">
        <Eye :size="14" />{{ ui('Agent access…', '智能体访问权限…') }}
      </button>
    </div>
  </Teleport>
  <Teleport to="body">
    <dialog
      ref="modal"
      class="picture-dialog"
      aria-labelledby="picture-title"
      @keydown.stop
      @close="!modal?.open && release()"
      @cancel="pending && $event.preventDefault()"
    >
      <div class="sh-head">
        <h2 id="picture-title">
          {{
            mode === 'import'
              ? ui('Use this video in Kakapo', '在 Kakapo 中使用此视频')
              : mode === 'share'
                ? ui('External agent access', '外部智能体访问权限')
                : ui('Add sound effects', '添加音效')
          }}
        </h2>
        <p>{{ mode === 'import' ? staged?.name : picture?.name }}</p>
      </div>
      <div class="sh-body">
        <template v-if="mode === 'import'">
          <p>
            {{
              project
                ? ui(
                    'Use this video on the timeline in “' +
                      name +
                      '”, or attach only its audio to this chat.',
                    '将此视频加入「' + name + '」的时间线，或只将音频附加到当前对话。',
                  )
                : ui(
                    'Create a timeline project for this video, or attach only its audio to this chat.',
                    '为此视频新建时间线项目，或只将音频附加到当前对话。',
                  )
            }}
          </p>
        </template>
        <template v-else-if="mode === 'share'">
          <p>
            {{
              ui(
                'A trusted MCP client with the access key can read frames and descriptions from this video. Its provider may receive them too.',
                '持有访问密钥的受信任 MCP 客户端可读取此视频的画面和描述。其服务商也可能收到这些信息。',
              )
            }}
          </p>
          <template v-if="access?.allow">
            <strong>{{
              ui(
                'Access expires in up to ' + Math.ceil(access.expires_in / 60) + ' minutes.',
                '访问权限将在 ' + Math.ceil(access.expires_in / 60) + ' 分钟内过期。',
              )
            }}</strong>
            <p>
              {{
                access.include_cues
                  ? ui(
                      'The saved sound cue sheet is shared, including prompts, timing, mix settings and model details.',
                      '已共享保存的音效表，包括提示词、时间点、混音设置和模型信息。',
                    )
                  : ui('The saved sound cue sheet stays private.', '未共享保存的音效表。')
              }}
            </p>
            <p>
              {{
                access.include_audio
                  ? ui(
                      'The agent and its provider can receive measurements and clips up to 12 seconds long from new effects rendered for this agent’s proposals. Original audio stays private.',
                      '智能体及其服务商可接收为该智能体的提案新生成的音效测量数据和每段最长 12 秒的片段。不会共享原始音频。',
                    )
                  : ui('Audio and measurements stay private.', '未共享音频和测量数据。')
              }}
            </p>
            <p v-if="access.grant">
              {{
                ui(
                  'Set KAKAPO_VIDEO_GRANT in the client environment. Keep the key out of chat and command history.',
                  '在客户端环境变量中设置 KAKAPO_VIDEO_GRANT。请勿将密钥粘贴到对话或命令历史中。',
                )
              }}
            </p>
            <button v-if="access.grant" class="btn" @click="copy">
              {{ copied ? ui('Key copied', '已复制密钥') : ui('Copy temporary key', '复制临时密钥') }}
            </button>
          </template>
          <template v-else-if="access">
            <label class="consent">
              <input type="checkbox" v-model="includeCues" :disabled="pending" />
              {{
                ui(
                  'Also share the saved sound cue sheet (prompts, timing, mix settings and model details)',
                  '同时共享保存的音效表（提示词、时间点、混音设置和模型信息）',
                )
              }}
            </label>
            <label class="consent">
              <input
                type="checkbox"
                v-model="includeAudio"
                :disabled="pending"
                aria-describedby="picture-audio-notice"
              />
              {{
                ui(
                  'Let the agent listen to new effects rendered for its own proposals',
                  '允许智能体试听为其提案新生成的音效',
                )
              }}
            </label>
            <p id="picture-audio-notice">
              {{
                ui(
                  'The agent and its provider may receive clips up to 12 seconds long and audio measurements. Original audio stays private.',
                  '智能体及其服务商可能收到每段最长 12 秒的音效片段和音频测量数据。不会共享原始音频。',
                )
              }}
            </p>
          </template>
        </template>
        <template v-else-if="status">
          <div class="modes">
            <button
              class="btn"
              :aria-pressed="method === 'local'"
              :disabled="!status.ready"
              @click="method = 'local'"
            >
              {{ ui('Analyze locally', '本地分析') }}
            </button>
            <button
              v-if="selected"
              class="btn"
              :aria-pressed="method === 'cloud'"
              @click="method = 'cloud'"
            >
              {{ ui('Cloud vision', '云端视觉') }}
            </button>
            <button class="btn" :aria-pressed="method === 'manual'" @click="method = 'manual'">
              {{ ui('Timed cue', '定时音效') }}
            </button>
            <button
              v-if="onThisComputer()"
              class="btn"
              :aria-pressed="method === 'sheet'"
              @click="method = 'sheet'"
            >
              {{ ui('Cue sheet', '音效表') }}
            </button>
          </div>
          <p v-if="!status.ready && method === 'manual'" class="warn">
            {{
              status.problem ||
              ui(
                'Local vision unavailable. Describe a sound at the playhead.',
                '本地视觉不可用，请描述播放头处的声音。',
              )
            }}
          </p>
          <template v-if="method === 'sheet'">
            <label
              >{{ ui('JSON cue sheet', 'JSON 音效表')
              }}<input type="file" accept=".json,application/json" @change="readSheet"
            /></label>
            <p>
              {{
                ui(
                  'Choose a sheet for this exact video. Only cue instructions are used, with the local effects model you choose.',
                  '请选择与本视频匹配的音效表。仅使用音效指令及你选择的本地模型。',
                )
              }}
            </p>
            <a class="link" :href="base() + 'direction'" download="Direction.json">{{
              ui('Download saved cue sheet', '下载已保存的音效表')
            }}</a>
            <p v-if="sheet" role="status">
              {{
                ui(
                  sheet.length === 1 ? '1 cue ready' : sheet.length + ' cues ready',
                  '已载入 ' + sheet.length + ' 个音效',
                )
              }}
            </p>
          </template>
          <template v-else-if="method === 'manual'">
            <label
              >{{ ui('Sound to add', '要添加的声音') }}<textarea v-model="cue" maxlength="400" rows="3" />
            </label>
            <label
              >{{ ui('Sync time (seconds)', '同步时间（秒）')
              }}<input type="number" v-model.number="instant" min="0" step="any"
            /></label>
          </template>
          <template v-else>
            <p v-if="method === 'cloud'">
              <strong>{{ selected?.label || ui('Cloud chat disconnected', '云端对话已断开') }}</strong>
            </p>
            <p v-else>{{ ui('Local vision', '本地视觉') }} · {{ status.label }}</p>
            <label
              >{{ ui('What should it sound like?', '你想要什么样的声音？')
              }}<textarea v-model="brief" maxlength="2000" rows="3" />
            </label>
            <p v-if="span && picture && picture.duration_s > span">
              {{
                ui(
                  'Choose up to ' + span + ' seconds from this video.',
                  '每次可从此视频中选择最多 ' + span + ' 秒。',
                )
              }}
            </p>
            <div class="range">
              <label
                >{{ ui('Start (seconds)', '开始（秒）')
                }}<input type="number" v-model.number="start" min="0" step="any"
              /></label>
              <label
                >{{ ui('End (seconds)', '结束（秒）')
                }}<input type="number" v-model.number="end" :max="picture?.duration_s" step="any"
              /></label>
            </div>
          </template>
          <label v-if="status.effects?.length"
            >{{ ui('Sound effects model', '音效模型') }}
            <select v-model="effectsModel">
              <option value="">{{ ui('Auto', '自动') }}</option>
              <option v-for="item in status.effects" :key="item.id" :value="item.id">
                {{ item.name }}
              </option>
            </select>
          </label>
          <div class="permission" v-if="method === 'cloud' && selected && status.cloud">
            <p>
              {{
                ui(
                  'For this preview, ' +
                    selected.label +
                    ' receives up to ' +
                    status.cloud.max_frames +
                    ' sampled JPEG frames from the selected range, timestamps, your brief, editing instructions, visual observations and structured prompts. Audio, filenames and the video file stay local.',
                  '本次试听中，' +
                    selected.label +
                    ' 将收到所选区间内最多 ' +
                    status.cloud.max_frames +
                    ' 张 JPEG 采样帧、时间戳、你的描述、编辑指引、画面观察记录和结构化提示。音频、文件名和视频文件保留在本机。',
                )
              }}
            </p>
            <p>
              {{
                ui(
                  'Up to ' +
                    status.cloud.max_calls +
                    ' requests count toward your chat limits. Provider charges and retention rules apply. Requires a vision model with structured output. Check the timing and sounds before applying.',
                  '最多会占用 ' +
                    status.cloud.max_calls +
                    ' 次对话请求额度，适用服务商的计费和数据保留政策。需要支持结构化输出的视觉模型。请在应用前检查音效和时间点。',
                )
              }}
            </p>
            <label
              ><input type="checkbox" v-model="accepted" />
              {{ ui('Allow cloud analysis for this preview only', '仅允许本次试听使用云端分析') }}
            </label>
          </div>
          <p>
            {{
              ui(
                'Preview on new tracks. Your original soundtrack stays in place.',
                '在新音轨上试听，保留原始音轨。',
              )
            }}
          </p>
        </template>
        <p v-else-if="!error" role="status">{{ ui('Checking local vision…', '正在检查本地视觉…') }}</p>
        <p class="warn" v-if="error" role="alert">{{ error }}</p>
      </div>
      <div class="sh-foot">
        <button class="btn" :disabled="pending" @click="modal?.close()">
          {{ mode === 'share' ? ui('Close', '关闭') : ui('Cancel', '取消') }}
        </button>
        <template v-if="mode === 'import'">
          <button class="btn" :disabled="pending" @click="audio">
            {{ ui('Attach audio only', '仅附加音频') }}
          </button>
          <button class="btn primary" :disabled="pending || busy" @click="usePicture">
            {{ ui('Use video', '使用视频') }}
          </button>
        </template>
        <template v-else-if="mode === 'share'">
          <button
            class="btn"
            :class="{ primary: !access?.allow }"
            :disabled="pending || !access"
            @click="share(!access?.allow)"
          >
            {{ access?.allow ? ui('Revoke access', '撤销访问权限') : ui('Allow temporarily', '临时允许') }}
          </button>
        </template>
        <button v-else class="btn primary" :disabled="!valid" @click="preview">
          {{
            method === 'cloud'
              ? ui('Review cloud preview', '审核云端试听请求')
              : ui('Preview with AI Kakapo', '用 AI Kakapo 试听')
          }}
        </button>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.picture-buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.picture-buttons button {
  white-space: normal;
  min-width: 0;
}
.picture-dialog {
  font-size: 13px;
}
.sh-body p {
  margin: 0;
  color: var(--label2);
  line-height: 1.5;
  overflow-wrap: anywhere;
}
.sh-head p {
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
}
.sh-body label {
  display: grid;
  gap: 6px;
  font-weight: 500;
  min-width: 0;
}
.sh-body textarea,
.sh-body input:not([type='checkbox']),
.sh-body select {
  font: inherit;
  font-weight: 400;
  line-height: 1.45;
  color: inherit;
  resize: vertical;
  border: 1px solid var(--sep);
  border-radius: 7px;
  background: var(--win);
  padding: 7px;
  min-width: 0;
}
.permission {
  display: grid;
  gap: 8px;
  background: var(--sel);
  border-radius: 9px;
  padding: 10px;
  font-size: 12px;
}
.sh-body label.consent,
.permission label {
  grid-template-columns: auto 1fr;
  align-items: center;
  font-size: 13px;
}
.modes {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.modes button {
  flex: 1 0 auto;
}
.range {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.modes [aria-pressed='true'] {
  color: var(--accent-text);
  background: var(--sel);
}
.sh-foot {
  flex-wrap: wrap;
}
</style>

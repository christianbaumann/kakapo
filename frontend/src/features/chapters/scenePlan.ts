import { request } from '../assistant/protocol'

export interface SceneLine {
  id: string
  text: string
  role: string
}
export interface Cue {
  kind: 'music' | 'sfx'
  line_id: string
  through_line_id?: string
  placement?: 'before' | 'after'
  anchor: string
  prompt: string
  duration_s: number
  gain_db: number
  model?: string
}
export interface Plan {
  intent: string
  directions: { line_id: string; delivery: string; pause_before_s?: number }[]
  clear_lines?: string[]
  cues: Cue[]
}
export interface SavedScene {
  ids: string[]
  title: string
  brief: string
  skill_id: string
  skill_revision: string
  plan: Plan
  applied: boolean
  staged?: boolean
  direction?: { provider: string; model: string; role: 'scene' }
  directed?: boolean
}
export interface ChapterPlans {
  revision: string
  lines: SceneLine[]
  scenes: Record<string, SavedScene>
  limit: number
  models?: Record<Cue['kind'], { id: string; name: string }[]>
  undo?: string
}
interface Reviewers {
  agent: string
  listener: string | null
}
export interface Providers {
  review?: Reviewers
  speech: string | null
  lines: number
  layers: string[]
  notes?: number[]
}
interface MixCheck {
  measurement: { regions: number; cancellation_regions: number } | null
  missing: string | null
}
export interface ReviewedLine {
  line: number
  evidence: {
    listening: { delivery?: string; fit?: string; words?: string }
    issues: string[]
    checked: string[]
  }
}
export interface Preview {
  alternative?: Preview & { plan: Plan }
  plan?: Plan
  review?: Reviewers & {
    unavailable?: boolean
    summary?: string
    lines?: ReviewedLine[]
    retakes?: ReviewedLine[]
    mix?: MixCheck
    revised_mix?: MixCheck
  }
  token: string
  url: string
  start_s: number
  end_s: number
  cues: { start_s: number; timing: 'estimated' | 'aligned'; span_s?: number; under_db?: number }[]
}

export function chapterPlans(book: string, chapter: number) {
  const base = '/api/books/' + encodeURIComponent(book) + '/chapters/' + chapter + '/scenes'
  return {
    read: () => request<ChapterPlans>('', undefined, undefined, base),
    change: (action: 'plan' | 'save' | 'apply' | 'undo' | 'forget', body: object) =>
      request<ChapterPlans>('/' + action, body, undefined, base),
    check: (body: object) => request<Providers>('/check', body, undefined, base),
    render: (body: object) => request<Preview>('/preview', body, undefined, base),
    stop: () => request<{ stopped: boolean }>('/stop', {}, undefined, base),
  }
}

// Start at the selected line when possible. Starting another scene should skip earlier plans.
export function nextRange(view: ChapterPlans, preferred: number) {
  const taken = new Set(Object.values(view.scenes).flatMap((s) => s.ids))
  let index = view.lines.findIndex((l, i) => i >= preferred && !taken.has(l.id))
  if (index < 0) index = view.lines.findIndex((l) => !taken.has(l.id))
  if (index < 0) return { first: 1, last: 1 }
  const first = index + 1
  while (index < view.lines.length && index < first - 1 + view.limit && !taken.has(view.lines[index].id))
    index++
  return { first, last: index }
}

export function availableRange(view: ChapterPlans, first: number, last: number) {
  if (
    !Number.isInteger(first) ||
    !Number.isInteger(last) ||
    first < 1 ||
    last > view.lines.length ||
    first > last ||
    last - first >= view.limit
  )
    return []
  const taken = new Set(Object.values(view.scenes).flatMap((s) => s.ids))
  const lines = view.lines.slice(first - 1, last)
  return lines.some((line) => taken.has(line.id)) ? [] : lines
}

// Plans belong to consecutive stable IDs. Never silently replace a removed line with its neighbour.
export function sceneLines(view: ChapterPlans, ids: string[]) {
  const start = view.lines.findIndex((line) => line.id === ids[0])
  const selected = view.lines.slice(start, start + ids.length)
  return start >= 0 && ids.every((id, i) => selected[i]?.id === id) ? selected : []
}

export function uniqueAnchor(line: string, anchor: string) {
  const pos = line.indexOf(anchor)
  return !!anchor.trim() && pos >= 0 && line.indexOf(anchor, pos + 1) < 0
}

export function editPlan(plan: Plan) {
  return {
    ...plan,
    directions: plan.directions.map((d) => ({ ...d })),
    cues: plan.cues.map((cue) => ({ ...cue })),
    ...(plan.clear_lines && { clear_lines: [...plan.clear_lines] }),
  }
}

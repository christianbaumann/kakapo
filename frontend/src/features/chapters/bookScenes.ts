import { chapterPlans, type Cue, type ChapterPlans, type SavedScene, type Providers } from './scenePlan'

export interface Production {
  book: string
  chapters: number[]
  source: SavedScene
  brief: string
  size: number
  direct: boolean
  models: Partial<Record<Cue['kind'], string>>
}

interface Batch {
  n: number
  revision: string
  scenes: { key: string; scene: SavedScene; providers: Providers; first: number }[]
}

type Checkpoint = (chapter: number, first: number, rendering: boolean) => void

// A restart reads the project again. Never redirect an interrupted job to a new line
// at the same index, or silently include a different skill's drafts in this run.
export function sharedModel(source: SavedScene, kind: Cue['kind']) {
  const ids = new Set(source.plan.cues.filter((c) => c.kind === kind).map((c) => c.model))
  return ids.size === 1 ? [...ids][0] : undefined
}

export function uncovered(view: ChapterPlans, size: number) {
  if (!Number.isInteger(size) || size < 1 || size > view.limit) throw new Error('Invalid scene length.')
  const covered = new Set(Object.values(view.scenes).flatMap((s) => s.ids))
  const ranges: { first: number; last: number }[] = []
  for (let index = 0; index < view.lines.length;) {
    if (covered.has(view.lines[index].id)) {
      index++
      continue
    }
    const first = index + 1
    while (index < view.lines.length && index < first + size - 1 && !covered.has(view.lines[index].id))
      index++
    ranges.push({ first, last: index })
  }
  return ranges
}

export async function planChapters(run: Production, check: Checkpoint) {
  const batches: Batch[] = []
  const { skill_id, skill_revision, staged = false } = run.source
  for (const n of run.chapters) {
    const api = chapterPlans(run.book, n)
    check(n, 1, false)
    let view = await api.read()
    for (const { first, last } of uncovered(view, run.size)) {
      check(n, first, false)
      view = await api.change('plan', {
        first,
        last,
        revision: view.revision,
        skill_id,
        skill_revision,
        staged,
        brief: run.brief,
      })
    }
    const batch: Batch = { n, revision: view.revision, scenes: [] }
    for (const [index, line] of view.lines.entries()) {
      const key = line.id
      const scene = view.scenes[key]
      if (
        !scene ||
        scene.applied ||
        scene.skill_id !== skill_id ||
        scene.skill_revision !== skill_revision ||
        (scene.staged ?? false) !== staged ||
        scene.brief !== run.brief
      )
        continue
      check(n, index + 1, false)
      const providers = await api.check({
        key,
        revision: view.revision,
        direct: run.direct,
        models: run.models,
      })
      batch.scenes.push({ key, scene, providers, first: index + 1 })
    }
    batches.push(batch)
  }
  return batches
}

export async function produceChapters(run: Production, batches: Batch[], check: Checkpoint) {
  for (const batch of batches) {
    const api = chapterPlans(run.book, batch.n)
    let revision = batch.revision
    for (const { key, providers, first } of batch.scenes) {
      check(batch.n, first, true)
      const preview = await api.render({ key, revision, direct: run.direct, models: run.models, providers })
      check(batch.n, first, true)
      // A changed project or expired ticket aborts this run. Never retry an approval.
      const result = await api.change('apply', { revision, token: preview.token })
      revision = result.revision
    }
  }
}

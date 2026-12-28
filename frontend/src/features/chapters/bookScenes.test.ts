import { expect, it, vi } from 'vitest'
import { request } from '../assistant/protocol'
import { planChapters } from './bookScenes'
import type { SavedScene } from './scenePlan'

vi.mock('../assistant/protocol', () => ({ request: vi.fn() }))

it.each([true, false, undefined])('only resumes chapters matching planning mode %s', async (staged) => {
  const draft: SavedScene = {
    ids: ['a'],
    title: 'Story',
    skill_id: 'story',
    skill_revision: 'revision',
    brief: '',
    applied: false,
    plan: { intent: 'Stillness', directions: [], cues: [] },
  }
  const scenes = {
    a: draft, // Legacy plans were made in one pass.
    b: { ...draft, ids: ['b'], staged: false },
    c: { ...draft, ids: ['c'], staged: true },
  }
  const lines = Object.keys(scenes).map((id) => ({ id, text: 'Still.', role: 'reader' }))
  const api = vi.mocked(request)
  api.mockReset().mockResolvedValueOnce({ lines, scenes, revision: 'start', limit: 3 })
  api.mockResolvedValue({ speech: null, lines: 0, layers: [] })
  const source = { ...draft, applied: true, staged }
  const [batch] = await planChapters(
    { book: 'test', chapters: [2], size: 1, source, brief: '', direct: false, models: {} },
    () => {},
  )
  const ids = staged ? ['c'] : ['a', 'b']
  expect(batch.scenes.map((s) => s.key)).toEqual(ids)
  expect(api.mock.calls.map(([route]) => route)).toEqual(['', ...ids.map(() => '/check')])
})

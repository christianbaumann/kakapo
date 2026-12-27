import { expect, it } from 'vitest'
import {
  availableRange,
  editPlan,
  nextRange,
  sceneLines,
  uniqueAnchor,
  type ChapterPlans,
  type Plan,
} from './scenePlan'

const plan: Plan = {
  intent: 'Keep still.',
  directions: [{ line_id: '3', delivery: '', pause_before_s: 0 }],
  cues: [
    {
      line_id: '3',
      kind: 'music',
      anchor: 'today',
      prompt: 'quiet',
      duration_s: 1,
      gain_db: -20,
      model: 'local.custom',
    },
  ],
  clear_lines: ['4'],
}
const view: ChapterPlans = {
  revision: 'abc',
  limit: 3,
  lines: Array.from('12345678', (id) => ({ id, role: 'narrator', text: 'Today' })),
  scenes: {
    '3': {
      plan,
      ids: ['3', '4'],
      title: 'Story',
      skill_id: 'skill',
      skill_revision: 'revision',
      brief: '',
      applied: true,
    },
  },
}

it('suggests consecutive unplanned lines from the selection and enforces the server limit', () => {
  expect(nextRange(view, 0)).toEqual({ first: 1, last: 2 })
  expect(nextRange(view, 2)).toEqual({ first: 5, last: 7 })
  expect(availableRange(view, 5, 7).map((l) => l.id)).toEqual(['5', '6', '7'])
  for (const [first, last] of [
    [1, 3],
    [3, 4],
    [0, 1],
    [1, 1.5],
    [5, 8],
    [7, 9],
    [3, 1],
  ])
    expect(availableRange(view, first, last)).toEqual([])
  expect(sceneLines(view, ['3', '4'])).toHaveLength(2)
  expect(sceneLines(view, ['2', '4'])).toEqual([])
  expect(sceneLines(view, ['removed'])).toEqual([])
})
it('keeps local edits separate from the saved plan including zero pauses and optional fields', () => {
  const copy = editPlan(plan)
  expect(copy).toEqual(plan)
  copy.cues[0].model = 'alternate'
  copy.directions[0].pause_before_s = 1
  copy.clear_lines?.push('3')
  expect(plan.cues[0].model).toBe('local.custom')
  expect(plan.directions[0].pause_before_s).toBe(0)
  expect(plan.clear_lines).toEqual(['4'])
  expect(editPlan({ intent: 'quiet', directions: [], cues: [] })).not.toHaveProperty('clear_lines')
})
it('only accepts unique literal anchors, including overlapping matches', () => {
  expect(uniqueAnchor('aaa', 'aa')).toBe(false)
  expect(uniqueAnchor('哈哈哈', '哈哈')).toBe(false)
  expect(uniqueAnchor('My bell, your bell.', 'bell')).toBe(false)
  expect(uniqueAnchor('My bell, your bell.', 'your bell')).toBe(true)
})

import { expect, test } from '@playwright/test'
import { script, resetModel } from './scriptedModel'
import type { ChapterPlans } from '../src/features/chapters/scenePlan'

test.afterEach(({ request }) => resetModel(request))

test('a reviewed scene can seed other chapters, then resume without duplicating them', async ({
  page,
  request,
}) => {
  const upload = await request.post('/api/books', {
    multipart: {
      file: {
        name: 'scene-queue.md',
        mimeType: 'text/markdown',
        buffer: Buffer.from('# One\n\nIn the hall.\n\n# Two\n\nAt dusk.\n'),
      },
    },
  })
  await expect(upload).toBeOK()
  const bid = (await upload.json()).id
  const book = '/api/books/' + bid
  const path = (n: number) => book + '/chapters/' + n
  const get = async (n: number): Promise<ChapterPlans> => (await request.get(path(n) + '/scenes')).json()
  try {
    for (const n of [1, 2]) {
      const lines = ['In the hall.', 'I left the room.'].map((text, i) => ({
        text,
        voice: 'NARRATOR',
        req: { text, voice: 'NARRATOR' },
        res: { path: 'book-scenes-' + i + '.wav', dur: 3 + i },
      }))
      await expect(await request.put(path(n) + '/lines', { data: { lines } })).toBeOK()
    }
    const first = await get(1)
    const second = await get(2)
    await script(
      request,
      [],
      [first, second].flatMap((v, index) => [
        {
          field: 'intent',
          answer: { intent: 'Leave a pause.', include_music: false, new_setting_lines: [] },
        },
        {
          field: 'directions',
          answer: { directions: [{ line_id: v.lines[1].id, delivery: '', pause_before_s: 1 }] },
        },
        {
          field: 'backgrounds',
          answer: { backgrounds: [] },
        },
        {
          field: 'cues',
          answer: {
            cues: index
              ? []
              : [
                  {
                    kind: 'sfx',
                    line_id: v.lines[0].id,
                    anchor: 'hall',
                    prompt: 'Distant footsteps',
                    duration_s: 1,
                    gain_db: -10,
                  },
                ],
          },
        },
        // The mixer keeps the scene quiet. A chapter without cues skips this request.
        ...(index ? [] : [{ field: 'keep', answer: { keep: [] } }]),
      ]),
    )
    await page.goto('/')
    await page.locator('[data-bid="' + bid + '"]').click()
    await expect(page.locator('#ln1 .txt')).toContainText('I left the room.')
    const click = async (name: string) => page.getByRole('button', { name, exact: true }).click()
    await click('Scene plan')
    await expect(page.getByLabel('Plan in stages')).toBeChecked()
    await click('Create plan')
    await expect(page.getByText('Planned in stages', { exact: false })).toBeVisible()
    await click('Check models')
    await click('Render preview')
    await click('Listen to scene')
    await click('Apply scene')
    await click('Continue with chapters')
    const d = page.getByRole('dialog', { name: 'Produce chapters' })
    await d.locator('.chapters input').nth(1).check()
    await click('Plan and check models')
    await expect(d).toContainText('Leave a pause.')
    expect((await get(2)).scenes[second.lines[0].id]).toMatchObject({ applied: false, staged: true })
    await click('Approve and produce')
    await expect(d).toContainText('The approved scenes are on the chapter timelines.')
    const final = await get(2)
    expect(final.scenes[second.lines[0].id].applied).toBe(true)
    await d.getByRole('button', { name: 'Close' }).click()
    await click('Scene plan')
    await click('Continue with chapters')
    await d.locator('.chapters input').nth(1).check()
    await click('Plan and check models')
    await expect(d).toContainText('version and brief · 0')
    expect((await get(2)).revision).toBe(final.revision)
  } finally {
    await request.delete(book)
  }
})

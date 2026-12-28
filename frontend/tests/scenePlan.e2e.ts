import { expect, test } from '@playwright/test'
import { script, resetModel } from './scriptedModel'
import type { ChapterPlans } from '../src/features/chapters/scenePlan'

test.afterEach(({ request }) => resetModel(request))

for (const own of [false, true]) {
  test(
    'plan, review and approve a saved scene · ' + (own ? 'My Chapters' : 'book'),
    async ({ page, request }) => {
      const root = '/api/books'
      const bookId = own
        ? '000000000000'
        : (
            await (
              await request.post(root, {
                multipart: {
                  file: {
                    name: 'studio-scenes.md',
                    mimeType: 'text/markdown',
                    buffer: Buffer.from('# A visit\n\nThe train slowed.\n'),
                  },
                },
              })
            ).json()
          ).id
      const book = root + '/' + bookId
      const n = own ? (await (await request.post(book + '/chapters')).json()).added : 1
      const chapter = book + '/chapters/' + n
      const lines = ['The train slowed.', 'Is that you?', 'She waited.'].map((text, i) => ({
        text,
        voice: 'NARRATOR',
        req: { text, voice: 'NARRATOR' },
        res: { path: 'scene-plan-' + i + '.wav', dur: 3 + i },
      }))
      try {
        await expect(
          await request.put(chapter + '/lines', { data: { text: 'The train slowed.', lines } }),
        ).toBeOK()
        const get = async (): Promise<ChapterPlans> => {
          const res = await request.get(chapter + '/scenes')
          await expect(res).toBeOK()
          return res.json()
        }
        const view = await get()
        const id = view.lines[1].id
        await script(
          request,
          [],
          [
            {
              field: 'intent',
              answer: {
                intent: 'Make the reply tentative.',
                directions: [{ line_id: id, delivery: 'soft' }],
                cues: [],
              },
            },
          ],
        )
        // Only the local model list is supplied by the test. Every save and preview uses Studio.
        await page.route('**' + chapter + '/scenes', async (route) => {
          const response = await route.fetch()
          await route.fulfill({
            response,
            json: {
              ...(await response.json()),
              models: {
                music: [],
                sfx: [{ id: 'example.sounds', name: 'My local sounds' }],
              },
            },
          })
        })
        await page.goto('/')
        await page.locator(own ? '.ownrow[data-n="' + n + '"]' : '[data-bid="' + bookId + '"]').click()
        await expect(page.locator('#ln1 .txt')).toContainText('Is that you?')
        const launch = page.getByRole('button', { name: 'Scene plan', exact: true })
        await launch.click()
        const d = page.getByRole('dialog', { name: 'Scene plan' })
        const button = (name: string) => d.getByRole('button', { name, exact: true })
        const stages = d.getByLabel('Plan in stages')
        await expect(stages).toBeChecked()
        await stages.uncheck()
        await d.getByLabel('From line').fill('2')
        await d.getByLabel('Through line').fill('3')
        const brief = own ? 'Pause before the reply.' : ''
        const input = d.getByLabel('Your brief (optional)')
        await expect(input).toHaveValue('')
        if (brief) await input.fill(brief)
        const planned = page.waitForResponse('**/scenes/plan')
        await button('Create plan').click()
        expect((await planned).ok(), await (await planned).text()).toBe(true)
        await expect(d.getByLabel('Scene intent')).toHaveValue('Make the reply tentative.')
        await d.getByText(/Voice direction · /).click()
        await d.getByLabel('Pause before (s)').first().fill('0.6')
        await d.getByLabel('Keep new music and effects off this line').last().check()
        await button('Add cue').click()
        const model = d.getByLabel('Cue model')
        await model.selectOption('example.sounds')
        const length = d.getByLabel('Sound length')
        const placement = d.getByLabel('Play effect')
        await placement.selectOption('before')
        await expect(d.getByLabel('Related words')).toHaveValue(view.lines[1].text)
        await length.selectOption(id)
        await expect(placement).toHaveCount(0)
        await expect(d.getByLabel('Source seconds')).toBeVisible()
        await d.getByLabel('Sound type').selectOption('music')
        await expect(length).toHaveCount(0)
        await expect(model).toHaveValue('')
        await d.getByLabel('Sound type').selectOption('sfx')
        await expect(length).toHaveValue('')
        await expect(placement).toHaveValue('anchor')
        await length.selectOption(id)
        await model.selectOption('example.sounds')
        await model.selectOption('')
        await d.getByLabel('Start at these words').fill('Is that')
        await d.getByLabel('Describe the sound').fill('A distant bell')
        const saving = page.waitForResponse('**/scenes/save')
        await button('Save changes').click()
        expect((await saving).ok(), await (await saving).text()).toBe(true)
        const scene = (await get()).scenes[id]
        expect(scene.brief).toBe(brief)
        expect(scene.staged).toBe(false)
        expect(scene.plan.cues[0]).not.toHaveProperty('placement')
        expect(scene.plan.cues[0].through_line_id).toBe(id)
        expect(scene.plan.cues[0].anchor).toEqual('Is that')
        expect(scene.plan.cues[0]).not.toHaveProperty('model')
        expect(scene.plan.directions[0].pause_before_s).toBe(0.6)
        expect(scene.plan.clear_lines).toEqual([view.lines[2].id])
        await button('Close').click()
        await launch.click()
        await d.getByLabel('Saved scenes').selectOption(id)
        await expect(length).toHaveValue(id)
        await length.selectOption('')
        await placement.selectOption('after')
        const resaving = page.waitForResponse('**/scenes/save')
        await button('Save changes').click()
        expect((await resaving).ok()).toBe(true)
        expect((await get()).scenes[id].plan.cues[0]).toMatchObject({
          placement: 'after',
          anchor: 'Is that',
        })
        await button('Remove cue').click()
        await button('Save changes').click()
        if (own) {
          await script(
            request,
            [],
            [
              {
                field: 'summary',
                answer: {
                  summary: 'Give the reply time to land.',
                  performances: [],
                  levels: [],
                  pauses: [{ line_id: id, pause_before_s: 1.35 }],
                },
              },
            ],
          )
          await d.getByLabel('Review and refine the preview').check()
        }
        await button('Check models').click()
        await expect(d).toContainText('Keep existing speech')
        const rendering = page.waitForResponse('**/scenes/preview')
        await button('Render preview').click()
        const response = await rendering
        expect(response.ok(), await response.text()).toBe(true)
        const { start_s } = await response.json()
        expect(start_s).toBeGreaterThan(0)
        await expect(button('Apply scene')).toBeDisabled()
        await button('Listen to scene').click()
        await expect(button('Apply scene')).toBeEnabled()
        if (own) {
          await expect(d).toContainText('Give the reply time to land.')
          await button('Revision').click()
          await expect(button('Apply revision')).toBeDisabled()
          await button('First preview').click()
          await expect(button('Apply scene')).toBeDisabled()
          await button('Revision').click()
          await button('Listen to scene').click()
          await button('Apply revision').click()
        } else await button('Apply scene').click()
        await expect(button('Undo apply')).toBeVisible()
        const applied = (await get()).scenes[id]
        expect(applied.applied).toBe(true)
        expect(applied.plan.directions[0].pause_before_s).toBe(own ? 1.35 : 0.6)
        await expect(button('Remove plan')).toHaveCount(0)
        await button('Undo apply').click()
        await expect(button('Check models')).toBeVisible()
        expect((await get()).scenes[id].applied).toBe(false)
        await button('Remove plan').click()
        await button('Remove plan').click()
        await expect(button('Create plan')).toBeVisible()
        expect((await get()).scenes).toEqual({})
        await button('Close').click()
      } finally {
        await request.delete(own ? chapter : book)
      }
    },
  )
}

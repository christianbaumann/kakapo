import { expect, test } from '@playwright/test'
import { readFile } from 'node:fs/promises'
import type { Skill } from '../src/api/skills'

test('review a local copy, share it and select the exact skill in one chat', async ({ page, request }) => {
  const panel = page.locator('#assistant-panel')
  const input = panel.getByLabel('Message AI Kakapo')
  const dialog = page.getByRole('dialog', { name: 'Skills', exact: true })
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  const text =
    '\ufeff---\nname: podcast-cleanup\ndescription: My take on editing\n---\n\nKeep breaths. <img src="private.png">\n'.replaceAll(
      '\n',
      '\r\n',
    )
  const file = { name: 'cleanup.md', mimeType: 'text/markdown', buffer: Buffer.from(text) }
  const sent: Record<string, unknown>[] = []
  await page.route('**/api/assistant', (r) => {
    sent.push(r.request().postDataJSON())
    return r.fulfill({
      json: { title: 'OK', detail: 'Ready.', turn: 'plan1', used: 'rules', scope: 'Studio' },
    })
  })
  await page.goto('/')
  await expect(page.locator('#cast .vopen').first()).toBeAttached()
  await page.locator('.assistant-trigger:visible').click()
  await button('Skills').click()
  await expect(dialog).toBeVisible()
  await dialog.locator('input[type=file]').setInputFiles(file)
  await expect(dialog.locator('pre')).toContainText('Keep breaths.')
  await expect(dialog.locator('pre img')).toHaveCount(0)
  await expect(button('Use in chat')).toHaveCount(0)
  await button('Enable skill').click()
  await expect(button('Use in chat')).toBeEnabled()
  const library: Skill[] = (await (await request.get('/api/skills')).json()).skills
  const skill = library.find((s) => s.source === 'user' && s.markdown === text)!
  expect(skill.enabled).toBe(true)
  const save = page.waitForEvent('download')
  await button('Export .md').click()
  const download = await save
  expect(download.suggestedFilename()).toEqual('podcast-cleanup.md')
  expect(await readFile(await download.path(), 'utf8')).toEqual(text)
  await button('Use in chat').click()
  await expect(panel.locator('.skill-chip')).toContainText('My skills')
  await input.fill('Keep the first take')
  await input.press('Enter')
  await expect.poll(() => sent.length).toBe(1)
  expect(sent[0]).toMatchObject({
    skill_id: skill.id,
    skill_revision: skill.revision,
    message: 'Keep the first take',
  })
  expect(JSON.stringify(sent[0])).not.toContain('Keep breaths.')
  await button('New chat').click()
  await expect(panel.locator('.skill-chip')).toHaveCount(0)
  await input.fill('/podcast-cleanup Keep the answer')
  await input.press('Enter')
  await expect(dialog.locator('.skill-list button')).toHaveCount(2)
  await dialog.getByRole('button', { name: /My skills/ }).click()
  await button('Use in chat').click()
  await expect(input).toHaveValue('Keep the answer')
  await button('Dismiss skill').click()
  await input.press('Enter')
  await expect.poll(() => sent.length).toBe(2)
  expect(sent[1]).not.toHaveProperty('skill_id')
  await button('Skills').click()
  await dialog.getByRole('button', { name: /My skills/ }).click()
  await button('Disable').click()
  await expect(button('Enable skill')).toBeEnabled()
  await button('Remove').click()
  await button('Remove skill').click()
  await expect(dialog.getByRole('button', { name: /My skills/ })).toHaveCount(0)
})

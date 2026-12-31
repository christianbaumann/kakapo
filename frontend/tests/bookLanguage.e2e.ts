import { expect, test } from '@playwright/test'

const german = 'Kapitel 1\n\nIch habe die ganze Nacht nicht geschlafen, und jetzt bin ich sehr müde.\n'

test('a German book shows its detected language and takes another one', async ({ page, request }) => {
  await page.goto('/')
  await page.locator('#book-file').setInputFiles({
    name: 'Nacht.txt',
    mimeType: 'text/plain',
    buffer: Buffer.from(german),
  })
  const saved = page.waitForResponse(
    (r) => r.url().includes('/api/books?') && r.url().includes('expected='),
  )
  await page.locator('#bk-import-go').click()
  const base = '/api/books/' + (await (await saved).json()).id
  try {
    const language = page.locator('#bk-lang')
    await expect(language.locator('option:checked')).toHaveText('Automatic (German)')
    await language.selectOption('en')
    await expect.poll(async () => (await (await request.get(base)).json()).lang_set).toBe('en')
    await language.selectOption('')
    await expect.poll(async () => (await (await request.get(base)).json()).lang_set).toBeUndefined()
  } finally {
    await request.delete(base)
  }
})

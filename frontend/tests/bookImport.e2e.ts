import { expect, test } from '@playwright/test'

test('preview is read only, and the same file reopens the saved chapters', async ({ page, request }) => {
  const file = {
    name: 'Islands.md',
    mimeType: 'text/markdown',
    buffer: Buffer.from('# Shore\n\nA gull called.\n\nA second gull answered.\n\n# Tide\n\nThe tide rose.'),
  }
  await page.goto('/')
  const upload = () => page.locator('#book-file').setInputFiles(file)
  const review = page.locator('#bookimport')
  const list = review.locator('#bk-import-list input')
  const go = review.locator('#bk-import-go')
  await upload()
  await expect(list).toHaveCount(2)
  await review.locator('#bk-import-cancel').click()
  const afterCancel = await (await request.get('/api/books')).json()
  expect(afterCancel.books.some((b: { title: string }) => b.title === 'Islands')).toBe(false)
  await upload()
  await expect(list).toHaveCount(2)
  await list.last().uncheck()
  await review.locator('#bk-keep-notes').check()
  await expect(go).toBeEnabled()
  await expect(list.last()).not.toBeChecked()
  const saved = page.waitForResponse(
    (r) => r.url().includes('/api/books?') && r.url().includes('expected='),
  )
  await go.click()
  const book = await (await saved).json()
  expect(book.import.notes).toBe('keep')
  expect(book.chapters.map((c: { include: boolean }) => c.include)).toEqual([true, false])
  const base = '/api/books/' + book.id
  try {
    const policy = page.locator('#bk-policy')
    await expect(policy).toHaveValue('open')
    const choices = { casting_options: { policy: 'bands' }, script_options: { narrators: ['Conteur'] } }
    const changed = await request.patch(base, { data: choices })
    expect(await changed.json()).toMatchObject(choices)
    const unknown = await request.patch(base, { data: { script_options: { unsupported: true } } })
    expect(unknown.status()).toBe(400)
    const narrator = page.locator('#bk-narrator')
    await expect(narrator).toHaveValue('')
    const patched = page.waitForResponse((r) => r.url().endsWith(base) && r.request().method() === 'PATCH')
    await narrator.selectOption('阿明')
    expect((await (await patched).json()).narrator).toBe('阿明')
    expect((await (await request.get('/api/info')).json()).narrator).not.toBe('阿明')
    await page.locator('#bk-divide').click()
    const paragraphs = page.locator('#bk-paragraph')
    await expect(paragraphs.locator('option')).toHaveCount(1)
    await paragraphs.selectOption({ index: 0 })
    await page.locator('#bk-new-title').fill('The answer')
    await page.locator('#bk-divide-go').click()
    await expect(page.locator('#bk-list .bkrow')).toHaveCount(3)
    await page.locator('#bk-done').click()
    await upload()
    await expect(go).toHaveText('Open saved book')
    await go.click()
    await expect(page.locator('#bk-list .bk-ct').nth(1)).toHaveValue('The answer')
    await expect(narrator).toHaveValue('阿明')
    await expect(policy).toHaveValue('bands')
    await narrator.selectOption('')
    await expect.poll(async () => (await (await request.get(base)).json()).narrator).toBe('')
  } finally {
    await request.delete(base)
  }
})

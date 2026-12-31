import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

async function book(request: APIRequestContext, name: string, text: string) {
  const uploaded = await request.post('/api/books', {
    multipart: { file: { name, mimeType: 'text/markdown', buffer: Buffer.from(text) } },
  })
  await expect(uploaded).toBeOK()
  return '/api/books/' + (await uploaded.json()).id
}
// This computer may have a chat model of its own: the test says whether there is a Director.
async function director(page: Page, base: string, ready: () => boolean) {
  await page.route(new RegExp(base + '/chapters/\\d+$'), async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), director: ready() } })
  })
}
const open = (page: Page, base: string) =>
  page.locator('[data-bid="' + base.split('/').pop() + '"]').click()

test('a prose chapter is read with one voice, chosen beside setting up a Director', async ({
  page,
  request,
}) => {
  const base = await book(
    request,
    'Low water.md',
    '# Slack tide\n\nThe boats lay on the mud.\n\n“Will it turn?” Ines asked.\n\n# Flood\n\nIt turned.\n',
  )
  let ready = false
  await director(page, base, () => ready)
  try {
    await page.goto('/')
    await open(page, base)
    const banner = page.locator('#bh-banner')
    const read = banner.getByRole('button', { name: 'Read with One Voice…' })
    await expect(banner).toContainText('need a Director')
    await expect(read).toHaveClass(/primary/)

    await banner.getByRole('button', { name: 'Set Up a Director…' }).click()
    await expect(page.locator('#setupsheet')).toHaveAttribute('data-section', 'ai')
    await expect(page.locator('#llm-model')).toBeFocused()
    ready = true
    await page.keyboard.press('Escape')
    await expect(banner.getByRole('button', { name: 'Set Up a Director…' })).toHaveCount(0)
    await expect(banner.getByRole('button', { name: 'Split into Lines' })).toHaveClass(/primary/)

    // A cast job that cannot find a model stops. It never turns into the other reading.
    await banner.getByRole('button', { name: 'Split into Lines' }).click()
    await expect(banner).toContainText('Splitting stopped')
    await expect(page.locator('#ln0')).toHaveCount(0)

    await read.click()
    const sheet = page.locator('#onevoice')
    await expect(sheet.locator('#ov-text')).toContainText('The boats lay on the mud.')
    await expect(sheet.locator('#ov-text')).toContainText('Will it turn?')
    await sheet.locator('#ov-voice').selectOption('阿明')
    await expect(sheet.locator('#ov-preview')).toBeEnabled()
    const heard = page.waitForRequest((r) => r.url().endsWith('/api/tts'))
    await sheet.locator('#ov-preview').click()
    expect((await heard).postDataJSON()).toMatchObject({ voice: '阿明' })
    await expect(sheet.locator('#ov-preview')).toHaveText('Stop')
    const untouched = await (await request.get(base + '/chapters/1')).json()
    expect(untouched.lines).toEqual([])

    const job = page.waitForRequest((r) => r.url().endsWith('/api/books/run'))
    await sheet.getByRole('button', { name: 'Generate Chapter' }).click()
    expect((await job).postDataJSON()).toMatchObject({
      chapters: [1],
      steps: ['split', 'generate', 'export'],
      reading: 'one_voice',
      narrator: '阿明',
    })
    await expect(sheet).not.toBeVisible()
    await expect(page.locator('#ln0')).toBeVisible()
    await expect
      .poll(async () => (await (await request.get(base + '/chapters/1')).json()).progress.state)
      .toBe('done')
    const made = await (await request.get(base + '/chapters/1')).json()
    expect(made.method).toBe('one_voice')
    expect(new Set(made.lines.map((x: { voice: string }) => x.voice))).toEqual(new Set(['阿明']))
    await expect(page.locator('#ln0 [data-act=play]').first()).toBeVisible()
  } finally {
    await request.post('/api/books/job/pause?stop=true')
    await request.delete(base)
  }
})

test('the chapter chooser reads the rest with one voice and leaves cast chapters out', async ({
  page,
  request,
}) => {
  const base = await book(
    request,
    'Three rooms.md',
    '# Hall\n\nIt was cold.\n\n# Stairs\n\nThey creaked.\n\n# Attic\n\nDust fell.\n',
  )
  await director(page, base, () => false)
  await page.route('**/api/books/run', (route) => route.fulfill({ json: { state: 'idle' } }))
  try {
    await expect(
      await request.put(base + '/chapters/2/lines', {
        data: { lines: [{ voice: '阿明', label: 'Sam', text: 'They creaked.' }] },
      }),
    ).toBeOK()
    await page.goto('/')
    await open(page, base)
    await page.locator('#bh-banner').getByRole('button', { name: 'Remaining Chapters…' }).click()
    const sheet = page.locator('#pksheet')
    const cast = sheet.locator('#pk-list input').nth(1)
    await expect(sheet.locator('#pk-reading')).toHaveValue('cast')
    await expect(sheet.locator('#pk-director')).toBeVisible()
    await expect(sheet.locator('#pk-list input:checked')).toHaveCount(3)

    await sheet.locator('#pk-reading').selectOption('one_voice')
    await expect(sheet.locator('#pk-director')).toBeHidden()
    await expect(cast).toBeDisabled()
    await sheet.locator('#pk-all').click()
    await expect(sheet.locator('#pk-list input:checked')).toHaveCount(2)
    await expect(sheet.locator('#pk-est')).toContainText('It should take about')
    await sheet.locator('#pk-reading').selectOption('cast')
    await expect(cast).toBeChecked()
    await sheet.locator('#pk-reading').selectOption('one_voice')

    const job = page.waitForRequest((r) => r.url().endsWith('/api/books/run'))
    await sheet.getByRole('button', { name: 'Generate 2 Chapters' }).click()
    expect((await job).postDataJSON()).toMatchObject({
      chapters: [1, 3],
      steps: ['split', 'generate', 'export'],
      reading: 'one_voice',
      narrator: 'NARRATOR',
    })
  } finally {
    await request.delete(base)
  }
})

// The studio's own answer, with what the test says of its voices.
const studio = (page: Page, change: (info: Record<string, any>) => object) =>
  page.route('**/api/info', async (route) => {
    const response = await route.fetch()
    const info = await response.json()
    await route.fulfill({ response, json: { ...info, ...change(info) } })
  })

test('a book in an empty voice bank offers a way to get a voice', async ({ page, request }) => {
  const base = await book(request, 'Empty room.md', '# Alone\n\nNobody spoke.\n')
  let runs = 0
  await page.route('**/api/books/run', async (route) => {
    runs++
    await route.abort()
  })
  await director(page, base, () => true)
  await studio(page, () => ({ voices: [], narrator: null, starter: {} }))
  try {
    await page.goto('/')
    await open(page, base)
    const banner = page.locator('#bh-banner')
    await expect(banner).toContainText('no voices yet')
    await expect(banner.getByRole('button', { name: 'Split into Lines' })).toHaveCount(0)
    await expect(banner.getByRole('button', { name: 'Read with One Voice…' })).toHaveCount(0)
    await banner.getByRole('button', { name: 'Add a Voice…' }).click()
    await page.locator('dialog[open]').getByRole('button', { name: 'Record a Voice…' }).click()
    await expect(page.locator('#addsheet')).toBeVisible()
    expect(runs).toBe(0)
  } finally {
    await request.delete(base)
  }
})

test('a model with one voice of its own reads a book from an empty bank', async ({ page, request }) => {
  const base = await book(request, 'One reader.md', '# Dawn\n\nThe kettle sang.\n')
  const voice = 'acme.single'
  await director(page, base, () => false)
  await studio(page, (info) => ({
    voices: [],
    narrator: null,
    facts: { ...info.facts, fixed_voice: voice, name: 'Acme Single' },
  }))
  await page.route('**/one-voice?*', (route) =>
    route.fulfill({
      json: { narrator: voice, lines: 1, passage: [{ text: 'The kettle sang.', voice }] },
    }),
  )
  await page.route('**/api/books/run', (route) => route.fulfill({ json: { state: 'idle' } }))
  try {
    await page.goto('/')
    await open(page, base)
    await page.locator('#bh-banner').getByRole('button', { name: 'Read with One Voice…' }).click()
    const sheet = page.locator('#onevoice')
    await expect(sheet.locator('#ov-voice option')).toHaveText(['Acme Single'])
    await expect(sheet.locator('#ov-text')).toHaveText('The kettle sang.')
    const job = page.waitForRequest((r) => r.url().endsWith('/api/books/run'))
    await sheet.getByRole('button', { name: 'Generate Chapter' }).click()
    expect((await job).postDataJSON()).toMatchObject({ reading: 'one_voice', narrator: voice })
  } finally {
    await request.delete(base)
  }
})

import { test, expect } from '@playwright/test'
import { createHash } from 'node:crypto'

test('one catalog, no background downloads and a disabled copy after review', async ({ page, request }) => {
  const markdown =
    '---\nname: tape-trim\ndescription: Review the spoken intro.\n---\nAsk about the intro first. <img src="example">\n'
  const sha256 = createHash('sha256').update(markdown).digest('hex')
  const item = {
    id: 'acme.tape-trim',
    name: 'tape-trim',
    version: '1.0.0',
    description: 'Review the spoken intro.',
    sha256,
    repository: 'https://github.com/acme/tools',
    code_licence: 'MIT',
  }
  const library = async () =>
    (await (await request.get('/api/skills')).json()).skills as {
      id: string
      revision: string
      enabled: boolean
    }[]
  const bundled = (await library()).find((s) => s.id.startsWith('studio:'))!
  let visits = 0
  await page.route('**/api/plugins/marketplace', (r) => {
    visits++
    return r.fulfill({
      json: {
        skills: [item, { ...item, id: 'acme.bundled', name: 'Included', sha256: bundled.revision }],
        plugins: [
          {
            ...item,
            id: 'acme.worker',
            kind: 'worker',
            name: 'Tape worker',
            operations: ['speak/1'],
            backends: ['cpu'],
          },
        ],
      },
    })
  })
  await page.route('**/api/skills/preview', (r) => {
    expect(r.request().postDataJSON()).toEqual({ id: item.id, sha256 })
    return r.fulfill({ json: { listing: item, markdown, warnings: [] } })
  })
  await page.route('**/api/plugins/add/link', (r) => {
    expect(r.request().postDataJSON()).toEqual({ id: 'acme.worker', sha256 })
    return r.fulfill({
      json: {
        name: 'Tape worker',
        id: 'acme.worker',
        version: '1.0.0',
        ok: true,
        token: 'preview-only',
        operations: ['speak/1'],
        sha256,
        source_url: 'https://example.org/tape.zip',
      },
    })
  })
  await page.route('**/api/plugins/add/preview-only', (r) => r.fulfill({ json: { cancelled: true } }))
  const button = (name: string) => page.getByRole('button', { name, exact: true })
  await page.goto('/')
  await button('Settings').click()
  await button('Skills & plugins').click()
  const screen = page.locator('#setupsheet .extensions')
  // Playwright can still click the exposed sliver of an overflow-clipped button.
  const checkControls = async () => {
    const clipped = await screen.locator('button, input').evaluateAll((controls) =>
      controls
        .filter((control) => {
          const box = control.getBoundingClientRect()
          const row = control.parentElement!.getBoundingClientRect()
          return box.height < 24 || box.top < row.top - 1 || box.bottom > row.bottom + 1
        })
        .map((control) => control.textContent || control.getAttribute('aria-label')),
    )
    expect(clipped).toEqual([])
  }
  await expect(screen.getByText('Cinematic storytelling', { exact: true })).toBeVisible()
  await expect(screen.getByText(/speak\/1/).first()).toBeVisible()
  await checkControls()
  await page.setViewportSize({ width: 620, height: 660 })
  await checkControls()
  await page.setViewportSize({ width: 1320, height: 850 })
  expect(visits).toBe(0)
  await button('Community').click()
  await expect(button('In library')).toHaveCount(1)
  await button('Review plugin').click()
  await expect(page.locator('#papreview')).toContainText('https://example.org/tape.zip')
  await page.locator('#pacancel').click()
  await screen.getByRole('searchbox').fill('tape-trim')
  await expect(button('Review plugin')).toHaveCount(0)
  await button('Review skill').click()
  await expect(screen.locator('pre')).toContainText('Ask about the intro first.')
  await checkControls()
  await expect(screen.locator('pre img')).toHaveCount(0)
  expect((await library()).some((s) => s.revision === sha256)).toBe(false)
  try {
    await button('Import skill').click()
    await expect(button('Enable skill')).toBeVisible()
    expect((await library()).find((s) => s.revision === sha256)?.enabled).toBe(false)
    await button('Enable skill').click()
    await expect(button('Disable')).toBeVisible()
    await expect(button('Use in chat')).toHaveCount(0)
    await page.keyboard.press('Escape')
    await expect(button('In library')).toHaveCount(1)
    expect(visits).toBe(1)
  } finally {
    const item = (await library()).find((s) => s.revision === sha256)
    if (item)
      await request.post('/api/skills', {
        data: { action: 'remove', id: item.id, revision: item.revision },
      })
  }
})

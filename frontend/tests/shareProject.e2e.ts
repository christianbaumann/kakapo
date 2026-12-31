import { expect, test, type Page } from '@playwright/test'
import { readFile } from 'node:fs/promises'

const hosted = 'https://example.org/audio/Street%20scene.vsproj'
const landing = 'https://xiaozealer.github.io/kakapo/open/#url=' + encodeURIComponent(hosted)

async function share(page: Page) {
  await page.goto('/')
  await page.locator('#projlist').getByText('Take removal', { exact: true }).click()
  await page.getByRole('button', { name: 'Share project', exact: true }).click()
  await expect(page.locator('#pjshare-counts')).toContainText('1 take')
}

test('share exports just the active take by default and keeps the full backup default', async ({
  page,
}) => {
  await share(page)
  const count = page.locator('#pjshare-counts')
  const all = page.locator('#pjshare-all')
  await expect(page.locator('#pjshare-media')).toContainText('1 file')
  await expect(page.locator('#pjshare-sheet')).toContainText('full recordings')
  await all.check()
  await expect(count).toContainText('2 takes')
  await expect(page.locator('#pjshare-media')).toContainText('2 files')
  await all.uncheck()
  await expect(count).toContainText('1 take')
  const download = page.waitForEvent('download')
  await page.locator('#pjshare-save').click()
  const file = await download
  expect(file.url()).toMatch(/archive\?takes=chosen&expected=[0-9a-f]{64}$/)
  expect(file.suggestedFilename()).toMatch(/\.vsproj$/)
  const blob = await readFile(await file.path())
  await page.locator('#pjshare-close').click()
  await page.locator('#pjmore').click()
  await page.locator('#pj-save').click()
  await expect(page.locator('#save-all')).toBeChecked()
  await page.locator('#savecancel').click()
  const imported = page.waitForResponse('**/api/projects/open-archive')
  await page
    .locator('#openprojfile')
    .setInputFiles({ name: 'copy.vsproj', mimeType: 'application/octet-stream', buffer: blob })
  const response = await imported
  expect(response.ok()).toBeTruthy()
  const data = await response.json()
  expect(Object.values(data.clips)).toMatchObject([{ takes: [expect.any(String)] }])
})

test('a browser-friendly link round-trips without uploading or contacting the file host', async ({
  page,
}) => {
  const external: string[] = []
  page.on('request', (r) => {
    if (/^https:/.test(r.url()) || r.url().includes('/open-shared')) external.push(r.url())
  })
  await share(page)
  const input = page.locator('#pjshare-url')
  const copy = page.locator('#pjlink-copy')
  const result = page.locator('#pjshare-result')
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', { value: undefined, configurable: true }),
  )
  for (const bad of [
    'file:///tmp/a.vsproj',
    'https://user@example.org/a.vsproj',
    'https://127.0.0.1/a.vsproj',
    'https://example.org/dir/../a.vsproj',
    'https://example.org/a.vsproj?token=private',
  ]) {
    await input.fill(bad)
    await copy.click()
    await expect(page.locator('#pjshare-status')).toHaveText(/HTTPS|query parameters/)
    await expect(result).toBeHidden()
  }
  await input.fill(hosted)
  await copy.click()
  await expect(result).toHaveValue(landing)
  await page.keyboard.press('Escape')
  await page.locator('#pjshare').click()
  await expect(input).toHaveValue('')
  await expect(result).toBeHidden()
  await page.locator('#pjshare-close').click()
  await page.locator('#projaddbtn').click()
  await page.locator('#new-proj').click()
  await page.locator('#pjlink-open').click()
  await page.locator('#pjlink-url').fill(landing)
  await page.locator('#pjlink-next').click()
  await expect(page.locator('#pjlink-host')).toHaveText('example.org')
  await expect(page.locator('#pjlink-path')).toHaveText('/audio/Street%20scene.vsproj')
  await expect(page.locator('#pjlink-cancel')).toBeFocused()
  expect(external).toEqual([])
})

test('a changed project must be reviewed again before sharing', async ({ page }) => {
  await share(page)
  const downloads: string[] = []
  page.on('download', (file) => downloads.push(file.url()))
  await page.route('**/archive/summary?*', async (route) => {
    const response = await route.fetch()
    const summary = await response.json()
    await route.fulfill({ response, json: { ...summary, revision: '0'.repeat(64), clips: 42 } })
  })
  await page.locator('#pjshare-save').click()
  await expect(page.locator('#pjshare-changed')).toBeVisible()
  await expect(page.locator('#pjshare-counts')).toContainText('42 clips')
  expect(downloads).toEqual([])
})

test('missing media is explained and an existing public link can still be copied', async ({ page }) => {
  await share(page)
  const detail =
    '1 alternate take is missing or cannot be read. Keep only the takes in use, or remove what is missing, then try again.'
  await page.route('**/archive/summary?takes=all', (route) =>
    route.fulfill({ status: 400, json: { detail } }),
  )
  await page.locator('#pjshare-all').check()
  await expect(page.locator('#pjshare-counts')).toHaveText(detail)
  await page.evaluate(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text: string) => {
          document.body.dataset.copied = text
        },
      },
      configurable: true,
    }),
  )
  await page.locator('#pjshare-url').fill(hosted)
  await page.locator('#pjshare-url').press('Enter')
  await expect(page.locator('body')).toHaveAttribute('data-copied', landing)
  await expect(page.locator('#pjshare-status')).toHaveText('Project link copied.')
})

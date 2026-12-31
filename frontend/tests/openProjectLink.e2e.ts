import { expect, test } from '@playwright/test'

const original = 'https://example.org/path/scene.vsproj?sig=private'
const fragment = (url: string) => '#open=' + encodeURIComponent(url)

test('a link is a review, not an automatic download or replacement', async ({ page }) => {
  const calls: string[] = []
  await page.route('**/api/projects/open-shared', async (route) => {
    calls.push(route.request().postDataJSON().url)
    await route.fulfill({ status: 400, json: { detail: 'Bad archive' } })
  })
  await page.goto('/' + fragment(original))
  const sheet = page.locator('#pjlink')
  await expect(sheet).toBeVisible()
  await expect(page.locator('#pjlink-copy')).toBeHidden()
  await expect(page.locator('#pjlink-next')).toBeHidden()
  await expect(page.locator('#pjlink-go')).toBeVisible()
  await expect(sheet).toContainText('example.org')
  await expect(sheet).toContainText('scene.vsproj')
  await expect(sheet).not.toContainText('private')
  await expect(page.locator('#pjlink-path')).toHaveText('/path/scene.vsproj')
  await expect(page.locator('#pjlink-query')).toBeVisible()
  await expect(page.locator('#pjlink-cancel')).toBeFocused()
  expect(new URL(page.url()).hash).toBe('')
  await page.evaluate((hash) => {
    location.hash = hash
  }, fragment('https://different.org/change.vsproj'))
  await expect.poll(() => new URL(page.url()).hash).toBe('')
  await expect(sheet).toContainText('example.org')
  expect(calls).toEqual([])
  await page.locator('#pjlink-go').click()
  await expect(sheet).toContainText('Bad archive')
  expect(calls).toEqual([original])
  await page.locator('#pjlink-cancel').click()
  await page.reload()
  await expect(sheet).not.toBeVisible()
})

test('paste an app link, refuse a local path, dismiss without downloading', async ({ page }) => {
  const calls: string[] = []
  page.on('request', (request) => {
    if (request.url().includes('/open-shared')) calls.push(request.url())
  })
  await page.goto('/' + fragment('file:///tmp/a.vsproj'))
  await expect(page.locator('#pjlink')).not.toBeVisible()
  await page.locator('#projaddbtn').click()
  await page.locator('#new-proj').click()
  await page.locator('#pjlink-open').click()
  await expect(page.locator('#pjlink-go')).toBeHidden()
  await page.locator('#pjlink-url').fill('file:///tmp/a.vsproj')
  await page.locator('#pjlink-next').click()
  await expect(page.locator('#pjlink-status')).toContainText('HTTPS')
  await page.locator('#pjlink-url').fill('kakapo://open?url=' + encodeURIComponent(original))
  await page.locator('#pjlink-next').click()
  await expect(page.locator('#pjlink-host')).toHaveText('example.org')
  await page.keyboard.press('Escape')
  await expect(page.locator('#pjlink')).not.toBeVisible()
  expect(calls).toEqual([])
})

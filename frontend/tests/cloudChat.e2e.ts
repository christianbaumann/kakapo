import { test, expect } from '@playwright/test'

test('cloud chat starts fresh, shows usage, disconnects and leaves local models alone', async ({
  page,
}) => {
  page.setDefaultTimeout(5000)
  await page.goto('/')
  await expect(page.locator('#cast .vopen').first()).toBeAttached()
  const open = () => page.locator('.assistant-trigger:visible').click()
  await open()
  const panel = page.locator('#assistant-panel')
  const picker = panel.getByRole('button', { name: 'Use cloud model…' })
  const dialog = panel.getByRole('dialog', { name: 'New cloud chat' })
  for (const provider of ['OpenAI', 'Anthropic']) {
    await picker.click()
    await dialog.getByLabel('Provider').selectOption(provider.toLowerCase())
    await dialog.getByLabel('API key').fill('disposable-test-only')
    await dialog.getByRole('button', { name: 'List models' }).click()
    await dialog.getByRole('combobox', { name: 'Model', exact: true }).selectOption('mock-chat')
    await dialog.getByRole('button', { name: 'Start cloud chat' }).click()
    await expect(dialog).not.toBeVisible()
    const badge = panel.locator('.provider-row')
    await expect(badge).toContainText(provider + ' · mock-chat')
    const field = panel.getByLabel('Message AI Kakapo')
    await field.fill('What can you do?')
    await field.press('Enter')
    await expect(panel).toContainText(provider + ' test response')
    await expect(badge).toContainText('1/20')
    await expect(badge).toContainText('40/')
    await expect(panel).not.toContainText('disposable-test-only')
    if (provider === 'OpenAI') {
      await page.reload()
      if (!(await panel.isVisible())) await open()
      await expect(panel).toContainText('Cloud chat disconnected')
    } else {
      await badge.getByRole('button', { name: 'Disconnect' }).click()
    }
    await expect(picker).toBeVisible()
  }
})

test('direct only a reviewed passage in the active chapter chat', async ({ page, request }) => {
  const book = '/api/books/000000000000'
  const n = (await (await request.post(book + '/chapters')).json()).added
  const chapter = book + '/chapters/' + n
  try {
    const lines = ['The train slowed.', 'The platform was empty.'].map((text) => ({
      text,
      voice: 'NARRATOR',
      label: 'NARRATOR',
      req: { text, voice: 'NARRATOR' },
    }))
    await expect(await request.put(chapter + '/lines', { data: { text: lines[0].text, lines } })).toBeOK()
    await page.goto('/')
    await page.locator('.ownrow[data-n="' + n + '"]').click()
    await expect(page.locator('#ln1 .txt')).toContainText('platform')
    await page.locator('.assistant-trigger:visible').click()
    const panel = page.locator('#assistant-panel')
    await panel.getByRole('button', { name: 'Use cloud model…' }).click()
    const dialog = panel.getByRole('dialog', { name: 'New cloud chat' })
    await dialog.getByLabel('Provider').selectOption('anthropic')
    await dialog.getByLabel('API key').fill('disposable-test-only')
    await dialog.getByRole('button', { name: 'List models' }).click()
    await dialog.getByRole('combobox', { name: 'Model', exact: true }).selectOption('mock-chat')
    await dialog.getByRole('button', { name: 'Start cloud chat' }).click()
    const badge = panel.locator('.provider-row')
    await badge.getByRole('button', { name: 'Direct passage…' }).click()
    const d = page.getByRole('dialog', { name: 'Scene plan' })
    const button = (name: string) => d.getByRole('button', { name, exact: true })
    const skill = d.getByRole('combobox', { name: 'Skill' })
    await expect(skill).toHaveValue('')
    const enabled = skill.locator('option:enabled').first()
    await skill.selectOption((await enabled.getAttribute('value'))!)
    await d.getByLabel('From line').fill('1')
    await d.getByLabel('Through line').fill('1')
    await d.getByLabel('Ask ·').selectOption('casting')
    await button('Review request').click()
    await expect(button('Send once')).toBeDisabled()
    await expect(d).toContainText('1 request')
    await expect(d).not.toContainText('platform')
    const consent = d.getByLabel('Use this model for direction too')
    await consent.check()
    await d.getByLabel('Your brief').fill('Leave a pause.')
    await expect(button('Send once')).toHaveCount(0)
    await button('Review request').click()
    await expect(consent).not.toBeChecked()
    await expect(badge).toContainText('0/20')
    await consent.check()
    await button('Send once').click()
    await expect(d).toContainText('Calm, deliberate pace')
    await expect(badge).toContainText('1/20')
    await d.getByLabel('Ask ·').selectOption('scene')
    await button('Review request').click()
    await expect(consent).not.toBeChecked()
    await consent.check()
    await button('Send once').click()
    await expect(d.getByLabel('Scene intent')).toHaveValue('Wait for the train.')
    await expect(d).toContainText('anthropic · mock-chat')
    await expect(badge).toContainText('2/20')
    await button('Close').click()
    await badge.getByRole('button', { name: 'Disconnect' }).click()
    await expect(badge).toContainText('Local')
  } finally {
    await request.delete(chapter)
  }
})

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

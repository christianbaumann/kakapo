import { test, expect, type Page } from '@playwright/test'

async function library(page: Page) {
  await page.goto('/')
  await page.locator('#studio-shortcuts').getByText('Models').click()
  const sheet = page.locator('#setupsheet')
  await sheet.getByRole('button', { name: 'Scan a folder', exact: true }).click()
  const panel = sheet.locator('.import-local')
  await panel.getByLabel('Model folder').fill('/library')
  await panel.getByRole('button', { name: 'Scan folder' }).click()
  return panel
}

test('an unsupported library offers specific recovery for chat, incomplete and unknown files', async ({
  page,
}) => {
  const base = { status: 'unsupported', components: [], missing: [], folder: '/library' }
  const models = [
    {
      ...base,
      reason: 'chat_needs_server',
      task: 'chat',
      name: 'Conversation',
      next_actions: ['chat_server'],
    },
    {
      ...base,
      reason: 'incomplete',
      status: 'incomplete',
      name: 'Partial',
      missing: ['vocab.json'],
      next_actions: ['locate', 'rescan'],
    },
    ...Array.from({ length: 4 }, (_, i) => ({
      ...base,
      reason: 'unrecognized',
      name: 'Unknown ' + i,
      next_actions: ['browse'],
    })),
  ]
  await page.route('**/api/models/local/scan', (route) => route.fulfill({ json: { models } }))
  const panel = await library(page)
  await expect(panel.getByText('Unrecognized · 4')).toBeVisible()
  await expect(panel.getByRole('button', { name: 'Connect a local chat server' })).toBeVisible()
  await expect(
    panel.getByRole('button', { name: /Set up and test|Review setup|Add to library/ }),
  ).toHaveCount(0)
  const filter = panel.getByLabel('Filter results')
  await filter.fill('Unknown')
  await expect(panel.getByRole('button', { name: 'Connect a local chat server' })).toHaveCount(0)
  await expect(panel.getByRole('button', { name: 'Browse compatible models' })).toBeVisible()
  await filter.fill('Partial')
  await panel.getByRole('button', { name: 'Show missing files' }).click()
  await expect(panel.getByText('vocab.json')).toBeVisible()
  await panel.getByRole('button', { name: /Back to results/ }).click()
  await expect(filter).toHaveValue('Partial')
  await expect(panel.getByRole('button', { name: 'Show missing files' })).toBeFocused()
})

test('review a shared engine once, cancel, retry only the failed voice test and explicitly switch', async ({
  page,
}) => {
  const id = 'local.solo'
  const original = await (await page.request.get('/api/models')).json()
  const components = [
    {
      id: 'engine',
      kind: 'program',
      name: 'Speech engine',
      version: '1',
      ready: false,
      download_bytes: 2000000,
      reusable: true,
      copy: { bytes: 5000000 },
    },
    {
      id: 'env',
      kind: 'environment',
      name: 'Speech adapter',
      version: '3',
      ready: false,
      download_bytes: null,
      reusable: false,
    },
  ]
  const voices = Array.from({ length: 10 }, (_, i) => ({
    status: 'ready',
    name: 'Voice ' + i,
    runtime: 'private.provider',
    folder: '/library/v' + i,
    reason: 'needs_components',
    next_actions: ['review', 'setup', 'copy'],
    components,
    task: 'speech',
    missing: [],
  }))
  const setups: unknown[] = [],
    switches: unknown[] = []
  let stopped = false,
    tests = 0
  await page.route('**/api/models/local/scan', (route) =>
    route.fulfill({
      json: {
        models:
          setups.length < 2
            ? voices
            : voices.map((v, i) => ({
                ...v,
                components: components.map((c) => ({ ...c, ready: true })),
                reason: i ? 'ready' : 'registered',
                existing: i ? null : id,
                next_actions: i ? ['review', 'setup'] : ['open'],
              })),
      },
    }),
  )
  await page.route('**/api/models/local/inspect', (route) =>
    route.fulfill({ json: { ...voices[0], token: 'reviewed' } }),
  )
  await page.route('**/api/models/local/setup', (route) => {
    setups.push(route.request().postDataJSON())
    return route.fulfill({ json: { job: 'setup' + setups.length } })
  })
  await page.route('**/api/plugins/jobs/setup1/cancel', (route) => {
    stopped = true
    return route.fulfill({ json: {} })
  })
  await page.route('**/api/models/local/' + id + '/test', (route) =>
    route.fulfill({ json: { job: 'test' + ++tests } }),
  )
  await page.route('**/api/plugins/jobs/*', (route) => {
    const job = route.request().url().split('/').pop()
    const json =
      job === 'setup1'
        ? { state: stopped ? 'stopped' : 'running', frac: 0.4 }
        : job === 'setup2'
          ? { state: 'done', result: { id, speech: id } }
          : job === 'test1'
            ? { state: 'failed', error: 'Could not read the sample' }
            : { state: 'done', result: { audio: '/example.wav' } }
    return route.fulfill({ json })
  })
  await page.route('**/api/model', (route) => {
    switches.push(route.request().postDataJSON())
    return route.fulfill({ json: original })
  })
  const panel = await library(page)
  const button = (name: string | RegExp) =>
    panel.getByRole('button', { name, exact: typeof name === 'string' })
  await expect(panel.getByText('Needs setup · 10')).toBeVisible()
  await expect(panel.getByText(/Required components · 2/)).toBeVisible()
  await panel.getByLabel('Filter results').fill('Voice 0')
  await button('Review setup').click()
  await panel.getByLabel('Copy from my installation').check()
  await expect(button('Set up and test')).toBeDisabled()
  await panel.getByLabel('Program folder').fill('/engine')
  expect(setups).toEqual([])
  await button('Set up and test').click()
  await button('Cancel').click()
  await expect(panel.getByText(/Stopped\./)).toBeVisible()
  await button('Set up and test').click()
  await expect(panel.getByText('Could not read the sample')).toBeVisible()
  await expect(button('Use for narration')).toHaveCount(0)
  await expect(button('Manage runtimes')).toHaveCount(0)
  await button('Retry test').click()
  await expect(panel.locator('audio')).toHaveAttribute('src', '/example.wav')
  expect(setups).toEqual(Array(2).fill({ name: 'Voice 0', token: 'reviewed', copy_from: '/engine' }))
  expect(switches).toEqual([])
  await button('Use for narration').click()
  await expect(panel.getByText('Model selected.')).toBeVisible()
  expect(switches).toEqual([{ speech: id }])
  await button(/Back to results/).click()
  await expect(panel.getByLabel('Filter results')).toHaveValue('Voice 0')
  await expect(button('In My models')).toBeFocused()
})

test('a failed setup links to the controllable component, independently of the provider name', async ({
  page,
}) => {
  const runtime = { id: 'shared.engine', name: 'Shared engine', version: '1' }
  const info = {
    status: 'ready',
    name: 'Voice',
    folder: '/library',
    reason: 'needs_components',
    next_actions: ['review', 'setup'],
    task: 'speech',
    runtime: 'voice.provider',
    missing: [],
    components: [
      { id: 'build', kind: 'program', name: runtime.name, ready: false, runtime_target: runtime.id },
    ],
  }
  await page.route('**/api/models/local/scan', (route) => route.fulfill({ json: { models: [info] } }))
  await page.route('**/api/models/local/inspect', (route) =>
    route.fulfill({ json: { ...info, token: 'reviewed' } }),
  )
  await page.route('**/api/models/local/setup', (route) =>
    route.fulfill({ status: 409, json: { detail: 'Setup refused' } }),
  )
  await page.route('**/api/runtimes', (route) =>
    route.fulfill({
      json: {
        job: { state: 'idle' },
        runtimes: [],
        unsupported: [],
        platform: 'test',
        programs: [{ ...runtime, installed: false, models: [], paths: [], bytes: 0 }],
      },
    }),
  )
  const panel = await library(page)
  await panel.getByRole('button', { name: 'Set up and test' }).click()
  await panel.getByRole('button', { name: 'Manage runtimes' }).click()
  const row = page.getByRole('region', { name: 'Shared engine', exact: true })
  await expect(row).toBeFocused()
  await expect(row.getByText(/Verified version/)).toBeVisible()
})

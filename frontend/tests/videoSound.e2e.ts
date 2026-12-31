import { expect, test, type Page } from '@playwright/test'
import { randomBytes } from 'node:crypto'
import { createInterface } from 'node:readline'
import { existsSync, readFileSync } from 'node:fs'
import { spawn, spawnSync } from 'node:child_process'

// Exercise the real project importer and an entirely silent picture. The
// fixture has no model dependency, so test the proposal boundary separately.
function movie(file?: string) {
  const result = spawnSync('ffmpeg', [
    '-v',
    'error',
    '-f',
    'lavfi',
    '-i',
    'testsrc=size=160x120:duration=2:rate=24',
    '-pix_fmt',
    'yuv420p',
    '-c:v',
    'libx264',
    '-f',
    'mp4',
    '-movflags',
    file ? '+faststart' : 'frag_keyframe+empty_moov',
    file ?? 'pipe:1',
  ])
  test.skip(
    result.status !== 0 || spawnSync('ffprobe', ['-version']).status !== 0,
    'Requires FFmpeg with H.264 and ffprobe',
  )
  return { name: 'sample.mp4', mimeType: 'video/mp4', buffer: file ? readFileSync(file) : result.stdout }
}
async function open(page: Page, name: string) {
  const item = await page.request.post('/api/projects', { data: { name } })
  await page.goto('/')
  await page.locator('#projlist .pj-item').filter({ hasText: name }).first().click()
  await expect(page.locator('#pjname')).toHaveValue(name)
  return '/api/projects/' + (await item.json()).id
}
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => {
    throw error
  })
})

test('silent video plays without clips, access is temporary and replacement is explicit', async ({
  page,
}) => {
  const video = movie()
  const base = await open(page, 'Picture access')
  await page.locator('#pjfiles').setInputFiles(video)
  await expect(page.locator('#pjrefname')).toHaveText('sample.mp4')
  await expect(page.locator('#pjtl .pj-ruler')).toBeVisible()
  await expect(page.locator('#pjtl .pj-clip')).toHaveCount(0)
  await expect(page.locator('#pjplay')).toBeEnabled()
  await page.locator('#pjplay').click()
  await expect
    .poll(() => page.locator('#pjvideo').evaluate((v: HTMLVideoElement) => v.currentTime))
    .toBeGreaterThan(0.1)
  await expect(page.getByRole('button', { name: 'Agent access…' })).toHaveCount(0)
  await expect(page.locator('dialog.media-access')).not.toBeVisible()
  expect((await (await page.request.get(base + '/video/consent')).json()).allow).toBe(false)
  await page.locator('#pjfiles').setInputFiles({ ...video, name: 'other.mp4' })
  await page.locator('#alertno').click()
  await expect(page.locator('#pjrefname')).toHaveText('sample.mp4')
  const WAV = await page.request.get('/audio?path=audition.wav')
  await page
    .locator('#pjfiles')
    .setInputFiles({ name: 'take.wav', mimeType: 'audio/wav', buffer: await WAV.body() })
  await expect(page.locator('#pjexport')).toBeEnabled()
  await page.locator('#pjexport').click()
  const download = page.waitForEvent('download')
  await page.locator('#pj-mp4').click()
  const exported = await download
  expect(exported.suggestedFilename()).toBe('Picture access.mp4')
  expect(await exported.failure()).toBeNull()
})

test('only the requesting MCP session receives access and extra media remains optional', async ({
  page,
}) => {
  const base = await open(page, 'Agent listening')
  await page.locator('#pjfiles').setInputFiles(movie())
  await expect(page.locator('#pjrefname')).toHaveText('sample.mp4')
  const client = randomBytes(32).toString('base64url')
  const ask = async (scope: string, request_id?: string) => {
    const result = await page.request.post('/api/actions/video/access', {
      data: {
        context: { workspace: 'timeline', project: base.split('/').pop() },
        external: true,
        client,
        scope,
        request_id,
      },
    })
    expect(result.ok()).toBeTruthy()
    return result.json()
  }
  const status = async () => (await page.request.get(base + '/video/consent')).json()
  const dialog = page.locator('dialog.media-access')
  const audio = dialog.getByRole('checkbox', { name: /Share new effects/ })
  const cues = dialog.getByRole('checkbox', { name: /Share the saved cue sheet/ })
  const first = await ask('frames')
  expect(first.status).toBe('pending')
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('sample.mp4')
  await expect(dialog).toContainText('Original audio stays private')
  await expect(dialog).not.toContainText(client)
  await expect(audio).not.toBeChecked()
  await expect(cues).not.toBeChecked()
  await expect(dialog.getByRole('button', { name: 'Decline' })).toBeFocused()
  await dialog.getByRole('button', { name: 'Allow for 15 minutes' }).click()
  await expect(dialog).not.toBeVisible()
  expect(await status()).toMatchObject({ allow: true, include_audio: false, include_cues: false })
  const approved = await ask('frames', first.request_id)
  expect(approved.status).toBe('approved')
  expect(await ask('frames')).toEqual(approved)
  await expect(dialog).not.toBeVisible()
  const extra = await ask('audio')
  await expect(audio).toBeChecked()
  await expect(cues).not.toBeChecked()
  await dialog.getByRole('button', { name: 'Allow until access expires' }).click()
  await expect(dialog).not.toBeVisible()
  expect(await status()).toMatchObject({ allow: true, include_audio: true, include_cues: false })
  expect(await ask('audio', extra.request_id)).toEqual(approved)
  // A new connection needs fresh confirmation even for the same video.
  const replacement = await page.request.post('/api/actions/video/access', {
    data: {
      context: { workspace: 'timeline', project: base.split('/').pop() },
      external: true,
      client: randomBytes(32).toString('base64url'),
      scope: 'frames',
    },
  })
  expect((await replacement.json()).status).toBe('pending')
  await expect(dialog).toContainText('Switch MCP connections?')
  await expect(audio).not.toBeChecked()
  await expect(cues).not.toBeChecked()
  await dialog.getByRole('button', { name: 'Switch for 15 minutes' }).click()
  await expect(dialog).not.toBeVisible()
  expect(await status()).toMatchObject({ allow: true, include_audio: false, include_cues: false })
  const more = await ask('cues')
  await expect(cues).toBeChecked()
  await page.keyboard.press('Escape')
  await expect(dialog).not.toBeVisible()
  expect((await ask('cues', more.request_id)).status).toBe('denied')
  const stop = page.getByRole('button', { name: /Stop sharing/ })
  await stop.click()
  await expect(stop).not.toBeVisible()
  expect((await status()).allow).toBe(false)
})

test('chat accepts a video and sends a scoped local preview with range and chosen plugin', async ({
  page,
}) => {
  const video = movie()
  const base = await open(page, 'Picture preview')
  await page.keyboard.press('Control+j')
  await page.route('**/video/status', async (route) => {
    const response = await route.fetch()
    const data = await response.json()
    await route.fulfill({
      response,
      json: {
        ...data,
        ready: true,
        label: 'Test vision',
        effects: [{ id: 'test.fx', name: 'Test effects' }],
      },
    })
  })
  await page.locator('#assistant-panel .attach-picker input[type=file]').setInputFiles(video)
  const dialog = page.locator('dialog.picture-dialog')
  await dialog.getByText('Use video', { exact: true }).click()
  await expect(dialog.getByLabel('What should it sound like?')).toBeVisible()
  await dialog.getByLabel('Start (seconds)').fill('0.2')
  await dialog.getByLabel('End (seconds)').fill('2.1')
  const preview = dialog.getByText('Preview with AI Kakapo')
  await expect(preview).toBeDisabled()
  await dialog.getByLabel('End (seconds)').fill('1.8')
  await dialog.getByLabel('Sound effects model').selectOption('test.fx')
  await dialog.locator('textarea').fill('Only the visible movements')
  const picture = (await (await page.request.get(base)).json()).reference.artifact
  // The test worker speaks but can't watch or generate effects. Substitute the
  // worker result only to exercise all three preview players and the cue selector.
  await page.route('**/api/actions/preview', (route) =>
    route.fulfill({
      json: {
        title: 'Review picture',
        action: 'video_sound',
        used: 'rules',
        turn: 'test-preview',
        scope: 'Timeline',
        detail: '',
        video: {
          picture,
          start_s: 0.2,
          end_s: 1.8,
          cues: [
            {
              id: 'one',
              at_s: 1.2,
              basis: 'visible',
              sound: 'a movement',
              clips: [],
              evidence: { seen: 'A moving bar' },
            },
          ],
        },
        audio: ['Original', 'Preview mix', 'Effects only'].map((label) => ({
          label,
          url: '/audio?path=audition.wav',
        })),
      },
    }),
  )
  const response = page.waitForResponse('**/api/actions/preview')
  await preview.click()
  const result = await response
  const request = result.request().postDataJSON()
  expect(request.context).toMatchObject({ workspace: 'timeline', project: base.split('/').at(-1) })
  expect(request.context.clip).toBeUndefined()
  expect(request.steps).toEqual([
    {
      op: 'sound_for_picture',
      brief: 'Only the visible movements',
      start_s: 0.2,
      end_s: 1.8,
      effects_model: 'test.fx',
    },
  ])
  expect(result.ok(), await result.text()).toBe(true)
  await expect(page.locator('#assistant-panel')).toContainText('Only the visible movements')
  const pane = page.locator('#assistant-panel .assistant-audio')
  await expect(pane.locator('audio')).toHaveCount(3)
  await pane.getByLabel('Jump to sound cue').selectOption('0')
  await expect(pane).toContainText('A moving bar')
  await expect
    .poll(() => pane.locator('video').evaluate((v: HTMLVideoElement) => v.currentTime))
    .toBeCloseTo(0.7, 1)
  await pane.getByRole('button', { name: 'Play · Preview mix' }).click()
  await expect
    .poll(() => pane.locator('video').evaluate((v: HTMLVideoElement) => v.currentTime))
    .toBeGreaterThan(0.85)
  await pane.getByRole('button', { name: 'Play · Effects only' }).click()
  await expect
    .poll(() =>
      pane
        .locator('audio')
        .nth(2)
        .evaluate((a: HTMLAudioElement) => a.currentTime),
    )
    .toBeGreaterThan(0.65)
  // A seek during play must reset any prior decoder correction immediately.
  const reset = await pane.evaluate(async (node) => {
    const audio = node.querySelectorAll('audio')[2]
    const picture = node.querySelector('video')!
    const seeking = new Promise<number>((done) => {
      audio.addEventListener('seeking', () => done(picture.playbackRate), { once: true })
    })
    picture.playbackRate = 1.05
    audio.currentTime = 0.25
    return seeking
  })
  expect(reset).toBe(1)
  await pane.getByRole('button', { name: 'Pause · Effects only' }).click()
  await pane.getByLabel('Seek · Original').fill('1.35')
  await expect
    .poll(() => pane.locator('video').evaluate((v: HTMLVideoElement) => v.currentTime))
    .toBeCloseTo(1.55, 1)
})

test('manual timed cues work without a visual model or permission to share frames', async ({ page }) => {
  const video = movie()
  const base = await open(page, 'Timed effects')
  await page.locator('#pjfiles').setInputFiles(video)
  await page.locator('#picture-tools').getByText('Add sound effects').click()
  const dialog = page.locator('dialog.picture-dialog')
  await dialog.getByRole('button', { name: 'Timed cue' }).click()
  await dialog.locator('textarea').fill('A quick scuff')
  await dialog.getByLabel('Sync time (seconds)').fill('1.15')
  const response = page.waitForResponse('**/api/actions/preview')
  await dialog.getByText('Preview with AI Kakapo').click()
  const result = await response
  expect(result.request().postDataJSON().steps[0]).toMatchObject({
    op: 'video_sound',
    cues: [{ at_s: 1.15, basis: 'requested', sound: 'A quick scuff' }],
  })
  expect(result.ok(), await result.text()).toBe(true)
  expect((await (await page.request.get(base + '/video/consent')).json()).allow).toBe(false)
})

test('live fades follow the same raised cosine after seeking and multiply during overlap', async ({
  page,
}) => {
  await page.goto('/')
  await expect(page.locator('#projlist .pj-item').first()).toBeVisible()
  const levels = await page.evaluate(async () => {
    const fade = (
      window as unknown as {
        pjFade: (
          ctx: OfflineAudioContext,
          input: AudioNode,
          at: number,
          duration: number,
          elapsed: number,
          rising: boolean,
        ) => GainNode
      }
    ).pjFade
    const ctx = new OfflineAudioContext(1, 4800, 48000)
    const source = ctx.createBufferSource()
    source.buffer = ctx.createBuffer(1, 4800, 48000)
    source.buffer.getChannelData(0).fill(1)
    const entrance = fade(ctx, source, 0, 0.2, 0.1, true)
    fade(ctx, entrance, 0, 0.1, 0, false).connect(ctx.destination)
    source.start()
    const out = await ctx.startRendering()
    const channel = out.getChannelData(0)
    return [channel[0], channel[2400], channel[4799]]
  })
  expect(levels[0]).toBeCloseTo(0.5, 3)
  expect(levels[1]).toBeCloseTo((1 + Math.SQRT1_2) / 4, 3)
  expect(levels[2]).toBeCloseTo(0, 3)
})

test('a slow picture decoder can catch up without a new seek every frame', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('#projlist .pj-item').first()).toBeVisible()
  const stats = await page.evaluate(() => {
    const sync = (window as unknown as { pjSyncPicture: (v: unknown, t: number, play: boolean) => void })
      .pjSyncPicture
    let time = 0,
      seeks = 0
    const player = {
      duration: 15,
      paused: false,
      readyState: 2,
      playbackRate: 1,
      seeking: false,
      getAttribute: () => 'movie',
      get currentTime() {
        return time
      },
      set currentTime(t: number) {
        time = t
        seeks++
      },
      pause() {
        this.paused = true
      },
    }
    sync(player, 4, true)
    // A seek takes 125 ms. Repeatedly seeking back to the audio clock stalls playback.
    for (let i = 0; i < 60; i++) {
      sync(player, 4.125 + i / 60, true)
      time += player.playbackRate / 60
    }
    const playing = { seeks, drift: Math.abs(time - 5.125) }
    sync(player, 1.25, false)
    return { playing, time, rate: player.playbackRate }
  })
  expect(stats.playing.seeks).toBe(1)
  expect(stats.playing.drift).toBeLessThan(0.06)
  expect(stats.time).toBe(1.25)
  expect(stats.rate).toBe(1)
})

test('cloud vision is a single reviewed request, separate from the connected text chat', async ({
  page,
}) => {
  const base = await open(page, 'Picture privacy')
  await page.locator('#pjfiles').setInputFiles(movie())
  await expect(page.locator('#pjrefname')).toHaveText('sample.mp4')
  await page.keyboard.press('Control+j')
  const panel = page.locator('#assistant-panel')
  const badge = panel.locator('.provider-row')
  await badge.getByText('Use cloud model…').click()
  const chat = panel.getByRole('dialog', { name: 'New cloud chat' })
  await chat.getByLabel('Provider').selectOption('openai')
  await chat.getByLabel('API key').fill('disposable-test-only')
  await chat.getByText('List models').click()
  await chat.getByRole('combobox', { name: 'Model', exact: true }).selectOption('mock-chat')
  await chat.getByText('Start cloud chat').click()
  await expect(badge).toContainText('OpenAI · mock-chat')
  const field = panel.getByLabel('Message AI Kakapo')
  const ask = async (text: string) => {
    await field.fill(text)
    const response = page.waitForResponse('**/api/assistant')
    await field.press('Enter')
    const result = await response
    expect(result.ok(), await result.text()).toBe(true)
    return result
  }
  const session = (await (await ask('Can you help me?')).json()).session
  await expect(badge).toContainText('1/20')
  const requests: string[] = []
  page.on('request', (request) => {
    if (request.url().endsWith('/cloud/video/send')) requests.push(request.url())
  })
  const button = page.locator('#picture-tools').getByText('Add sound effects')
  const dialog = page.locator('dialog.picture-dialog')
  const cloud = dialog.getByRole('button', { name: 'Cloud vision' })
  const allow = dialog.getByRole('checkbox', { name: 'Allow cloud analysis for this preview only' })
  const review = dialog.getByRole('button', { name: 'Review cloud preview' })
  await button.click()
  await expect(cloud).toHaveAttribute('aria-pressed', 'false')
  await cloud.click()
  await expect(dialog).toContainText('OpenAI · mock-chat')
  await expect(dialog).toContainText('sampled JPEG frames')
  await expect(review).toBeDisabled()
  await allow.check()
  await dialog.getByLabel('End (seconds)').fill('1.6')
  await expect(allow).not.toBeChecked()
  await allow.check()
  await dialog.getByLabel('What should it sound like?').fill('Only add impacts.')
  await expect(allow).not.toBeChecked()
  await allow.check()
  await dialog.getByText('Timed cue', { exact: true }).click()
  await cloud.click()
  await expect(allow).not.toBeChecked()
  await allow.check()
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  await button.click()
  await expect(cloud).toHaveAttribute('aria-pressed', 'false')
  await cloud.click()
  await expect(allow).not.toBeChecked()
  expect(requests).toHaveLength(0)
  await dialog.getByLabel('What should it sound like?').fill('Only add impacts.')
  await dialog.getByLabel('Start (seconds)').fill('0.3')
  await dialog.getByLabel('End (seconds)').fill('1.6')
  await allow.check()
  const status = await (await page.request.get(base + '/video/status')).json()
  // The test worker has no effects model. Exercise real authorization and
  // validation through the setup guard, then supply the approval card.
  await page.route('**/cloud/video/send', async (route) => {
    const result = await route.fetch()
    expect(result.status()).toBe(409)
    expect((await result.json()).detail).toContain('sound effects model')
    await route.fulfill({
      json: {
        title: 'Sound for picture',
        action: 'sound_for_picture',
        used: 'rules',
        turn: 'test-cloud-video',
        scope: 'Timeline',
        detail: 'Only add impacts.',
        confirm: 'Send frames and render preview',
        token: 'test-approval',
      },
    })
  })
  const response = page.waitForResponse('**/cloud/video/send')
  await review.click()
  const result = await response
  expect(result.ok(), await result.text()).toBe(true)
  const body = result.request().postDataJSON()
  expect(body).toMatchObject({
    context: { workspace: 'timeline', project: base.split('/').at(-1) },
    session,
    provider: 'openai',
    model: 'mock-chat',
    accepted: true,
    picture: status.picture,
    revision: status.revision,
    brief: 'Only add impacts.',
    start_s: 0.3,
    end_s: 1.6,
  })
  expect(result.request().headers()['x-kakapo-chat']).toBeTruthy()
  expect(result.request().postData()).not.toMatch(/disposable-test-only|sample\.mp4/)
  expect(requests).toHaveLength(1)
  await expect(panel.getByText('Send frames and render preview')).toBeVisible()
  await expect(badge).toContainText('1/20')
  expect((await (await page.request.get(base + '/video/consent')).json()).allow).toBe(false)
  // A second local preview must not join the connected cloud chat.
  await button.click()
  await dialog.getByText('Timed cue', { exact: true }).click()
  await dialog.getByLabel('Sound to add').fill('private sound direction')
  const local = page.waitForResponse('**/api/actions/preview')
  await dialog.getByText('Preview with AI Kakapo').click()
  const action = await local
  expect(action.ok(), await action.text()).toBe(true)
  expect(action.request().headers()['x-kakapo-chat']).toBeUndefined()
  expect(action.request().postDataJSON().session).toBeUndefined()
  const follow = (await ask('What else can you do?')).request().postDataJSON()
  expect(follow.session).toBe(session)
  expect(follow.previous).toBeUndefined()
  expect(follow.historyFrom).toBeUndefined()
  await expect(badge).toContainText('2/20')
  expect(requests).toHaveLength(1)
})

test('a directed cue sheet must match the picture and cannot choose a model or claim frame access', async ({
  page,
}) => {
  const base = await open(page, 'Directed sound')
  await page.locator('#pjfiles').setInputFiles(movie())
  await page.locator('#picture-tools').getByText('Add sound effects').click()
  const dialog = page.locator('dialog.picture-dialog')
  await dialog.getByText('Cue sheet', { exact: true }).click()
  const { picture, revision } = await (await page.request.get(base + '/video/status')).json()
  const downloaded = page.waitForEvent('download')
  await dialog.getByRole('link', { name: 'Download saved cue sheet' }).click()
  const file = await downloaded
  expect(file.suggestedFilename()).toBe('Direction.json')
  const json = await (await import('node:fs/promises')).readFile(await file.path(), 'utf8')
  expect(JSON.parse(json)).toEqual({ picture, cues: [] })
  const treatment = {
    id: 'one',
    at_s: 0.3,
    sound: 'fabric',
    lane: 'Clothing',
    name: 'Movement',
    seed: 202,
    source_duration_s: 2,
    duration_s: 0.9,
    level_db: -12,
    fade_out_s: 0.2,
  }
  const choose = (hash: string) =>
    dialog.getByLabel('JSON cue sheet').setInputFiles({
      name: 'private-file.json',
      mimeType: 'application/json',
      buffer: Buffer.from(
        JSON.stringify({
          picture: hash,
          revision: 'other',
          effects_model: 'foreign',
          grant: 'private-key',
          cues: [
            {
              ...treatment,
              basis: 'visible',
              frame: 'unknown',
              seen: 'made up',
              path: 'secret',
              effects_model: 'foreign',
            },
          ],
        }),
      ),
    })
  const preview = dialog.getByText('Preview with AI Kakapo')
  await choose('other')
  await expect(dialog.getByRole('alert')).toBeVisible()
  await expect(preview).toBeDisabled()
  await choose(picture)
  await expect(dialog.getByRole('status')).toContainText('1 cue ready')
  const response = page.waitForResponse('**/api/actions/preview')
  await preview.click()
  const result = await response
  expect(result.ok(), await result.text()).toBe(true)
  expect(result.request().postDataJSON().steps).toEqual([
    { op: 'video_sound', picture, revision, cues: [{ ...treatment, basis: 'requested' }] },
  ])
  expect(result.request().postData()).not.toMatch(/private-file|private-key|foreign|secret/)
})

declare const PJ: { pps: number }

test('hover previews a frame, leaving restores the playhead, and a click commits the seek', async ({
  page,
}) => {
  await open(page, 'Picture skimming')
  await page.locator('#pjfiles').setInputFiles(movie(test.info().outputPath('seek.mp4')))
  const video = page.locator('#pjvideo')
  await expect(video).toBeVisible()
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThanOrEqual(2)
  const time = () => video.evaluate((v: HTMLVideoElement) => v.currentTime)
  const ticks = page.locator('#pjtl .pj-ticks')
  const rect = (await ticks.boundingBox())!
  const monitor = (await video.boundingBox())!
  const panel = (await page.locator('#pjref').boundingBox())!
  expect(Math.abs(monitor.x + monitor.width / 2 - panel.x - panel.width / 2)).toBeLessThan(2)
  const pps = await page.evaluate(() => PJ.pps)
  const x = (seconds: number) => rect.x + seconds * pps
  const y = rect.y + 12
  const head = page.locator('#pjtl .pj-playhead')
  await page.mouse.click(x(0.3), y)
  await expect.poll(time).toBeCloseTo(0.3, 1)
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.seeking)).toBe(false)
  const start = (await head.boundingBox())!.x
  await page.mouse.move(x(1.3), y, { steps: 4 })
  await expect.poll(time).toBeCloseTo(1.3, 1)
  expect((await head.boundingBox())!.x).toBe(start)
  await page.mouse.move(10, 10)
  await expect.poll(time).toBeCloseTo(0.3, 1)
  await page.mouse.click(x(0.6), y)
  await expect.poll(time).toBeCloseTo(0.6, 1)
  await page.mouse.move(x(1.5), y, { steps: 6 })
  await expect.poll(time).toBeCloseTo(1.5, 1)
  await page.mouse.move(10, 10)
  await expect.poll(time).toBeCloseTo(0.6, 1)
  expect(await video.evaluate((v: HTMLVideoElement) => v.paused && v.muted)).toBe(true)
})

test('MCP reads real frames only after approval in the open editor, with no restart', async ({
  page,
  baseURL,
}) => {
  const base = await open(page, 'MCP media test')
  await page.locator('#pjfiles').setInputFiles(movie())
  await expect(page.locator('#pjrefname')).toHaveText('sample.mp4')
  const context = JSON.stringify({ workspace: 'timeline', project: base.split('/').pop() })
  const client = spawn(
    existsSync('../.venv/bin/python') ? '.venv/bin/python' : 'python3',
    ['-m', 'kakapo.mcp_server', '--context', context, '--url', baseURL!],
    { cwd: '..', env: { ...process.env, PYTHONPATH: 'src:.', KAKAPO_VIDEO_GRANT: '' } },
  )
  const lines = createInterface({ input: client.stdout })[Symbol.asyncIterator]()
  let id = 0
  async function rpc(method: string, params: object) {
    client.stdin.write(JSON.stringify({ id: ++id, jsonrpc: '2.0', method, params }) + '\n')
    const line = await lines.next()
    if (line.done) throw Error('MCP closed')
    const answer = JSON.parse(line.value)
    expect(answer.id).toBe(id)
    return answer.result
  }
  const look = () => rpc('tools/call', { name: 'studio_look', arguments: { times_s: [0.5] } })
  const modal = page.locator('dialog.media-access')
  try {
    const listed = await rpc('tools/list', {})
    expect(listed.tools.some((item: { name: string }) => item.name === 'studio_look')).toBeTruthy()
    expect((await (await page.request.get(base + '/video/consent')).json()).pending).toBeUndefined()
    const first = look()
    await expect(modal).toBeVisible()
    await modal.getByRole('button', { name: 'Allow for 15 minutes' }).click()
    for (const answer of [await first, await look()]) {
      expect(answer.isError).toBeFalsy()
      expect(answer.content.find((item: { type: string }) => item.type === 'image')?.mimeType).toBe(
        'image/jpeg',
      )
    }
    const stop = page.getByRole('button', { name: /Stop sharing/ })
    await stop.click()
    await expect(stop).not.toBeVisible()
    const again = look()
    await expect(modal).toBeVisible()
    await modal.getByRole('button', { name: 'Decline' }).click()
    const refused = await again
    expect(refused.isError).toBeTruthy()
    expect(refused.content.map((item: { type: string }) => item.type)).toEqual(['text'])
  } finally {
    client.stdin.end()
    client.kill()
  }
})

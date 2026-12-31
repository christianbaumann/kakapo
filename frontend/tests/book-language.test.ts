import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'
import { expect, test } from 'vitest'

const read = (name: string) =>
  readFileSync(new URL(`../../src/kakapo/studio/editor/${name}`, import.meta.url), 'utf8')
const cut = (source: string, from: string, to: string) =>
  source.slice(source.indexOf(from), source.indexOf(to))

type Line = {
  text: string
  res: object | null
  was?: string | null
  lang?: string
  relang?: string
  req?: { lang?: string }
}

const ttsBody: (line: Line) => { lang?: string } = runInNewContext(
  cut(read('generation.js'), 'function ttsBody', 'async function genNow') + '\nttsBody',
  { DEFAULT_REF: {}, fact: () => false, mixed: () => false, vox: () => false, INFO: {} },
)
const recorded = (relang: string): Line => ({
  text: 'Nein.',
  res: {},
  was: 'take.wav',
  req: { lang: 'de' },
  relang,
})

test('a line with audio keeps its request after the language changed', () => {
  const line = recorded('en')
  expect(ttsBody(line).lang).toBe('de')
  expect(line.relang).toBe('en')
})

test('a line that drops its audio takes the new language', () => {
  const line = recorded('en')
  line.res = null
  expect(ttsBody(line).lang).toBe('en')
  expect([line.lang, line.req?.lang, line.relang]).toEqual(['en', 'en', undefined])
})

test('a line that drops its audio forgets a language the chapter no longer gives', () => {
  const line = recorded('')
  line.res = null
  expect(ttsBody(line).lang).toBeUndefined()
  expect([line.lang, line.req?.lang, line.relang]).toEqual([undefined, undefined, undefined])
})

test('a line whose audio was already missing when loaded keeps its request', () => {
  const line = { ...recorded('en'), res: null, was: null }
  expect(ttsBody(line).lang).toBe('de')
})

test('the chapter text cannot be typed in while its language changes', async () => {
  const source = { readOnly: false }
  const seen: boolean[] = []
  const chapter = { chapter: { n: 1 } }
  let fails = false
  const context = {
    $: () => source,
    OWNCH: chapter,
    OWN_BOOK: 'own',
    MODE: 'own',
    ownBusy: () => false,
    ownSend: async () => true,
    pjApi: async () => {
      seen.push(source.readOnly)
      if (fails) throw new Error('offline')
    },
    ownLoad: async () => {
      seen.push(source.readOnly)
      return true
    },
    setMode: () => {},
    renderOwnLang: () => {},
    toast: () => {},
    t: String,
  }
  const ownLang: (lang: string) => Promise<void> = runInNewContext(
    cut(read('chapters.js'), 'async function ownLang', '$("ownlang").onchange') + '\nownLang',
    context,
  )
  await ownLang('en')
  expect(seen).toEqual([true, true])
  expect(source.readOnly).toBe(false)
  fails = true
  await ownLang('de')
  expect(source.readOnly).toBe(false)
})

const editor = (globals: object) => {
  const context = {
    DEFAULT_REF: {},
    fact: () => false,
    mixed: () => false,
    vox: () => false,
    INFO: {},
    ...globals,
  }
  const generation = read('generation.js')
  runInNewContext(cut(generation, 'function ttsBody', 'const tookPlaceOf'), context)
  return context as typeof context & Record<string, (...args: unknown[]) => unknown>
}

test('the first save after the audio is dropped holds only the new language', () => {
  const line = { ...recorded('en'), res: null, lang: 'de' }
  const context = editor({ LINES: { book: [line] }, $: () => ({ value: '' }) })
  runInNewContext(cut(read('chapter-save.js'), 'const localLineFields', 'function chapterWriter'), context)
  const [saved] = JSON.parse(context.chapterBody('book') as string).lines
  expect([saved.lang, saved.req.lang, saved.relang]).toEqual(['en', 'en', undefined])
})

test('Regenerate on one line makes it in the new language', async () => {
  const sent: (string | undefined)[] = []
  const line = recorded('en')
  const context = editor({
    MODE: 'own',
    render: () => {},
    watchProgress: () => {},
    toast: () => {},
    t: String,
  })
  Object.assign(context, {
    requestTake: async (request: Line) => {
      sent.push((context.ttsBody(request) as Line).lang)
      return { path: 'new.wav' }
    },
  })
  await context.genNow(line, 0, true)
  expect(sent).toEqual(['en'])
  expect([line.res, line.req?.lang, line.relang]).toEqual([{ path: 'new.wav' }, 'en', undefined])
})

test('typing a direction and undoing it restores the recording and its language', () => {
  const line: Line & { words?: string } = recorded('en')
  const audio = line.res
  const handlers: Record<string, (event: object) => void> = {}
  const field = {
    value: '',
    isConnected: true,
    addEventListener: (type: string, handler: (event: object) => void) => (handlers[type] = handler),
  }
  const context = editor({
    lines: () => [line],
    stale: () => (line.res = null),
    isW: () => false,
    updateRow: () => {},
    renderInspector: () => {},
    linesChanged: () => context.ttsBody(line),
    AbortController,
  })
  runInNewContext(cut(read('settings.js'), 'const composingWords', '// Suggestions may arrive'), context)
  context.bindWords(field, 0)
  field.value = 'softly'
  handlers.input({})
  expect(line.req?.lang).toBe('en')
  field.value = ''
  handlers.input({})
  expect(line.res).toBe(audio)
  expect([line.req?.lang, line.lang, line.relang]).toEqual(['de', undefined, 'en'])
})

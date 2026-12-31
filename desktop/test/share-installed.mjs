// Opens kakapo: links through Windows or Linux itself, with an app that its real installer put in place.
// For a disposable GitHub runner, from the repository root. Give the resources folder of the installed app:
//   node desktop/test/share-installed.mjs <resources>              cold and warm links, review, cancel, download
//   node desktop/test/share-installed.mjs <resources> --uninstall  last: the registration goes with the app
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { copyFileSync, existsSync, mkdirSync, mkdtempSync, openSync, readFileSync, renameSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join, resolve } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'

const windows = process.platform === 'win32'
assert(process.env.GITHUB_ACTIONS === 'true' && process.env.RUNNER_TEMP, 'Run this on a disposable GitHub runner.')
assert(windows || process.platform === 'linux')
const resources = resolve(process.argv[2])
const install = dirname(resources)
const program = join(install, windows ? 'Kakapo Preview.exe' : 'kakapo-desktop')
const address = 'https://raw.githubusercontent.com/xiaozealer/kakapo/main/docs/media/last-train.vsproj'
const link = url => 'kakapo://open?url=' + encodeURIComponent(url)
const other = link('https://example.org/other.vsproj?a=1&b=100%25')
const same = (a, b) => windows ? a.toLowerCase() === b.toLowerCase() : a === b

/** What the system would run for a link. Empty when nothing is registered. */
function registration() {
  if (windows) {
    const key = 'HKCU\\Software\\Classes\\kakapo\\shell\\open\\command'
    const { status, stdout } = spawnSync('reg', ['query', key, '/ve'], { encoding: 'utf8' })
    return status ? '' : /REG_SZ\s+(.*\S)/.exec(stdout)[1]
  }
  const { stdout: shown, error } = spawnSync('gio', ['mime', 'x-scheme-handler/kakapo'], { encoding: 'utf8', env: { ...process.env, LC_ALL: 'C' } })
  if (error) throw error
  const entry = /^Default application.*: (\S+\.desktop)$/m.exec(shown)?.[1]
  return entry ? /^Exec=(.*)$/m.exec(readFileSync(join('/usr/share/applications', entry), 'utf8'))[1] : ''
}
const registered = windows ? `"${program}" -- "%1"` : `"${program}" %U`

async function until(what, ready, seconds = 30) {
  const end = Date.now() + seconds * 1000
  for (;;) {
    const value = await ready()
    if (value) return value
    if (Date.now() > end) throw Error('Timed out: ' + what)
    await sleep(100)
  }
}

if (process.argv[3] === '--uninstall') {
  assert(same(registration(), registered), 'After the upgrades, links open: ' + registration())
  if (windows) execFileSync(join(install, 'Uninstall Kakapo Preview.exe'), ['/S'])
  else execFileSync('sudo', ['-n', 'apt-get', 'remove', '-y', 'kakapo-desktop'], { stdio: 'inherit' })
  // The Windows uninstaller continues in a copy of itself.
  await until('uninstall', () => !existsSync(program) && !registration(), 90)
  console.log('Kakapo links passed: the registration survived the upgrades and went with the app.')
  process.exit()
}
assert.equal(process.argv[3], undefined)
assert(same(registration(), registered), 'Links open: ' + registration())

const folder = mkdtempSync(join(process.env.RUNNER_TEMP, 'kakapo-links-'))
// Electron looks for app.asar before a folder named app.
const harness = join(resources, 'app')
const packaged = join(resources, 'app.asar')
const aside = join(resources, 'installed.asar')
const logFile = join(folder, 'log.jsonl')
const output = openSync(join(folder, 'output.txt'), 'a')
const entries = () => existsSync(logFile)
  ? readFileSync(logFile, 'utf8').split('\n').slice(0, -1).map(line => JSON.parse(line)) : []
const starts = () => entries().filter(entry => entry.start)
const downloads = () => entries().filter(entry => entry.download).length
const alive = pid => { try { process.kill(pid, 0); return true } catch { return false } }
const root = (...command) => execFileSync('sudo', ['-n', ...command])

function putHarness() {
  assert(existsSync(packaged) && !existsSync(harness) && !existsSync(aside), 'Not a fresh installation')
  const { extractFile } = createRequire(import.meta.url)('@electron/asar')
  // Electron takes the name, version and desktop entry from here, so keep those of the installed app.
  const manifest = JSON.parse(extractFile(packaged, 'package.json'))
  const staged = join(folder, 'app')
  mkdirSync(staged)
  writeFileSync(join(staged, 'package.json'), JSON.stringify({ ...manifest, main: 'main.cjs' }))
  writeFileSync(join(staged, 'config.json'), JSON.stringify({ folder }))
  copyFileSync(join(import.meta.dirname, 'share-installed-harness.cjs'), join(staged, 'main.cjs'))
  // Leave GitHub alone during the test.
  mkdirSync(join(folder, 'profile', 'Updates'), { recursive: true })
  writeFileSync(join(folder, 'profile', 'Updates', 'updates.json'), '{"automatic":false,"preview":false,"checked":0}')
  if (windows) {
    mkdirSync(harness)
    for (const name of ['package.json', 'config.json', 'main.cjs']) copyFileSync(join(staged, name), join(harness, name))
    renameSync(packaged, aside)
  } else {
    root('cp', '-r', staged, harness)
    root('mv', '-n', packaged, aside)
  }
}

async function removeHarness() {
  if (existsSync(aside)) {
    // Windows can hold the file for a moment after the last process has ended.
    if (windows) await until('app.asar', () => { try { renameSync(aside, packaged); return true } catch { return false } })
    else root('mv', '-n', aside, packaged)
  }
  if (existsSync(join(harness, 'config.json'))) {
    if (windows) rmSync(harness, { recursive: true, maxRetries: 20, retryDelay: 500 })
    else root('rm', '-r', '--', harness)
  }
  assert(existsSync(packaged) && !existsSync(harness), 'The installation was not restored')
}

function openLink(value) {
  const [command, args] = windows
    ? ['pwsh', ['-NoProfile', '-NonInteractive', '-Command', "$ErrorActionPreference = 'Stop'; Start-Process -FilePath $env:KAKAPO_TEST_LINK"]]
    : ['gio', ['open', value]]
  // The app inherits these on Linux, so a pipe would stay open for as long as it runs.
  return spawnSync(command, args, {
    env: { ...process.env, KAKAPO_TEST_LINK: value }, stdio: ['ignore', output, output], timeout: 30000
  }).status === 0
}

/** Open a link and return what the new process was given. */
async function launch(value) {
  const before = starts().length
  assert(openLink(value), 'The system could not open the link')
  const entry = await until('launch by the system', () => starts()[before], 90)
  assert(same(entry.program, program), entry.program)
  // Windows can insert the empty path slash. Both forms are part of the link contract.
  // Compare the encoded query byte for byte, even for deliberately invalid project URLs.
  const alternate = value.replace('kakapo://open?', 'kakapo://open/?')
  assert(entry.start.includes(value) || entry.start.includes(alternate), 'The link changed on the way: ' + entry.start.join(' '))
  return entry
}
async function warm(value) {
  const entry = await launch(value)
  await until('handover to the open app', () => !alive(entry.pid))
}

let commands = 0
async function run(target, code, seconds = 30) {
  const id = ++commands
  writeFileSync(join(folder, 'next.json'), JSON.stringify({ id, target, code }))
  renameSync(join(folder, 'next.json'), join(folder, 'command.json'))
  const answer = await until(code.slice(0, 80), () => entries().find(entry => entry.id === id), seconds)
  if (answer.error) throw Error(answer.error + ' in ' + code)
  return answer
}
const setup = async code => (await run('file:', code)).value
const studio = async code => (await run('https://127.0.0.1:', code)).value
const review = `(() => {
  const get = id => document.getElementById(id), sheet = get('pjlink')
  return sheet?.open ? get('pjlink-host').textContent + ' ' + get('pjlink-file').textContent : ''
})()`
const sample = 'raw.githubusercontent.com last-train.vsproj'
const projects = `fetch('/api/projects').then(r => r.json()).then(JSON.stringify)`
const passed = what => console.log('ok  ' + what)

async function exercise() {
  const first = await launch(link(address))
  await until('start window', async () => await setup("!document.forms[0].hidden && !document.getElementById('shared').hidden"))
  assert.equal(await setup("document.getElementById('sharedName').textContent"), 'raw.githubusercontent.com · last-train.vsproj')
  assert.equal((await run('file:', '1')).visible, true)
  assert((await run('https://127.0.0.1:', '1')).missing, 'A link must not start a workspace')
  passed('a cold link opens the start window and names the project')

  await setup('document.forms[0].requestSubmit()')
  await until('Studio', async () => {
    const error = (await run('file:', "document.getElementById('error').textContent")).value
    if (error) throw Error('Studio did not open: ' + error)
    return !(await run('https://127.0.0.1:', '1')).missing && await studio(review)
  }, 110)
  assert.equal(await studio(review), sample)
  assert.equal((await run('https://127.0.0.1:', '1')).visible, true)
  assert.equal(await studio('location.pathname + location.search + location.hash'), '/')
  // Native calls are refused while a fragment is left in the address.
  assert.equal(await studio("kakapoDesktop.updates({ action: 'status' }).then(() => 'answered', String)"), 'answered')
  const before = await studio(projects)
  await studio("window.sameTestPage = 'kept', 1")
  passed('the installed Studio asks about the project')

  await warm(other)
  await sleep(1000)
  assert.equal(await studio(review), sample, 'A second link must not replace the one under review')
  await studio("document.getElementById('pjlink-cancel').click()")
  assert.equal(await studio(review), '')
  assert.equal(downloads(), 0)
  assert.equal(await studio(projects), before)
  passed('a warm link leaves an open review alone, and Cancel downloads nothing')

  await warm(other)
  assert.equal(await until('review', () => studio(review)), 'example.org other.vsproj')
  await studio("document.getElementById('pjlink-cancel').click()")
  await warm(link('file:///etc/x.vsproj'))
  await until('refusal', () => entries().some(entry => entry.dialog?.includes('cannot be opened')))
  assert.equal(await studio(review), '')
  // A quote would end the argument in the registered Windows command. What follows must stay plain text.
  const count = starts().length
  if (openLink(other + '" --share-installed-injected --smoke-test "')) {
    const hostile = await until('launch', () => starts()[count], 15)
    await until('handover', () => !alive(hostile.pid))
    await sleep(1000)
    await studio("document.getElementById('pjlink').close()")
  } else console.log('    the system itself refused a link with a quote')
  assert(starts().every(entry => !entry.injected), 'A link added a switch')
  assert.equal(downloads(), 0)
  passed('bad links reach no page and add no switches')

  await warm(link(address))
  assert.equal(await until('review', () => studio(review)), sample)
  for (let attempt = 1; ; attempt++) {
    await studio("document.getElementById('pjlink-go').click()")
    // Closed by the import, or open again with a reason.
    const state = await until('download', () => studio(
      "!document.getElementById('pjlink').open ? 'opened' : !document.getElementById('pjlink-go').disabled && document.getElementById('pjlink-status').textContent"), 100)
    assert.equal(downloads(), attempt)
    if (state === 'opened') break
    console.log('    ' + state)
    assert(attempt < 3, 'The sample could not be downloaded')
    await sleep(5000)
  }
  const opened = JSON.parse(await until('project', () => studio(
    "PJ.p && pjShown() && document.querySelector('#pjtl .pj-clip') ? JSON.stringify([PJ.p.name, PJ.p.tracks.length]) : ''")))
  assert.equal(opened[1], 4, opened.join())
  assert.notEqual(await studio(projects), before)
  assert.equal(await studio('window.sameTestPage'), 'kept', 'The page was reloaded')
  passed(`after approval, ${opened[0]} opens with ${opened[1]} tracks in the same window`)

  await until('dialogs', async () => {
    await studio("document.querySelectorAll('dialog[open]').forEach(dialog => dialog.close())")
    return true
  })
  await run('https://127.0.0.1:', 'close')
  await until('save and quit', () => !alive(first.pid), 60)
  assert.equal(entries().find(entry => entry.pid === first.pid && 'exit' in entry)?.exit, 0)
  assert.equal(entries().filter(entry => entry.dialog).every(entry => entry.dialog.includes('cannot be opened')), true)
  passed('the app saves and closes')
}

try {
  putHarness()
  await exercise()
  console.log('Kakapo links passed: installed app, cold and warm, review, cancel and download.')
} catch (error) {
  // Only what this test did in its own temporary profile.
  console.error(entries().map(entry => JSON.stringify(entry)).join('\n'))
  console.error(readFileSync(join(folder, 'output.txt'), 'utf8').slice(-4000))
  console.error(error)
  process.exitCode = 1
} finally {
  for (const { pid } of starts()) if (alive(pid)) process.kill(pid)
  await until('exit', () => starts().every(({ pid }) => !alive(pid)), 20)
  // The next steps test the installation as it was shipped.
  await removeHarness()
}

// Test only. On a disposable runner, share-installed.mjs puts this in the place of an installed app's app.asar and moves
// that file back afterwards. It runs the same packaged app from there and lets the test press its buttons.
const { app, BrowserWindow, dialog } = require('electron')
const { appendFileSync, readFileSync, rmSync } = require('node:fs')
const { join } = require('node:path')

const { folder } = JSON.parse(readFileSync(join(__dirname, 'config.json'), 'utf8'))
const log = value => appendFileSync(join(folder, 'log.jsonl'), JSON.stringify({ pid: process.pid, ...value }) + '\n')
app.setPath('userData', join(folder, 'profile'))
Object.assign(process.env, {
  HF_HUB_OFFLINE: '1', HF_HOME: join(folder, 'hf'), KAKAPO_MODELS: join(folder, 'models'), KAKAPO_RUNTIMES: join(folder, 'runtimes')
})
log({ start: process.argv, program: process.execPath, injected: app.commandLine.hasSwitch('share-installed-injected') })
process.on('exit', code => log({ exit: code }))
dialog.showMessageBox = async (...args) => {
  log({ dialog: args.at(-1).message })
  return { response: args.at(-1).cancelId ?? 0 }
}
app.on('web-contents-created', (_event, page) => {
  // The app listens to other stages, and each stage has one listener.
  page.session.webRequest.onSendHeaders(({ url, method }) => {
    if (new URL(url).pathname === '/api/projects/open-shared') log({ download: method })
  })
})

let busy = false
setInterval(async () => {
  const windows = BrowserWindow.getAllWindows()
  if (busy || !windows.length) return // a second launch has no windows and only hands over its link
  busy = true
  const file = join(folder, 'command.json')
  try {
    let command
    try { command = JSON.parse(readFileSync(file, 'utf8')) } catch { return }
    rmSync(file)
    const { id, target, code } = command
    try {
      const win = windows.find(item => item.webContents.getURL().startsWith(target))
      if (!win) log({ id, missing: true })
      else if (code === 'close') { log({ id, value: true }); win.close() }
      else log({ id, value: await win.webContents.executeJavaScript(code), visible: win.isVisible() })
    } catch (error) { log({ id, error: String(error) }) }
  } finally { busy = false }
}, 50)

require(join(process.resourcesPath, 'installed.asar', 'out', 'main', 'index.js'))

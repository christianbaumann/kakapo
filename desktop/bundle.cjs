// electron-builder runs this after staging Electron and before signing or compression.
const { execFileSync } = require('node:child_process')
const { join } = require('node:path')
const { Arch } = require('electron-builder')

module.exports = ({ appOutDir, packager, electronPlatformName, arch }) => {
  if (electronPlatformName !== process.platform || Arch[arch] !== process.arch)
    throw Error('Build Kakapo on the target OS and architecture to include the right editor.')
  const expected = require('./builder.cjs').extraMetadata.version
  if (packager.appInfo.version !== expected)
    throw Error(`Electron is packaging ${packager.appInfo.version}, expected ${expected}.`)
  const resources = packager.getResourcesDir(appOutDir)
  execFileSync('uv', ['run', '--no-project', '--isolated', '--python', '3.13', join(__dirname, '../scripts/windows/bundle_editor.py'),
    join(resources, 'runtime'), packager.appInfo.version], { stdio: 'inherit' })
}

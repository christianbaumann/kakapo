import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createHash, generateKeyPairSync } from 'node:crypto'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { spawnSync } from 'node:child_process'
import { checkReceipt, findRelease, receiptName, sealDraft } from '../.github/scripts/release_plan.mjs'
import { signedFiles } from '../.github/scripts/sign_updates.mjs'
import { assetName, readManifest } from '../desktop/src/main/manifest.ts'

const { publicKey, privateKey } = generateKeyPairSync('ed25519')
const pem = privateKey.export({format: 'pem', type: 'pkcs8'})
const key = Buffer.from(publicKey.export({format: 'jwk'}).x, 'base64url').toString('base64')
const dmg = Buffer.from('disk image')
const digest = data => createHash('sha256').update(data).digest('hex')
const expected = {mac: digest(dmg), win32: digest('exe'), linux: digest('deb')}

function release(tag) {
  const assets = Object.entries(expected).map(([os, hash]) => ({
    name: os === 'mac' ? 'Kakapo-' + tag + '-macOS-arm64.dmg' : assetName(tag, os),
    size: os === 'mac' ? dmg.length : 3,
    digest: 'sha256:' + hash, state: 'uploaded'
  }))
  return {assets, tag_name: tag, body: 'Test & <notes> 🦜', prerelease: tag.includes('-'), draft: false}
}

for (const tag of ['v1.0.0-preview', 'v1.0.0-preview.2', 'v1.0.0']) {
  test('release signing matches both desktop readers for ' + tag, () => {
    const {manifest, appcast} = signedFiles(release(tag), tag, expected, dmg, pem, key)
    for (const os of ['win32', 'linux']) {
      const asset = readManifest(manifest, key, tag, os)
      assert.equal(asset.sha256, expected[os])
      assert.equal(asset.notes, release(tag).body)
    }
    assert.match(appcast, /Test &amp; &lt;notes&gt; 🦜/)
    assert.equal(appcast.includes('<sparkle:channel>preview'), tag.includes('-'))
    assert.throws(() => readManifest(manifest, key, 'v2.0.0', 'linux'), /manifest/)
    const envelope = JSON.parse(manifest)
    envelope.payload = Buffer.from('{}').toString('base64')
    assert.throws(() => readManifest(JSON.stringify(envelope), key, tag, 'linux'), /signature/)
  })
}

test('refuse unpublished, mixed, incomplete and modified releases', () => {
  const tag = 'v1.2.3'
  const data = release(tag)
  const sign = fields => signedFiles({...data, ...fields}, tag, expected, dmg, pem, key)
  assert.throws(() => sign({draft: true}))
  assert.throws(() => sign({prerelease: true}))
  assert.throws(() => sign({assets: data.assets.slice(1)}))
  assert.throws(() => sign({assets: [...data.assets, data.assets[1]]}))
  assert.throws(() => signedFiles(data, tag, expected, dmg, pem, 'wrong'))
  assert.throws(() => signedFiles(data, tag, expected, Buffer.from('changed'), pem, key))
  data.assets[1].digest = 'sha256:' + expected.linux
  assert.throws(() => sign({}))
})

const sparkle = process.env.SPARKLE_BIN
test('Sparkle verifies both the appcast and the DMG', {skip: !sparkle}, t => {
  const tag = 'v1.2.3-preview.4'
  const {appcast} = signedFiles(release(tag), tag, expected, dmg, pem, key)
  const dir = mkdtempSync(join(tmpdir(), 'test-kakapo-'))
  t.after(() => rmSync(dir, {recursive: true, force: true}))
  const xml = join(dir, 'feed.xml'), image = join(dir, 'Kakapo.dmg')
  const input = Buffer.from(privateKey.export({format: 'jwk'}).d, 'base64url').toString('base64')
  const verify = (...args) => spawnSync(join(sparkle, 'sign_update'), ['--ed-key-file', '-', '--verify', ...args], {input}).status
  writeFileSync(xml, appcast)
  writeFileSync(image, dmg)
  const signature = appcast.match(/sparkle:edSignature="([^"]+)"/)[1]
  assert.equal(verify(xml), 0)
  assert.equal(verify(image, signature), 0)
  writeFileSync(xml, appcast.replace('Test', 'Edit'))
  assert.notEqual(verify(xml), 0)
})

test('only a protected draft with the same four packages can skip a rebuild', () => {
  const tag = 'v2.0.1-preview.2'
  const context = {tag, repository: 'owner/project', id: '123', sha: 'a'.repeat(40)}
  const hashes = {...expected, setup: digest('elf')}
  const draft = {...release(tag), draft: true, id: 123}
  draft.assets.push({name: 'Kakapo-' + tag + '-Linux-x86_64-Setup', digest: 'sha256:' + hashes.setup, state: 'uploaded', size: 3})
  const signature = sealDraft(draft, context, hashes, privateKey)
  const asset = {id: 9, name: receiptName, state: 'uploaded', size: signature.length}
  const published = {...draft, draft: false, body: 'New notes', assets: [...draft.assets, asset]}
  const check = (r = {}, c = {}, k = key, sig = signature) =>
    checkReceipt({...published, ...r}, {...context, ...c}, k, id => { assert.equal(id, asset.id); return sig })
  assert.deepEqual(check(), hashes)
  assert.equal(check({draft: true}), false)
  assert.equal(check({prerelease: false}), false)
  assert.equal(check({id: 456}, {id: '456'}), false)
  assert.equal(check({}, {repository: 'someone/fork'}), false)
  assert.equal(check({}, {sha: 'b'.repeat(40)}), false)
  assert.equal(check({}, {tag: 'v9.9.9'}), false)
  assert.equal(check({}, {}, ''), false)
  assert.equal(check({}, {}, key, 'x'.repeat(86) + '=='), false)
  assert.equal(check({assets: draft.assets}), false)
  assert.equal(check({assets: [...published.assets, asset]}), false)
  assert.throws(() => checkReceipt(published, context, key, () => { throw Error('offline') }), /offline/)
  assert.throws(() => sealDraft(published, context, hashes, privateKey))
  for (const [i, file] of draft.assets.entries()) {
    const assets = [...published.assets]
    assets[i] = {...file, digest: 'sha256:' + digest('replaced')}
    assert.equal(check({assets}), false)
    assert.throws(() => sealDraft({...draft, assets}, context, hashes, privateKey))
    assert.equal(check({assets: assets.filter((_, j) => i !== j)}), false)
    assert.equal(check({assets: [...published.assets, file]}), false)
  }
})

// Exercise the actual Actions entry points with a local stand-in for gh. Both jobs run on Ubuntu.
test('a blank release ID seals a draft, publication reuses it and manual dispatch still rebuilds',
  {skip: process.platform === 'win32'}, t => {
    const dir = mkdtempSync(join(tmpdir(), 'kakapo-release-'))
    t.after(() => rmSync(dir, {recursive: true, force: true}))
    const tag = 'v1.2.3'
    const data = {...release(tag), id: 77, draft: true}
    data.assets.push({name: 'Kakapo-' + tag + '-Linux-x86_64-Setup', size: 3, state: 'uploaded', digest: 'sha256:' + digest('elf')})
    writeFileSync(join(dir, 'gh'), `#!/bin/sh
set -eu
test -z "\${KAKAPO_UPDATE_PRIVATE_KEY:-}"
case "$*" in
  "api repos/xiaozealer/kakapo/releases?per_page="*) test ! -f created || cat release.json ;;
  "api -X POST repos/xiaozealer/kakapo/releases "*draft=true*) touch created; cat release.json ;;
  "api repos/xiaozealer/kakapo/releases/77") cat release.json ;;
  "api -H Accept: application/octet-stream repos/xiaozealer/kakapo/releases/assets/9") cat kakapo-build.sig ;;
  "api -X DELETE repos/xiaozealer/kakapo/releases/assets/9") ;;
  "release download "*) printf 'disk image' > "$5" ;;
  "release upload "*)
    node -e '
      const fs = require("fs"), release = require("./release.json")
      for (const name of process.argv.slice(1)) {
        if (name === "--clobber") break
        const digest = "sha256:" + require("crypto").createHash("sha256").update(fs.readFileSync(name)).digest("hex")
        release.assets.push({name, digest, state: "uploaded"})
      }
      fs.writeFileSync("release.json", JSON.stringify(release))
    ' "$4" "$5" ;;
  *) exit 1 ;;
esac
`, {mode: 0o755})
    const env = {
      PATH: dir + ':' + process.env.PATH, TAG: tag, GITHUB_REPOSITORY: 'xiaozealer/kakapo', BUILD_SHA: 'a'.repeat(40),
      GITHUB_OUTPUT: join(dir, 'output'), KAKAPO_UPDATE_PUBLIC_KEY: key, TARGET_ID: '77', RELEASE_ID: ''
    }
    const run = (script, extra) => {
      writeFileSync(join(dir, 'release.json'), JSON.stringify(data))
      writeFileSync(env.GITHUB_OUTPUT, '')
      const path = fileURLToPath(new URL('../.github/scripts/' + script + '.mjs', import.meta.url))
      const result = spawnSync(process.execPath, [path], {cwd: dir, env: {...env, ...extra}, encoding: 'utf8'})
      assert.equal(result.status, 0, result.stderr)
      return readFileSync(env.GITHUB_OUTPUT, 'utf8')
    }
    assert.equal(run('release_plan'), 'id=77\nreuse=false\n')
    run('sign_updates', {KAKAPO_UPDATE_PRIVATE_KEY: pem, MAC: expected.mac, SETUP: digest('elf'), WINDOWS: expected.win32, LINUX: expected.linux})
    assert.equal(existsSync(join(dir, 'kakapo-appcast.xml')), false)
    data.assets.push({name: receiptName, id: 9, state: 'uploaded', size: 88})
    data.draft = false
    data.body = 'Final notes'
    env.RELEASE_ID = '77'
    assert.equal(run('release_plan', {REUSE_DRAFT: 'true'}), 'id=77\nreuse=true\n')
    run('sign_updates', {KAKAPO_UPDATE_PRIVATE_KEY: pem, REUSE: 'true'})
    const manifest = readFileSync(join(dir, 'kakapo-update.json'), 'utf8')
    assert.equal(readManifest(manifest, key, tag, 'win32').notes, data.body)
    assert.equal(run('release_plan', {REUSE_DRAFT: 'false'}), 'id=77\nreuse=false\n')
    data.assets.pop()
    assert.equal(run('release_plan', {REUSE_DRAFT: 'true'}), 'id=77\nreuse=false\n')
  })

test('use one draft per tag and reject ambiguous or already published targets', () => {
  const tag = 'v1.2.3'
  const draft = {id: 77, tag_name: tag, draft: true}
  const published = {...draft, draft: false}
  const find = (id, ...matches) => findRelease('owner/project', tag, id, () =>
    [{...draft, tag_name: 'v1.2.4'}, ...matches].map(r => JSON.stringify(r)).join('\n'))
  assert.equal(find(''), undefined)
  assert.equal(find('', draft), '77')
  assert.equal(find('77', published), '77')
  assert.throws(() => find('', published))
  assert.throws(() => find('77', draft))
  assert.throws(() => find('78', published))
  assert.throws(() => find('77', published, {...draft, id: 78}))
  assert.throws(() => find('', draft, {...draft, id: 78}))
})

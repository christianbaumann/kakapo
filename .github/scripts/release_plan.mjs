// Only a protected build can issue a receipt. A release author can edit notes
// and upload files, so neither the release body nor GitHub's hashes alone prove origin.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createPublicKey, sign, verify } from 'node:crypto'
import { appendFileSync } from 'node:fs'
import { pathToFileURL } from 'node:url'

export const receiptName = 'kakapo-build.sig'
export const gh = (...args) => execFileSync('gh', args, {encoding: 'utf8'})
export const releaseById = id => JSON.parse(gh('api', 'repos/' + process.env.GITHUB_REPOSITORY + '/releases/' + id))

const suffixes = {
  mac: 'macOS-arm64.dmg', setup: 'Linux-x86_64-Setup',
  win32: 'Windows-x64-Desktop-Experimental.exe', linux: 'Linux-x86_64-Desktop-Experimental.deb'
}

export function inventory(release, {repository, id, tag, sha}) {
  assert.equal(String(release.id), id)
  assert.equal(release.tag_name, tag)
  assert.equal(release.prerelease, tag.includes('-'))
  assert(repository && /^[a-f0-9]{40}$/.test(sha))
  const hashes = {}
  for (const [platform, suffix] of Object.entries(suffixes)) {
    const name = 'Kakapo-' + tag + '-' + suffix
    const matches = release.assets.filter(a => a.name === name)
    assert.equal(matches.length, 1, 'Missing or duplicate ' + name)
    const [asset] = matches
    assert(asset.state === 'uploaded' && Number.isSafeInteger(asset.size) && asset.size > 0)
    assert.match(asset.digest, /^sha256:[a-f0-9]{64}$/)
    hashes[platform] = asset.digest.slice(7)
  }
  // Domain separation keeps this signature unusable as an update, appcast or DMG.
  const bytes = Buffer.from('Kakapo build v1\0' + JSON.stringify([repository, id, tag, sha, hashes]))
  return {hashes, bytes}
}

export function sealDraft(release, context, expected, key) {
  assert.equal(release.draft, true)
  const {hashes, bytes} = inventory(release, context)
  assert.deepEqual(hashes, expected, 'Draft downloads differ from the build outputs')
  return sign(null, bytes, key).toString('base64')
}

export function checkReceipt(release, context, pinned, download) {
  const receipts = release.assets.filter(a => a.name === receiptName)
  if (!pinned || receipts.length !== 1 || release.draft !== false) return false
  const [asset] = receipts
  if (asset.size !== 88 || asset.state !== 'uploaded' || !Number.isSafeInteger(asset.id)) return false
  const encoded = download(asset.id) // A transport failure should stop the job, not replace the installers.
  try {
    if (!/^[A-Za-z0-9+/]{86}==$/.test(encoded)) return false
    const {bytes, hashes} = inventory(release, context)
    const key = createPublicKey({format: 'jwk', key: {
      kty: 'OKP', crv: 'Ed25519', x: Buffer.from(pinned, 'base64').toString('base64url')
    }})
    return verify(null, bytes, key, Buffer.from(encoded, 'base64')) && hashes
  } catch {
    return false
  }
}

export function receiptHashes(release, context, pinned) {
  return checkReceipt(release, context, pinned, id => gh('api', '-H', 'Accept: application/octet-stream',
    'repos/' + context.repository + '/releases/assets/' + id))
}

// gh release upload addresses a tag, which can match more than one draft.
// Resolve it unambiguously before any mutation and check all uploads by ID.
export function findRelease(repository, tag, publishedId, request = gh) {
  const path = 'repos/' + repository + '/releases'
  const lines = request('api', path + '?per_page=100', '--paginate', '--jq', '.[] | {id,tag_name,draft} | @json')
  const releases = lines.split('\n').filter(Boolean).map(line => JSON.parse(line)).filter(r => r.tag_name === tag)
  assert(releases.length <= 1, 'Multiple releases share this tag. Resolve duplicate drafts before continuing.')
  if (publishedId) {
    assert(releases.length === 1 && !releases[0].draft && String(releases[0].id) === publishedId,
      'Expected the published release ID')
    return publishedId
  }
  if (releases.length) {
    assert(releases[0].draft, 'This tag is already published. Specify the release ID to rebuild.')
    return String(releases[0].id)
  }
}

function createDraft(repository, tag) {
  const path = 'repos/' + repository + '/releases'
  const created = JSON.parse(gh('api', '-X', 'POST', path, '-f', 'tag_name=' + tag, '-f', 'name=Kakapo ' + tag,
    '-F', 'draft=true', '-F', 'generate_release_notes=true', '-F', 'prerelease=' + tag.includes('-')))
  return String(created.id)
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const {TAG: tag, RELEASE_ID, BUILD_SHA: sha, GITHUB_REPOSITORY: repository,
    KAKAPO_UPDATE_PUBLIC_KEY: pinned, REUSE_DRAFT, GITHUB_OUTPUT} = process.env
  const id = findRelease(repository, tag, RELEASE_ID) ?? createDraft(repository, tag)
  assert.match(id, /^[1-9][0-9]*$/)
  const release = releaseById(id)
  assert(release.tag_name === tag && release.draft === !RELEASE_ID && !release.immutable && release.prerelease === tag.includes('-'))
  const reuse = !!(RELEASE_ID && REUSE_DRAFT === 'true' && receiptHashes(release, {repository, id, tag, sha}, pinned))
  if (!reuse) {
    // Withdraw stale signatures once, before parallel workers start replacing downloads.
    for (const asset of release.assets) {
      if (['kakapo-appcast.xml', 'kakapo-update.json', receiptName].includes(asset.name)) {
        gh('api', '-X', 'DELETE', 'repos/' + repository + '/releases/assets/' + asset.id)
      }
    }
  }
  console.log(reuse ? 'Verified all four draft installers. Skipping packaging.' : 'Building all installers.')
  appendFileSync(GITHUB_OUTPUT, 'id=' + id + '\nreuse=' + reuse + '\n')
}

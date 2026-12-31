import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { runInNewContext } from 'node:vm'
import { delivery, describe, fragment, givenLink, projectAddress } from '../src/main/share.ts'

const read = name => readFileSync(new URL(name, import.meta.url), 'utf8')
const { accept, reject } = JSON.parse(read('../../tests/share_links.json'))

test('a link names one HTTPS project file and nothing else', () => {
  for (const { link, address, fragment: expected } of accept) {
    assert.equal(projectAddress(link), address, link)
    assert.equal(fragment(address), expected)
    // Agreeing with the platform's parser: same host, no credentials, no change of meaning.
    const url = new URL(address)
    assert.equal(url.protocol, 'https:')
    assert.equal(url.username + url.password + url.hash, '')
    assert.equal(url.host, /^https:\/\/([^/]+)/i.exec(address)[1].toLowerCase().replace(/:443$/, ''))
  }
  for (const link of [...reject, undefined, null, 7, {}, [accept[0].link]]) assert.equal(projectAddress(link), undefined, String(link))
})

test('the page is only ever given a fragment', () => {
  for (const { address, fragment: expected } of accept) {
    const seen = []
    runInNewContext(delivery(address), { location: { replace: value => seen.push(value) } }, { timeout: 1000 })
    assert.deepEqual(seen, [expected])
    assert.equal(decodeURIComponent(seen[0].slice('#open='.length)), address)
  }
})

test('a launch finds the link wherever Chromium leaves it', () => {
  const { link } = accept[0]
  assert.equal(givenLink(['Kakapo', '--allow-file-access-from-files', '--', link, '--smoke-test']), link)
  assert.equal(givenLink(['Kakapo', 'KAKAPO://run']), 'KAKAPO://run') // refused later, with a message
  assert.equal(givenLink([link, '--smoke-test']), undefined)
})

test('the start window shows the real host and escaped names', () => {
  assert.equal(describe('https://Example.org:8443/a/%E2%80%AEx.vsproj?token=secret/y.vsproj'), 'example.org:8443 · %E2%80%AEx.vsproj')
  const long = describe('https://good.example.' + 'a'.repeat(200) + '.evil.test/x.vsproj')
  assert.ok(long.startsWith('…') && long.includes('.evil.test · x.vsproj')) // the end of a host decides who it is
})

test('installers register the scheme, and Windows ends the options before the link', () => {
  const { build } = JSON.parse(read('../package.json'))
  assert.deepEqual(build.protocols.flatMap(item => item.schemes), ['kakapo'])
  const script = read('../' + build.nsis.include)
  assert.match(script, /shell\\open\\command" "" '"\$appExe" -- "%1"'/)
})

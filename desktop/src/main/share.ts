/** kakapo://open?url=<encodeURIComponent(address)>. A link only names a project file for the editor to offer.
 * Kept in step with src/kakapo/share_link.py and scripts/mac/ShareLink.swift by tests/share_links.json. */
export const scheme = 'kakapo:'
const longest = 2048
const link = /^kakapo:\/\/open\/?\?url=((?:[a-z0-9\-_.!~*'()]|%[0-9a-f]{2})+)$/i
// One plain grammar instead of a URL parser in each language, which would not all agree.
const project = /^https:\/\/[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?(?::443)?\/(?:[a-z0-9\-._~!$&'()*+,;=:@/]|%[0-9a-f]{2})*(?<!\/)\.vsproj(?:\?(?:[a-z0-9\-._~!$&'()*+,;=:@/?]|%[0-9a-f]{2})*)?$/i
const plain = /^[!-~]+$/

export function projectAddress(value: unknown): string | undefined {
  if (typeof value !== 'string' || value.length > 3 * longest + 32 || !plain.test(value)) return undefined
  const encoded = link.exec(value)?.[1]
  if (!encoded) return undefined
  let address
  try { address = decodeURIComponent(encoded) } catch { return undefined }
  return address.length <= longest && plain.test(address) && project.test(address) ? address : undefined
}

/** The link the system started this process with, checked or not. */
export function givenLink(argv: readonly string[]) {
  return argv.slice(1).find(value => value.toLowerCase().startsWith(scheme))
}

export function fragment(address: string) { return '#open=' + encodeURIComponent(address) }

/** Only the fragment changes, so the open page and its unsaved work stay. The encoded text cannot end the string. */
export function delivery(address: string) { return `location.replace(${JSON.stringify(fragment(address))})` }

/** Host and file as written. Escapes stay visible, so a name cannot reverse or hide part of itself. */
export function describe(address: string) {
  const [, host, path] = /^https:\/\/([^/]+)([^?]*)/i.exec(address)!
  const shorten = (text: string, keep: number) => text.length > keep ? '…' + text.slice(-keep) : text
  return shorten(host.toLowerCase(), 80) + ' · ' + shorten(path.slice(path.lastIndexOf('/') + 1), 60)
}

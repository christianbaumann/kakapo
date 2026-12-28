import { expect, it } from 'vitest'
import { pinSkill, skillFields, type Skill } from '../../api/skills'
import { searchSkills, skillCommand } from './skillPicker'

const studio: Skill = {
  name: 'cut-quiet',
  title: 'Cut quiet',
  origin: 'studio',
  source: 'studio',
  enabled: true,
  id: 'studio:cut-quiet',
  revision: 'a'.repeat(64),
  description: 'Podcast cleanup',
  when: '',
  markdown: 'private guidance',
  needs: [],
  warnings: [],
}
const copy: Skill = { ...studio, source: 'user', origin: 'user', id: 'user:abc', enabled: false }
const plugin: Skill = {
  ...studio,
  name: 'remove-noise',
  source: 'plugin',
  origin: 'studio.music',
  id: 'plugin:studio.music:remove-noise',
  enabled: false,
}
const all = [studio, copy, plugin]
it('keeps slash selection separate from the draft and leaves ordinary paths alone', () => {
  expect(skillCommand('/skills', all)).toEqual({ query: '', message: '' })
  expect(skillCommand('/', all)).toEqual({ query: '', message: '' })
  expect(skillCommand('/cut-quiet Edit this.\nKeep the end.', all)).toEqual({
    query: 'cut-quiet',
    message: 'Edit this.\nKeep the end.',
  })
  for (const input of [
    '/cut-quiet/a.wav',
    '/cut-quiet.md',
    '/Users/name/Sound.mp3',
    '/ /etc',
    '/unknown Keep this',
    'say /skills',
  ])
    expect(skillCommand(input, all)).toBeUndefined()
})
it('search lists every source and disabled copy, preserving same-name choices', () => {
  expect(searchSkills(all, 'cut-quiet')).toEqual([studio, copy])
  expect(searchSkills(all, 'PODCAST')).toEqual(all)
  expect(searchSkills(all, 'studio.music')).toEqual([plugin])
})
it('never includes Markdown in the pin and sends only the reviewed ID and revision', () => {
  const pin = pinSkill(studio)
  expect(pin).not.toHaveProperty('markdown')
  expect(skillFields(pin)).toEqual({ skill_id: studio.id, skill_revision: studio.revision })
  expect(skillFields()).toEqual({})
})

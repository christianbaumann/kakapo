import { request } from '../features/assistant/protocol'

export interface Skill {
  id: string
  revision: string
  name: string
  title: string
  source: 'studio' | 'user' | 'plugin'
  origin: string
  listing?: { id: string; version: string; repository: string; revision: string; sha256: string } | null
  description: string
  when: string
  enabled: boolean
  markdown: string
  needs: { id: string; status: 'ready' | 'unknown' | 'unavailable' }[]
  warnings: string[]
}

export type SkillPin = Pick<Skill, 'id' | 'name' | 'title' | 'revision' | 'source' | 'origin'>
export type SkillChange =
  | { action: 'import'; markdown: string; preview_token?: string }
  | { action: 'enable' | 'disable' | 'remove'; id: string; revision: string }

export async function getSkills(signal?: AbortSignal): Promise<Skill[]> {
  return (await request<{ skills: Skill[] }>('/skills', undefined, signal, '/api')).skills
}

export function changeSkill(change: SkillChange) {
  return request<{ skills: Skill[]; id: string }>('/skills', change, undefined, '/api')
}

// Pin only the reviewed revision. The server resolves the text and checks enablement every time.
export function pinSkill({ id, revision, name, title, source, origin }: Skill): SkillPin {
  return { id, revision, name, title, source, origin }
}

export function skillSource(skill: SkillPin, ui: (en: string, zh: string) => string) {
  if (skill.source === 'studio') return ui('Built-in', '内置')
  if (skill.source === 'plugin') return ui('Plugin', '插件') + ' · ' + skill.origin
  return ui('My skills', '我的技能')
}

export function skillFields(skill?: SkillPin) {
  return skill ? { skill_id: skill.id, skill_revision: skill.revision } : {}
}

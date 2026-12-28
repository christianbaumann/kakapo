import type { Skill } from '../../api/skills'

// Slash aliases prepare a draft. They never select or send on the user's behalf.
// Resolve names against the whole library, including collisions and disabled entries.
export function skillCommand(text: string, skills: Skill[]) {
  const match = /^\/(skills?|[a-z][a-z0-9-]{1,40})?(?:\s+([\s\S]*))?$/.exec(text.trim())
  if (!match) return
  const [, name, message = ''] = match
  if (!name && message) return
  if (!name || name === 'skill' || name === 'skills') return { query: '', message }
  if (skills.some((skill) => skill.name === name)) return { query: name, message }
}

export function searchSkills(skills: Skill[], query: string) {
  const term = query.trim().toLowerCase()
  if (!term) return skills
  const exact = skills.filter((s) => s.name === term)
  return exact.length
    ? exact
    : skills.filter((s) =>
        [s.name, s.title, s.description, s.origin].some((v) => v.toLowerCase().includes(term)),
      )
}

export function exportSkill(skill: Skill) {
  const file = document.createElement('a')
  const url = URL.createObjectURL(new Blob([skill.markdown], { type: 'text/markdown;charset=utf-8' }))
  file.download = skill.name + '.md'
  file.href = url
  document.body.append(file)
  try {
    file.click()
  } finally {
    file.remove()
    window.setTimeout(() => URL.revokeObjectURL(url), 30_000)
  }
}

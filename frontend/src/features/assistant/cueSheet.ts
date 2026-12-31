// A local cue sheet can direct the mix. It cannot choose a renderer, pass
// evidence or grants, or replace a picture or a project revision.
const numbers = new Set([
  'end_s',
  'peak_s',
  'within_s',
  'importance',
  'pan',
  'seed',
  'take',
  'source_in_s',
  'source_duration_s',
  'duration_s',
  'speed',
  'highpass_hz',
  'lowpass_hz',
  'space',
  'drive',
  'gain_db',
  'level_db',
  'fade_in_s',
  'fade_out_s',
])
export interface DirectedCue {
  [key: string]: string | number
  id: string
  sound: string
  at_s: number
  basis: 'requested'
}
export function directedCues(text: string, picture: string, duration: number): DirectedCue[] {
  const data = JSON.parse(text)
  if (
    !picture ||
    data?.picture !== picture ||
    !Array.isArray(data.cues) ||
    !data.cues.length ||
    data.cues.length > 512
  )
    throw new Error('sheet')
  const ids = new Set<string>()
  return data.cues.map((row: Record<string, unknown>) => {
    const { id, at_s, sound } = row
    if (
      typeof id !== 'string' ||
      !id.trim() ||
      id.length > 80 ||
      ids.has(id) ||
      typeof sound !== 'string' ||
      !sound.trim() ||
      sound.length > 400 ||
      typeof at_s !== 'number' ||
      !Number.isFinite(at_s) ||
      at_s < 0 ||
      at_s >= duration
    )
      throw new Error('cue')
    ids.add(id)
    const cue: DirectedCue = { id, at_s, sound, basis: 'requested' }
    // The action schema validates all treatment-specific bounds and combinations.
    for (const [key, value] of Object.entries(row)) {
      if (key === 'lane' || key === 'name') {
        if (typeof value !== 'string') throw new Error('label')
        cue[key] = value
      } else if (numbers.has(key)) {
        if (typeof value !== 'number' || !Number.isFinite(value)) throw new Error('parameter')
        cue[key] = value
      }
    }
    return cue
  })
}

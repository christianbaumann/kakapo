import { shallowRef } from 'vue'
import type { SceneLine } from '../chapters/scenePlan'
import type { Context } from './protocol'

export interface Usage {
  requests: number
  tokens: number
  estimated: boolean
  maxRequests: number
  maxTokens: number
}
export interface Listing {
  ticket: string
  models: string[]
  requests: number
  tokens: number
}
export interface Active {
  provider: string
  model: string
  project?: string
  label: string
  usage: Usage
}
export const cloud = shallowRef<Active>()
export function onThisComputer() {
  return ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
}
let activeTicket = ''

async function post<T>(route: string, ticket = '', body?: object, key?: string): Promise<T> {
  const response = await fetch('/api/assistant/cloud/' + route, {
    method: 'POST',
    redirect: 'error',
    cache: 'no-store',
    keepalive: route === 'stop',
    headers: {
      ...(key ? { 'X-Kakapo-Provider-Key': key } : {}),
      ...(ticket ? { 'X-Kakapo-Chat': ticket } : {}),
      ...(body && { 'Content-Type': 'application/json' }),
    },
    body: body && JSON.stringify(body),
  })
  const value = await response.json()
  if (!response.ok)
    throw new Error(typeof value.detail === 'string' ? value.detail : 'Check the connection.')
  return value
}

export const listModels = (provider: string, key: string) =>
  post<Listing>('models?provider=' + encodeURIComponent(provider), '', undefined, key)

export function discard(ticket: string) {
  if (ticket) void post('stop', ticket).catch(() => {})
}

export function disconnect() {
  const ticket = activeTicket
  activeTicket = ''
  cloud.value = undefined
  discard(ticket)
}

export async function approve(listing: Listing, model: string, context: Context) {
  return post<Usage>('start', listing.ticket, {
    context,
    model,
    accepted: true,
    requests: listing.requests,
    tokens: listing.tokens,
  })
}

export function activate(ticket: string, selected: Active) {
  disconnect()
  activeTicket = ticket
  cloud.value = selected
}

export function refreshUsage() {
  const ticket = activeTicket
  const selected = cloud.value
  if (!ticket || !selected) return
  void post<Usage>('usage', ticket)
    .then((usage) => {
      if (ticket === activeTicket && selected === cloud.value) cloud.value = { ...selected, usage }
    })
    .catch(() => {})
}

// Only explicit assistant turns carry the capability. No generic API defaults,
// local storage, URL parameters, streaming URLs or exported chat state.
export async function withCloud<T extends { cloudUsage?: Usage }>(ask: (ticket: string) => Promise<T>) {
  const ticket = activeTicket
  try {
    const result = await ask(ticket)
    if (ticket && ticket === activeTicket && cloud.value && result.cloudUsage)
      cloud.value = { ...cloud.value, usage: result.cloudUsage }
    return result
  } catch (error) {
    if (ticket && ticket === activeTicket) refreshUsage()
    throw error
  }
}

export interface DirectionReview {
  token: string
  lines: SceneLine[]
  reserved: number
  cloudUsage: Usage
}
export interface DirectionResult {
  key?: string
  cast?: { role: string; description: string }[]
  cloudUsage: Usage
}
export const reviewDirection = (body: object) =>
  withCloud((ticket) => post<DirectionReview>('direction/review', ticket, body))
export const sendDirection = (token: string) =>
  withCloud((ticket) => post<DirectionResult>('direction/send', ticket, { token, accepted: true }))

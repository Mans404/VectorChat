/**
 * One fetch wrapper for the whole app.
 *
 * - keeps the access token and the refresh token in localStorage
 * - on a 401 it refreshes once and retries the request exactly once
 * - concurrent 401s share a single refresh: the refresh token is rotated by the API, so two refreshes
 *   racing on the same token would revoke each other and sign the user out
 * - when the refresh fails the tokens are cleared and the session ends
 */
import type { TokenResponse } from './types'

const BASE_URL = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, '') ?? '/api'

const ACCESS_KEY = 'vectorchat.access_token'
const REFRESH_KEY = 'vectorchat.refresh_token'

export type Tokens = { access: string; refresh: string }

export class ApiError extends Error {
  readonly status: number
  readonly signal: string | null
  readonly payload: unknown

  constructor(status: number, signal: string | null, payload: unknown = null) {
    super(signal ?? `HTTP ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.signal = signal
    this.payload = payload
  }
}

function storage(): Storage | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage
  } catch {
    return null
  }
}

function read(key: string): string | null {
  const store = storage()
  if (!store) return null
  try {
    return store.getItem(key)
  } catch {
    return null
  }
}

function write(key: string, value: string | null): void {
  const store = storage()
  if (!store) return
  try {
    if (value === null) store.removeItem(key)
    else store.setItem(key, value)
  } catch {
    /* a full or blocked storage must not break the app */
  }
}

let tokens: Tokens | null = (() => {
  const access = read(ACCESS_KEY)
  const refresh = read(REFRESH_KEY)
  return access && refresh ? { access, refresh } : null
})()

type Listener = (next: Tokens | null) => void
const listeners = new Set<Listener>()

export function subscribeToTokens(listener: Listener): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function getTokens(): Tokens | null {
  return tokens
}

export function storeTokens(next: Tokens | null): void {
  tokens = next
  write(ACCESS_KEY, next?.access ?? null)
  write(REFRESH_KEY, next?.refresh ?? null)
  for (const listener of listeners) listener(next)
}

function url(path: string): string {
  return `${BASE_URL}${path}`
}

async function readPayload(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

function signalFrom(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object') return null
  const body = payload as { signal?: unknown; detail?: unknown }
  if (typeof body.signal === 'string') return body.signal
  // FastAPI raises HTTPException for the gate failures, which arrive as {"detail": "admin_only"} and friends
  if (typeof body.detail === 'string') return body.detail
  return null
}

let refreshInFlight: Promise<boolean> | null = null

export function refreshSession(): Promise<boolean> {
  if (!refreshInFlight) {
    refreshInFlight = performRefresh().finally(() => {
      refreshInFlight = null
    })
  }
  return refreshInFlight
}

async function performRefresh(): Promise<boolean> {
  const current = tokens
  if (!current?.refresh) return false

  let response: Response
  try {
    response = await fetch(url('/v1/auth/refresh'), {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({ refresh_token: current.refresh }),
    })
  } catch {
    return false
  }

  if (!response.ok) {
    storeTokens(null)
    return false
  }

  const payload = (await readPayload(response)) as TokenResponse | null
  if (!payload?.access_token || !payload?.refresh_token) {
    storeTokens(null)
    return false
  }

  storeTokens({ access: payload.access_token, refresh: payload.refresh_token })
  return true
}

export type RequestOptions = {
  method?: 'GET' | 'POST' | 'DELETE'
  body?: unknown
  /** false for the login, register and logout calls, which carry no bearer token */
  auth?: boolean
  /** false after a refresh, so a second 401 cannot loop */
  retryOnUnauthorized?: boolean
  signal?: AbortSignal
}

export async function apiFetch<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, auth = true, retryOnUnauthorized = true, signal } = options

  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (auth && tokens) headers.Authorization = `Bearer ${tokens.access}`

  let response: Response
  try {
    response = await fetch(url(path), {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if ((error as Error)?.name === 'AbortError') throw error
    throw new ApiError(0, 'network_error')
  }

  if (response.status === 401 && auth && retryOnUnauthorized && tokens?.refresh) {
    const refreshed = await refreshSession()
    if (!refreshed) throw new ApiError(401, 'session_expired')
    return apiFetch<T>(path, { ...options, retryOnUnauthorized: false })
  }

  const payload = await readPayload(response)
  if (!response.ok) throw new ApiError(response.status, signalFrom(payload), payload)
  return payload as T
}

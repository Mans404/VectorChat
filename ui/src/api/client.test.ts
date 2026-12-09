import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

class MemoryStorage implements Storage {
  private map = new Map<string, string>()

  get length() {
    return this.map.size
  }

  clear() {
    this.map.clear()
  }

  getItem(key: string) {
    return this.map.has(key) ? (this.map.get(key) as string) : null
  }

  key(index: number) {
    return Array.from(this.map.keys())[index] ?? null
  }

  removeItem(key: string) {
    this.map.delete(key)
  }

  setItem(key: string, value: string) {
    this.map.set(key, value)
  }
}

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

const TOKENS = {
  access_token: 'new-access',
  refresh_token: 'new-refresh',
  token_type: 'bearer',
  expires_in: 1200,
  refresh_expires_in: 1209600,
  signal: 'refresh_success',
}

type Recorded = { url: string; authorization?: string }

function installFetch(handler: (call: Recorded) => Response) {
  const calls: Recorded[] = []
  const mock = vi.fn(async (input: unknown, init?: RequestInit) => {
    const headers = (init?.headers ?? {}) as Record<string, string>
    const call = { url: String(input), authorization: headers.Authorization }
    calls.push(call)
    return handler(call)
  })
  vi.stubGlobal('fetch', mock)
  return calls
}

async function loadClient() {
  vi.resetModules()
  return await import('./client')
}

describe('apiFetch', () => {
  beforeEach(() => {
    vi.stubGlobal('localStorage', new MemoryStorage())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('refreshes once on a 401 and retries the request with the new token', async () => {
    const client = await loadClient()
    client.storeTokens({ access: 'old-access', refresh: 'old-refresh' })

    const calls = installFetch(({ url, authorization }) => {
      if (url.endsWith('/v1/auth/refresh')) return jsonResponse(TOKENS)
      if (authorization === 'Bearer old-access') return jsonResponse({ detail: 'invalid_or_expired_token' }, 401)
      return jsonResponse({ signal: 'answer_generation_success', answer: 'الإجابة', full_prompt: null, chat_history: [] })
    })

    const result = await client.apiFetch<{ answer: string }>('/v1/nlp/index/answer/1', {
      method: 'POST',
      body: { text: 'سؤال' },
    })

    expect(result.answer).toBe('الإجابة')
    expect(calls.filter((call) => call.url.endsWith('/v1/auth/refresh'))).toHaveLength(1)
    expect(calls.filter((call) => call.url.endsWith('/v1/nlp/index/answer/1'))).toHaveLength(2)
    expect(calls[2].authorization).toBe('Bearer new-access')
    expect(client.getTokens()).toEqual({ access: 'new-access', refresh: 'new-refresh' })
  })

  it('shares a single refresh across concurrent 401s', async () => {
    const client = await loadClient()
    client.storeTokens({ access: 'old-access', refresh: 'old-refresh' })

    const calls = installFetch(({ url, authorization }) => {
      if (url.endsWith('/v1/auth/refresh')) return jsonResponse(TOKENS)
      if (authorization === 'Bearer old-access') return jsonResponse({ detail: 'invalid_or_expired_token' }, 401)
      return jsonResponse({ signal: 'ok' })
    })

    const [first, second] = await Promise.all([
      client.apiFetch<{ signal: string }>('/v1/me/projects'),
      client.apiFetch<{ signal: string }>('/v1/admin/users'),
    ])

    expect(first.signal).toBe('ok')
    expect(second.signal).toBe('ok')
    expect(calls.filter((call) => call.url.endsWith('/v1/auth/refresh'))).toHaveLength(1)
  })

  it('clears the session and reports session_expired when the refresh is refused', async () => {
    const client = await loadClient()
    client.storeTokens({ access: 'old-access', refresh: 'old-refresh' })

    installFetch(({ url }) =>
      url.endsWith('/v1/auth/refresh')
        ? jsonResponse({ signal: 'invalid_refresh_token' }, 401)
        : jsonResponse({ detail: 'invalid_or_expired_token' }, 401),
    )

    await expect(client.apiFetch('/v1/me/projects')).rejects.toMatchObject({
      status: 401,
      signal: 'session_expired',
    })
    expect(client.getTokens()).toBeNull()
  })

  it('does not refresh for a call that carries no token (login)', async () => {
    const client = await loadClient()

    const calls = installFetch(() => jsonResponse({ signal: 'invalid_credentials' }, 401))

    await expect(
      client.apiFetch('/v1/auth/login', { method: 'POST', body: {}, auth: false }),
    ).rejects.toMatchObject({ status: 401, signal: 'invalid_credentials' })

    expect(calls).toHaveLength(1)
    expect(client.getTokens()).toBeNull()
  })

  it('reads the FastAPI detail field as the signal', async () => {
    const client = await loadClient()
    client.storeTokens({ access: 'access', refresh: 'refresh' })

    installFetch(() => jsonResponse({ detail: 'admin_only' }, 403))

    await expect(client.apiFetch('/v1/admin/users')).rejects.toMatchObject({
      status: 403,
      signal: 'admin_only',
    })
    expect(client.getTokens()).not.toBeNull()
  })

  it('keeps the tokens in storage and clears them on sign out', async () => {
    const client = await loadClient()
    client.storeTokens({ access: 'a1', refresh: 'r1' })

    expect(localStorage.getItem('vectorchat.access_token')).toBe('a1')
    expect(localStorage.getItem('vectorchat.refresh_token')).toBe('r1')

    client.storeTokens(null)

    expect(localStorage.getItem('vectorchat.access_token')).toBeNull()
    expect(localStorage.getItem('vectorchat.refresh_token')).toBeNull()
  })

  it('reports a network failure as status 0 instead of throwing a raw TypeError', async () => {
    const client = await loadClient()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => {
        throw new TypeError('Failed to fetch')
      }),
    )

    await expect(client.apiFetch('/v1/me/projects')).rejects.toMatchObject({
      status: 0,
      signal: 'network_error',
    })
  })
})

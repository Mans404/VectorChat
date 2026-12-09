import { apiFetch } from './client'
import type { RegisterResponse, TokenResponse } from './types'

export function loginRequest(email: string, password: string) {
  return apiFetch<TokenResponse>('/v1/auth/login', {
    method: 'POST',
    body: { email, password },
    auth: false,
  })
}

export function registerRequest(email: string, password: string) {
  return apiFetch<RegisterResponse>('/v1/auth/register', {
    method: 'POST',
    body: { email, password },
    auth: false,
  })
}

/** Revokes one refresh token. The API answers 200 even for an unknown token, so this is safe to call twice. */
export function logoutRequest(refreshToken: string) {
  return apiFetch<{ signal: string; revoked: number }>('/v1/auth/logout', {
    method: 'POST',
    body: { refresh_token: refreshToken },
    auth: false,
  })
}

export type AccessClaims = {
  sub?: string
  email?: string
  iat?: number
  exp?: number
}

/** Reads the payload of a JWT without verifying it. The API is the only thing that trusts a token. */
export function readAccessClaims(token: string | null | undefined): AccessClaims | null {
  if (!token) return null
  const parts = token.split('.')
  if (parts.length < 2) return null
  try {
    const padded = parts[1].replace(/-/g, '+').replace(/_/g, '/')
    const binary = atob(padded.padEnd(padded.length + ((4 - (padded.length % 4)) % 4), '='))
    const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0))
    return JSON.parse(new TextDecoder().decode(bytes)) as AccessClaims
  } catch {
    return null
  }
}

export function emailFromToken(token: string | null | undefined): string | null {
  return readAccessClaims(token)?.email ?? null
}

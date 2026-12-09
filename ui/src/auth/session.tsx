import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { getTokens, storeTokens, subscribeToTokens } from '../api/client'
import { loginRequest, logoutRequest, registerRequest } from '../api/auth'
import { listProjects } from '../api/admin'
import { emailFromToken } from '../lib/jwt'

export type SessionStatus = 'loading' | 'signedOut' | 'signedIn'

type SessionValue = {
  status: SessionStatus
  email: string
  isAdmin: boolean
  signIn: (email: string, password: string) => Promise<void>
  signUp: (email: string, password: string) => Promise<void>
  signOut: () => Promise<void>
}

const SessionContext = createContext<SessionValue | null>(null)

export function SessionProvider({ children }: { children: ReactNode }) {
  const [tokens, setTokens] = useState(() => getTokens())
  const [isAdmin, setIsAdmin] = useState(false)
  const [checked, setChecked] = useState(false)

  useEffect(
    () =>
      subscribeToTokens((next) => {
        setTokens(next)
        setChecked(false)
      }),
    [],
  )

  const accessToken = tokens?.access ?? null

  // There is no "who am I" route, and the access token carries no admin claim, so the cheapest admin-only
  // call decides it: 200 means admin, 403 admin_only means not.
  useEffect(() => {
    if (!accessToken) {
      setIsAdmin(false)
      setChecked(true)
      return
    }

    let cancelled = false
    setChecked(false)
    listProjects(1, 1)
      .then(() => {
        if (!cancelled) setIsAdmin(true)
      })
      .catch(() => {
        if (!cancelled) setIsAdmin(false)
      })
      .finally(() => {
        if (!cancelled) setChecked(true)
      })

    return () => {
      cancelled = true
    }
  }, [accessToken])

  const signIn = useCallback(async (email: string, password: string) => {
    const response = await loginRequest(email, password)
    storeTokens({ access: response.access_token, refresh: response.refresh_token })
  }, [])

  const signUp = useCallback(
    async (email: string, password: string) => {
      await registerRequest(email, password)
      await signIn(email, password)
    },
    [signIn],
  )

  const signOut = useCallback(async () => {
    const current = getTokens()
    try {
      if (current?.refresh) await logoutRequest(current.refresh)
    } catch {
      /* a failed revoke must not trap the user in the app */
    } finally {
      storeTokens(null)
    }
  }, [])

  const value = useMemo<SessionValue>(() => {
    const status: SessionStatus = !accessToken ? 'signedOut' : checked ? 'signedIn' : 'loading'
    return {
      status,
      email: emailFromToken(accessToken) ?? '',
      isAdmin: Boolean(accessToken) && isAdmin,
      signIn,
      signUp,
      signOut,
    }
  }, [accessToken, checked, isAdmin, signIn, signOut, signUp])

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (!value) throw new Error('useSession must be used inside SessionProvider')
  return value
}

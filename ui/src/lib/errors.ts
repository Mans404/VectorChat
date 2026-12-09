import { ApiError } from '../api/client'
import type { Translator } from '../i18n/language'

/** Turns whatever the API answered into one sentence the user can act on. */
export function describeError(error: unknown, t: Translator): string {
  if (error instanceof ApiError) {
    switch (error.signal) {
      case 'invalid_credentials':
        return t('error.invalidCredentials')
      case 'email_already_registered':
        return t('error.emailTaken')
      case 'session_expired':
      case 'invalid_refresh_token':
      case 'not_authenticated':
      case 'invalid_or_expired_token':
        return t('error.sessionExpired')
      case 'admin_only':
        return t('error.adminOnly')
      case 'project_not_found':
        return t('error.projectNotFound')
      case 'answer_generation_failed':
        return t('error.answerFailed')
      case 'network_error':
        return t('error.network')
      default:
        break
    }
    if (error.status === 422) return t('error.validation')
    if (error.status === 401) return t('error.sessionExpired')
    if (error.status === 0) return t('error.network')
  }
  return t('error.generic')
}

/** The search route answers 404 no_results_found when nothing matched, which is not an error to show. */
export function isNoResults(error: unknown): boolean {
  return error instanceof ApiError && error.signal === 'no_results_found'
}

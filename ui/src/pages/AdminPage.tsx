import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Alert, Spinner } from '../components/ui'
import { useSession } from '../auth/session'
import { useI18n } from '../i18n/language'
import { assignProject, listProjects, listUserProjects, listUsers, revokeProject } from '../api/admin'
import type { AdminProject, AdminUser } from '../api/types'
import type { StringKey } from '../i18n/strings'
import { describeError } from '../lib/errors'
import { formatDate } from '../lib/format'

type Notice = { tone: 'ok' | 'warn'; key: StringKey; vars?: Record<string, string | number> }

export default function AdminPage() {
  const { t, lang } = useI18n()
  const { isAdmin } = useSession()

  const [users, setUsers] = useState<AdminUser[]>([])
  const [projects, setProjects] = useState<AdminProject[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<unknown>(null)

  const [openUserId, setOpenUserId] = useState<number | null>(null)
  const [assigned, setAssigned] = useState<number[] | null>(null)
  const [accessError, setAccessError] = useState<unknown>(null)
  const [assignInput, setAssignInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)

  useEffect(() => {
    let cancelled = false
    setLoading(true)
    setLoadError(null)
    Promise.all([listUsers(), listProjects()])
      .then(([usersResponse, projectsResponse]) => {
        if (cancelled) return
        setUsers(usersResponse.users)
        setProjects(projectsResponse.projects)
      })
      .catch((err) => {
        if (!cancelled) setLoadError(err)
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const loadAccess = useCallback(async (userId: number) => {
    setAssigned(null)
    setAccessError(null)
    try {
      const response = await listUserProjects(userId)
      setAssigned(response.projects)
    } catch (err) {
      setAccessError(err)
    }
  }, [])

  function toggleUser(user: AdminUser) {
    setNotice(null)
    setAssignInput('')
    if (openUserId === user.user_id) {
      setOpenUserId(null)
      setAssigned(null)
      return
    }
    setOpenUserId(user.user_id)
    void loadAccess(user.user_id)
  }

  async function onAssign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (openUserId === null || busy) return
    const projectId = Number(assignInput)
    if (!Number.isInteger(projectId) || projectId < 1) {
      setNotice({ tone: 'warn', key: 'notice.invalidId' })
      return
    }

    setBusy(true)
    setNotice(null)
    try {
      const response = await assignProject(openUserId, projectId)
      if (!response.project_exists) {
        setNotice({ tone: 'warn', key: 'notice.assignedMissingProject', vars: { id: projectId } })
      } else if (response.already_assigned) {
        setNotice({ tone: 'ok', key: 'notice.alreadyAssigned', vars: { id: projectId } })
      } else {
        setNotice({ tone: 'ok', key: 'notice.assigned', vars: { id: projectId } })
      }
      setAssignInput('')
      await loadAccess(openUserId)
    } catch (err) {
      setAccessError(err)
    } finally {
      setBusy(false)
    }
  }

  async function onRevoke(projectId: number) {
    if (openUserId === null || busy) return
    setBusy(true)
    setNotice(null)
    try {
      const response = await revokeProject(openUserId, projectId)
      setNotice(
        response.revoked > 0
          ? { tone: 'ok', key: 'notice.revoked', vars: { id: projectId } }
          : { tone: 'warn', key: 'notice.revokedNothing', vars: { id: projectId } },
      )
      await loadAccess(openUserId)
    } catch (err) {
      setAccessError(err)
    } finally {
      setBusy(false)
    }
  }

  if (!isAdmin) {
    return (
      <div className="admin">
        <Alert>{t('error.adminOnly')}</Alert>
      </div>
    )
  }

  const openUser = users.find((user) => user.user_id === openUserId) ?? null

  return (
    <div className="admin">
      <header className="page-head">
        <h1>{t('admin.title')}</h1>
        <p className="muted">{t('admin.subtitle')}</p>
      </header>

      {loadError !== null && <Alert>{describeError(loadError, t)}</Alert>}

      <div className="admin-grid">
        <section className="card users-card">
          <div className="card-head">
            <h2>{t('admin.users')}</h2>
            <span className="count">{users.length}</span>
          </div>

          {loading ? (
            <p className="inline-loading muted small">
              <Spinner />
            </p>
          ) : (
            <table className="table">
              <thead>
                <tr>
                  <th>{t('admin.colEmail')}</th>
                  <th>{t('admin.colRole')}</th>
                  <th>{t('admin.colCreated')}</th>
                  <th className="col-action">{t('admin.colAccess')}</th>
                </tr>
              </thead>
              <tbody>
                {users.map((user) => (
                  <tr key={user.user_id} className={user.user_id === openUserId ? 'selected' : undefined}>
                    <td className="email">{user.email}</td>
                    <td>
                      <span className={user.is_admin ? 'badge badge-admin' : 'badge'}>
                        {user.is_admin ? t('admin.roleAdmin') : t('admin.roleUser')}
                      </span>
                    </td>
                    <td className="muted small">{formatDate(user.created_at, lang)}</td>
                    <td className="col-action">
                      <button type="button" className="btn btn-small" onClick={() => toggleUser(user)}>
                        {user.user_id === openUserId ? t('admin.hide') : t('admin.manage')}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {openUser && (
            <div className="access-panel">
              <h3>{t('admin.accessTitle', { email: openUser.email })}</h3>
              {openUser.is_admin && <p className="muted small">{t('admin.adminBypass')}</p>}

              {accessError !== null && <Alert>{describeError(accessError, t)}</Alert>}

              {assigned === null ? (
                <p className="inline-loading muted small">
                  <Spinner />
                </p>
              ) : assigned.length === 0 ? (
                <p className="muted small">{t('admin.accessEmpty')}</p>
              ) : (
                <ul className="chips">
                  {assigned.map((projectId) => (
                    <li key={projectId} className="chip">
                      <span>#{projectId}</span>
                      <button
                        type="button"
                        className="chip-x"
                        onClick={() => void onRevoke(projectId)}
                        aria-label={`${t('admin.revoke')} ${projectId}`}
                        disabled={busy}
                      >
                        ×
                      </button>
                    </li>
                  ))}
                </ul>
              )}

              <form className="assign-row" onSubmit={onAssign}>
                <label className="sr-only" htmlFor="assign-project">
                  {t('admin.assignLabel')}
                </label>
                <input
                  id="assign-project"
                  type="number"
                  min={1}
                  inputMode="numeric"
                  placeholder={t('admin.assignLabel')}
                  value={assignInput}
                  onChange={(event) => setAssignInput(event.target.value)}
                />
                <button type="submit" className="btn btn-primary btn-small" disabled={busy}>
                  {busy ? t('admin.assigning') : t('admin.assign')}
                </button>
              </form>

              {notice && <Alert tone={notice.tone}>{t(notice.key, notice.vars)}</Alert>}
            </div>
          )}
        </section>

        <aside className="card projects-panel">
          <div className="card-head">
            <h2>{t('admin.projects')}</h2>
            <span className="count">{projects.length}</span>
          </div>
          {projects.length === 0 ? (
            <p className="muted small">{t('admin.noProjects')}</p>
          ) : (
            <ul className="project-chips">
              {projects.map((project) => (
                <li key={project.project_id} className="project-chip">
                  <span className="project-chip-id">#{project.project_id}</span>
                  <span className="muted small">{formatDate(project.created_at, lang)}</span>
                </li>
              ))}
            </ul>
          )}
        </aside>
      </div>
    </div>
  )
}

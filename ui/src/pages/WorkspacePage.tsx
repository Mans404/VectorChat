import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Alert, Spinner } from '../components/ui'
import Markdown from '../components/Markdown'
import { useSession } from '../auth/session'
import { useI18n } from '../i18n/language'
import { listProjects } from '../api/admin'
import { askQuestion, myProjects, projectInfo, searchProject } from '../api/nlp'
import type { AdminProjectsResponse, SearchResult, UserProjectsResponse } from '../api/types'
import { describeError, isNoResults } from '../lib/errors'
import { formatDate } from '../lib/format'

const TOP_K = 5

type ProjectSummary = { id: number; createdAt: string | null }

type Answer = {
  question: string
  text: string
  sources: SearchResult[]
  sourcesFailed: boolean
}

export default function WorkspacePage() {
  const { t, lang } = useI18n()
  const { isAdmin } = useSession()

  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [loadingProjects, setLoadingProjects] = useState(true)
  const [projectsError, setProjectsError] = useState<unknown>(null)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [chunkCounts, setChunkCounts] = useState<Record<number, number | null>>({})

  const [question, setQuestion] = useState('')
  const [asking, setAsking] = useState(false)
  const [answer, setAnswer] = useState<Answer | null>(null)
  const [askError, setAskError] = useState<unknown>(null)

  const loadProjects = useCallback(async () => {
    setLoadingProjects(true)
    setProjectsError(null)
    try {
      let list: ProjectSummary[]
      if (isAdmin) {
        // an admin may use every project, and this view carries the creation date too
        const response: AdminProjectsResponse = await listProjects()
        list = response.projects.map((project) => ({ id: project.project_id, createdAt: project.created_at }))
      } else {
        const response: UserProjectsResponse = await myProjects()
        list = response.projects.map((id) => ({ id, createdAt: null }))
      }
      setProjects(list)
      setSelectedId((current) =>
        current !== null && list.some((project) => project.id === current) ? current : list[0]?.id ?? null,
      )
    } catch (err) {
      setProjectsError(err)
    } finally {
      setLoadingProjects(false)
    }
  }, [isAdmin])

  useEffect(() => {
    void loadProjects()
  }, [loadProjects])

  useEffect(() => {
    if (selectedId === null) return
    let cancelled = false
    projectInfo(selectedId)
      .then((info) => {
        if (cancelled) return
        const count = info.collection_info?.points_count ?? info.collection_info?.vectors_count
        setChunkCounts((current) => ({ ...current, [selectedId]: typeof count === 'number' ? count : null }))
      })
      .catch(() => {
        if (!cancelled) setChunkCounts((current) => ({ ...current, [selectedId]: null }))
      })
    return () => {
      cancelled = true
    }
  }, [selectedId])

  async function onAsk(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = question.trim()
    if (!text || selectedId === null || asking) return

    setAsking(true)
    setAskError(null)
    setAnswer(null)

    try {
      const generated = await askQuestion(selectedId, text, TOP_K)

      let sources: SearchResult[] = []
      let sourcesFailed = false
      try {
        sources = (await searchProject(selectedId, text, TOP_K)).results
      } catch (err) {
        if (isNoResults(err)) sources = []
        else sourcesFailed = true
      }

      setAnswer({ question: text, text: generated.answer, sources, sourcesFailed })
    } catch (err) {
      setAskError(err)
    } finally {
      setAsking(false)
    }
  }

  const chunks = selectedId === null ? undefined : chunkCounts[selectedId]
  const chunksLabel =
    chunks === undefined || chunks === null ? t('workspace.chunksUnknown') : t('workspace.chunks', { count: chunks })

  return (
    <div className="workspace">
      <aside className="card projects-card">
        <div className="card-head">
          <h2>{t('workspace.projects')}</h2>
          <span className="count">{projects.length}</span>
        </div>

        {loadingProjects ? (
          <p className="muted small inline-loading">
            <Spinner />
          </p>
        ) : projects.length === 0 ? (
          <p className="muted small">
            {isAdmin ? t('workspace.projectsEmptyAdmin') : t('workspace.projectsEmpty')}
          </p>
        ) : (
          <ul className="project-list">
            {projects.map((project) => (
              <li key={project.id}>
                <button
                  type="button"
                  className={project.id === selectedId ? 'project-item active' : 'project-item'}
                  onClick={() => {
                    setSelectedId(project.id)
                    setAnswer(null)
                    setAskError(null)
                  }}
                >
                  <span className="project-name">{t('workspace.projectLabel', { id: project.id })}</span>
                  {project.createdAt && (
                    <span className="project-meta">{formatDate(project.createdAt, lang)}</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}

        {projectsError !== null && <Alert>{describeError(projectsError, t)}</Alert>}

        <button type="button" className="link reload" onClick={() => void loadProjects()}>
          {t('workspace.reload')}
        </button>
      </aside>

      <section className="panel">
        {selectedId === null ? (
          <div className="card empty">
            <h3>{t('workspace.projects')}</h3>
            <p className="muted">
              {isAdmin ? t('workspace.projectsEmptyAdmin') : t('workspace.projectsEmpty')}
            </p>
          </div>
        ) : (
          <>
            <div className="panel-head">
              <h2>{t('workspace.projectLabel', { id: selectedId })}</h2>
              <p className="muted small">{chunksLabel}</p>
            </div>

            <form className="ask-card" onSubmit={onAsk}>
              <label className="sr-only" htmlFor="question">
                {t('workspace.questionLabel')}
              </label>
              <textarea
                id="question"
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
                placeholder={t('workspace.placeholder')}
                rows={3}
                dir="auto"
              />
              <div className="ask-actions">
                <span className="muted small">{t('workspace.topK', { k: TOP_K })}</span>
                <button className="btn btn-primary" type="submit" disabled={asking || !question.trim()}>
                  {asking ? t('workspace.asking') : t('workspace.ask')}
                </button>
              </div>
            </form>

            {askError !== null && <Alert>{describeError(askError, t)}</Alert>}

            {answer ? (
              <AnswerView answer={answer} />
            ) : (
              <div className="card empty">
                <h3>{t('workspace.emptyTitle')}</h3>
                <p className="muted">{t('workspace.emptyBody')}</p>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  )
}

/** A chunk keeps the blank lines of the source document; on screen one line break reads better. */
function tidySourceText(text: string | null): string {
  if (!text) return '—'
  return text.replace(/\r/g, '').replace(/\n{2,}/g, '\n').trim()
}

function AnswerView({ answer }: { answer: Answer }) {
  const { t } = useI18n()

  return (
    <div className="result">
      <article className="card answer-card">
        <div className="answer-head">
          <span className="chip">{t('workspace.answer')}</span>
        </div>
        <Markdown text={answer.text} />
        <p className="asked">
          <span className="muted small">{t('workspace.youAsked')}:</span>{' '}
          <span dir="auto">{answer.question}</span>
        </p>
      </article>

      <section className="sources">
        <div className="sources-head">
          <h3>{t('workspace.sources')}</h3>
          <span className="count">{answer.sources.length}</span>
        </div>

        {answer.sourcesFailed ? (
          <Alert tone="warn">{t('workspace.sourcesUnavailable')}</Alert>
        ) : answer.sources.length === 0 ? (
          <p className="muted small">{t('workspace.noSources')}</p>
        ) : (
          <ol className="source-list">
            {answer.sources.map((source, index) => {
              const lexicalOnly = source.lexical_score !== null && source.dense_score === null
              return (
                <li className="card source" key={`${source.chunk_id ?? index}`}>
                  <div className="source-head">
                    <span className="source-num">{index + 1}</span>
                    <span className="pill" title={t('workspace.score')}>
                      {source.score.toFixed(3)}
                    </span>
                    <span className="muted small">
                      {lexicalOnly ? t('workspace.kindLexical') : t('workspace.kindDense')}
                    </span>
                  </div>
                  <p className="source-text" dir="auto">
                    {tidySourceText(source.text)}
                  </p>
                </li>
              )
            })}
          </ol>
        )}
      </section>
    </div>
  )
}

import { apiFetch } from './client'
import type { AnswerResponse, ProjectInfoResponse, SearchResponse, UserProjectsResponse } from './types'

/** POST /api/v1/nlp/index/answer/{project_id}: the generated answer plus the prompt it was built from. */
export function askQuestion(projectId: number, text: string, topK = 5) {
  return apiFetch<AnswerResponse>(`/v1/nlp/index/answer/${projectId}`, {
    method: 'POST',
    body: { text, top_k: topK },
  })
}

/** POST /api/v1/nlp/index/search/{project_id}: the retrieved chunks with their scores. */
export function searchProject(projectId: number, text: string, topK = 5) {
  return apiFetch<SearchResponse>(`/v1/nlp/index/search/${projectId}`, {
    method: 'POST',
    body: { text, top_k: topK },
  })
}

/** GET /api/v1/nlp/index/info/{project_id}: how many chunks are indexed for the project. */
export function projectInfo(projectId: number) {
  return apiFetch<ProjectInfoResponse>(`/v1/nlp/index/info/${projectId}`)
}

/** GET /api/v1/me/projects: the projects this signed-in account may use. */
export function myProjects() {
  return apiFetch<UserProjectsResponse>('/v1/me/projects')
}

export type TokenResponse = {
  signal: string
  access_token: string
  token_type: string
  expires_in: number
  refresh_token: string
  refresh_expires_in: number
}

export type RegisterResponse = {
  signal: string
  user_id: number
  email: string
}

export type AdminUser = {
  user_id: number
  email: string
  is_admin: boolean
  created_at: string | null
}

export type AdminUsersResponse = {
  signal: string
  total: number
  users: AdminUser[]
}

export type AdminProject = {
  project_id: number
  created_at: string | null
}

export type AdminProjectsResponse = {
  signal: string
  page: number
  total_pages: number
  projects: AdminProject[]
}

export type UserProjectsResponse = {
  signal: string
  user_id: number
  email: string
  is_admin: boolean
  total: number
  projects: number[]
}

export type AssignResponse = {
  signal: string
  user_id: number
  email: string
  project_id: number
  already_assigned: boolean
  project_exists: boolean
}

export type RevokeResponse = {
  signal: string
  user_id: number
  email: string
  project_id: number
  revoked: number
}

export type SearchResult = {
  score: number
  dense_score: number | null
  lexical_score: number | null
  chunk_id: number | string | null
  text: string | null
  metadata: Record<string, unknown> | null
}

export type SearchResponse = {
  signal: string
  results: SearchResult[]
}

export type AnswerResponse = {
  signal: string
  answer: string
  full_prompt: string | null
  chat_history: string[]
}

export type ProjectInfoResponse = {
  signal: string
  collection_info: {
    points_count?: number
    vectors_count?: number
    [key: string]: unknown
  }
}

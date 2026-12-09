import { apiFetch } from './client'
import type {
  AdminProjectsResponse,
  AdminUsersResponse,
  AssignResponse,
  RevokeResponse,
  UserProjectsResponse,
} from './types'

export function listUsers() {
  return apiFetch<AdminUsersResponse>('/v1/admin/users')
}

export function listProjects(page = 1, pageSize = 100) {
  return apiFetch<AdminProjectsResponse>(`/v1/admin/projects?page=${page}&page_size=${pageSize}`)
}

export function listUserProjects(userId: number) {
  return apiFetch<UserProjectsResponse>(`/v1/admin/users/${userId}/projects`)
}

export function assignProject(userId: number, projectId: number) {
  return apiFetch<AssignResponse>(`/v1/admin/users/${userId}/projects/${projectId}`, { method: 'POST' })
}

export function revokeProject(userId: number, projectId: number) {
  return apiFetch<RevokeResponse>(`/v1/admin/users/${userId}/projects/${projectId}`, { method: 'DELETE' })
}

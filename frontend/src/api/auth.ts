import { apiRequest } from './client'
import type { AuthUser } from './types'

export function loginRequest(username: string, password: string): Promise<AuthUser> {
  return apiRequest<AuthUser>('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
    suppressUnauthorized: true,
  })
}

export function fetchMe(): Promise<AuthUser> {
  return apiRequest<AuthUser>('/api/auth/me', { suppressUnauthorized: true })
}

export function logoutRequest(): Promise<{ status: string }> {
  return apiRequest<{ status: string }>('/api/auth/logout', {
    method: 'POST',
    suppressUnauthorized: true,
  })
}

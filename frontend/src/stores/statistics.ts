import type { Router } from 'vue-router'
import type { AuthUser } from '../api/types.ts'
import { handleUnauthorized } from './auth.ts'

export function statisticsAccountKey(user: AuthUser | null): string | null {
  return user ? `${user.role}:${user.id}` : null
}

export function redirectOnStatisticsUnauthorized(router: Router): void {
  const expired = handleUnauthorized()
  const current = router.currentRoute.value
  if (current.name === 'login') return
  const query: Record<string, string> = {}
  if (current.fullPath && current.fullPath !== '/' && !current.fullPath.startsWith('/login')) {
    query.redirect = current.fullPath
  }
  if (expired) query.reason = 'expired'
  router.replace({ name: 'login', query }).catch(() => {})
}

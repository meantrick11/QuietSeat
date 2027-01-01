export type Role = 'STUDENT' | 'ADMIN'

export interface AuthUser {
  id: number
  username: string
  real_name: string
  role: Role
}

export type AuthStatus = 'unknown' | 'loading' | 'authenticated' | 'anonymous'
export type NoticeKind = 'none' | 'expired' | 'network'

export interface AuthSnapshot {
  status: AuthStatus
  user: AuthUser | null
  notice: NoticeKind
}

export interface AuthTransition {
  snapshot: AuthSnapshot
  clearHint: boolean
  showExpired: boolean
}

export const SESSION_HINT_KEY = 'quietseat.session.active'
export const INITIAL_AUTH_SNAPSHOT: AuthSnapshot = { status: 'unknown', user: null, notice: 'none' }

const ALLOWED_REDIRECT_PATHS = new Set(['/home', '/explore'])
const ALLOWED_QUERY_KEYS = new Set(['date', 'start', 'end', 'q', 'power', 'window', 'quiet', 'from', 'to', 'day', 'tab', 'highlight', 'reselect'])

function isAllowedPath(pathname: string): boolean {
  if (ALLOWED_REDIRECT_PATHS.has(pathname)) return true
  if (pathname === '/statistics') return true
  if (/^\/rooms\/[1-9]\d*$/.test(pathname)) return true
  if (pathname === '/reservations') return true
  return /^\/reservations\/[1-9]\d*$/.test(pathname)
}

export function bootstrapSuccess(user: AuthUser): AuthSnapshot {
  return { status: 'authenticated', user, notice: 'none' }
}

export function bootstrapUnauthorized(hadHint: boolean): AuthTransition {
  if (hadHint) {
    return {
      snapshot: { status: 'anonymous', user: null, notice: 'expired' },
      clearHint: true,
      showExpired: true,
    }
  }
  return {
    snapshot: { status: 'anonymous', user: null, notice: 'none' },
    clearHint: false,
    showExpired: false,
  }
}

export function bootstrapNetworkError(): AuthTransition {
  return {
    snapshot: { status: 'anonymous', user: null, notice: 'network' },
    clearHint: false,
    showExpired: false,
  }
}

export function runtimeUnauthorized(snapshot: AuthSnapshot): AuthTransition {
  if (snapshot.status === 'authenticated') {
    return {
      snapshot: { status: 'anonymous', user: null, notice: 'expired' },
      clearHint: true,
      showExpired: true,
    }
  }
  return {
    snapshot: { status: 'anonymous', user: null, notice: 'none' },
    clearHint: false,
    showExpired: false,
  }
}

export function loginSuccess(user: AuthUser): AuthSnapshot {
  return { status: 'authenticated', user, notice: 'none' }
}

export function logoutSuccess(): AuthSnapshot {
  return { status: 'anonymous', user: null, notice: 'none' }
}

export function noticeMessage(notice: NoticeKind): string {
  if (notice === 'expired') return '会话已过期，请重新登录。'
  if (notice === 'network') return '暂时无法连接预约服务，请检查网络后重试。'
  return ''
}

export function roleHome(role: Role | undefined): string {
  return role === 'ADMIN' ? '/admin' : '/home'
}

export function sanitizeRedirect(raw: unknown): string {
  if (typeof raw !== 'string') return '/home'
  const value = raw.trim()
  if (!value || !value.startsWith('/') || value.startsWith('//') || value.includes('\\')) return '/home'
  if (/[\u0000-\u001f]/.test(value)) return '/home'
  let url: URL
  try {
    url = new URL(value, 'http://quietseat.local')
  } catch {
    return '/home'
  }
  if (url.origin !== 'http://quietseat.local' || url.hash) return '/home'
  let pathname: string
  try {
    pathname = decodeURIComponent(url.pathname)
  } catch {
    return '/home'
  }
  if (!isAllowedPath(pathname)) return '/home'
  for (const key of url.searchParams.keys()) {
    if (!ALLOWED_QUERY_KEYS.has(key)) return '/home'
  }
  for (const item of url.searchParams.values()) {
    if (item.length > 80 || /[\u0000-\u001f]/.test(item)) return '/home'
  }
  return `${url.pathname}${url.search}`
}

export function resolvePostLoginTarget(role: Role, rawRedirect: unknown): string {
  if (role === 'ADMIN') return '/admin'
  return sanitizeRedirect(rawRedirect)
}

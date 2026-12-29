import { computed, reactive } from 'vue'
import { fetchMe, loginRequest, logoutRequest } from '../api/auth'
import { ApiError } from '../api/client'
import type { AuthUser } from '../api/types'
import { isAbortError } from '../lib/dataFlow'
import {
  INITIAL_AUTH_SNAPSHOT,
  SESSION_HINT_KEY,
  bootstrapNetworkError,
  bootstrapSuccess,
  bootstrapUnauthorized,
  loginSuccess,
  logoutSuccess,
  runtimeUnauthorized,
  type AuthSnapshot,
} from '../lib/sessionGuard'

const state = reactive<AuthSnapshot>({ ...INITIAL_AUTH_SNAPSHOT })
let bootstrapPromise: Promise<AuthSnapshot> | null = null

function snapshot(): AuthSnapshot {
  return { status: state.status, user: state.user, notice: state.notice }
}

function apply(next: AuthSnapshot): void {
  state.status = next.status
  state.user = next.user
  state.notice = next.notice
}

function readHint(): boolean {
  try {
    return sessionStorage.getItem(SESSION_HINT_KEY) === '1'
  } catch {
    return false
  }
}

function writeHint(active: boolean): void {
  try {
    if (active) sessionStorage.setItem(SESSION_HINT_KEY, '1')
    else sessionStorage.removeItem(SESSION_HINT_KEY)
  } catch {
    // 浏览器禁用存储时退化为仅内存会话状态
  }
}

export function useAuth() {
  return {
    state,
    isAuthenticated: computed(() => state.status === 'authenticated' && state.user !== null),
    user: computed(() => state.user),
  }
}

export function getAuthState(): AuthSnapshot {
  return snapshot()
}

export function bootstrapAuth(): Promise<AuthSnapshot> {
  if (state.status !== 'unknown') return Promise.resolve(snapshot())
  if (bootstrapPromise) return bootstrapPromise
  state.status = 'loading'
  bootstrapPromise = (async () => {
    try {
      const user = await fetchMe()
      writeHint(true)
      apply(bootstrapSuccess(user))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        const transition = bootstrapUnauthorized(readHint())
        if (transition.clearHint) writeHint(false)
        apply(transition.snapshot)
      } else if (!isAbortError(error)) {
        apply(bootstrapNetworkError().snapshot)
      }
    } finally {
      bootstrapPromise = null
    }
    return snapshot()
  })()
  return bootstrapPromise
}

export async function loginAccount(username: string, password: string): Promise<AuthUser> {
  const user = await loginRequest(username, password)
  writeHint(true)
  apply(loginSuccess(user))
  return user
}

export async function logoutAccount(): Promise<void> {
  await logoutRequest()
  writeHint(false)
  apply(logoutSuccess())
}

export function handleUnauthorized(): boolean {
  const transition = runtimeUnauthorized(snapshot())
  if (transition.clearHint) writeHint(false)
  apply(transition.snapshot)
  return transition.showExpired
}

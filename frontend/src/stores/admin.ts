import { reactive } from 'vue'
import type { AdminIntent } from '../lib/adminIntent.ts'
import { readAdminIntent, clearAdminIntent, type IntentStorage } from '../lib/adminIntent.ts'

export interface AdminScopeState {
  userId: number | null
  dataVersion: number
  pendingIntent: AdminIntent | null
  recoveryBusy: boolean
  recoveryMessage: string
  recoveryStatus: 'idle' | 'confirmed' | 'satisfied-unproven' | 'pending'
}

const state = reactive<AdminScopeState>({
  userId: null,
  dataVersion: 0,
  pendingIntent: null,
  recoveryBusy: false,
  recoveryMessage: '',
  recoveryStatus: 'idle',
})

export function getAdminStorage(): IntentStorage | null {
  try {
    if (typeof window === 'undefined') return null
    return window.sessionStorage
  } catch {
    return null
  }
}

export function useAdminScope() {
  return state
}

export function bumpAdminDataVersion(): void {
  state.dataVersion += 1
}

export function isAdminScopeCurrent(intent: AdminIntent, currentUserId: number | null): boolean {
  return currentUserId === intent.userId && state.userId === intent.userId
}

export function syncAdminAccount(userId: number | null): void {
  if (state.userId === userId) return
  state.userId = userId
  state.dataVersion += 1
  state.pendingIntent = null
  state.recoveryBusy = false
  state.recoveryMessage = ''
  state.recoveryStatus = 'idle'
  if (userId !== null) {
    state.pendingIntent = readAdminIntent(getAdminStorage(), userId)
  }
}

export function refreshPendingIntent(): void {
  if (state.userId === null) {
    state.pendingIntent = null
    return
  }
  state.pendingIntent = readAdminIntent(getAdminStorage(), state.userId)
}

export function dismissPendingIntent(intentId: string, currentUserId: number | null): boolean {
  const pending = state.pendingIntent
  if (!pending || pending.id !== intentId) return false
  if (!isAdminScopeCurrent(pending, currentUserId)) return false
  const cleared = clearAdminIntent(getAdminStorage(), pending.userId, pending.id)
  if (cleared) {
    state.pendingIntent = null
    state.recoveryStatus = 'idle'
    state.recoveryMessage = ''
  }
  return cleared
}

export function setRecoveryResultFor(
  intent: AdminIntent,
  status: AdminScopeState['recoveryStatus'],
  message: string,
  currentUserId: number | null,
): boolean {
  if (!isAdminScopeCurrent(intent, currentUserId)) return false
  if (!state.pendingIntent || state.pendingIntent.id !== intent.id) return false
  state.recoveryStatus = status
  state.recoveryMessage = message
  return true
}

export function setRecoveryBusyFor(intent: AdminIntent, busy: boolean, currentUserId: number | null): void {
  if (!isAdminScopeCurrent(intent, currentUserId)) return
  if (!state.pendingIntent || state.pendingIntent.id !== intent.id) return
  state.recoveryBusy = busy
}

import { ApiError } from '../api/client.ts'
import type { FrozenStatisticsContext } from './statistics.ts'

export type StatisticsStatus = 'idle' | 'loading' | 'success' | 'error' | 'forbidden' | 'not-found'

export interface StatisticsState<T> {
  status: StatisticsStatus
  data: T | null
  error: string
  errorCode: string
}

export interface StatisticsControllerOptions<T> {
  fetchData: (context: FrozenStatisticsContext, signal: AbortSignal) => Promise<T>
  validate: (data: T, context: FrozenStatisticsContext) => string | null
  onState: (state: StatisticsState<T>) => void
  onUnauthorized: (context: FrozenStatisticsContext) => void
  maxAttempts?: number
}

function isAbortLike(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'name' in error
    && (error as { name?: unknown }).name === 'AbortError'
}

export class StatisticsRequestController<T> {
  private readonly options: StatisticsControllerOptions<T>
  private currentAccountKey: string | null = null
  private sequence = 0
  private active: { seq: number; controller: AbortController } | null = null
  private disposed = false

  constructor(options: StatisticsControllerOptions<T>) {
    this.options = options
  }

  get accountKey(): string | null {
    return this.currentAccountKey
  }

  setAccount(accountKey: string | null): void {
    if (accountKey === this.currentAccountKey) return
    this.currentAccountKey = accountKey
    this.invalidate()
  }

  dispose(): void {
    this.disposed = true
    this.invalidate()
  }

  private invalidate(): void {
    this.sequence += 1
    if (this.active) {
      this.active.controller.abort()
      this.active = null
    }
  }

  private isCurrent(ticket: { seq: number; controller: AbortController }, context: FrozenStatisticsContext): boolean {
    return !this.disposed
      && this.active !== null
      && this.active.seq === ticket.seq
      && this.sequence === ticket.seq
      && this.currentAccountKey === context.accountKey
      && !ticket.controller.signal.aborted
  }

  async load(context: FrozenStatisticsContext): Promise<void> {
    if (this.disposed || !this.currentAccountKey || context.accountKey !== this.currentAccountKey) return
    this.invalidate()
    const ticket = { seq: this.sequence, controller: new AbortController() }
    this.active = ticket
    this.options.onState({ status: 'loading', data: null, error: '', errorCode: '' })
    const maxAttempts = Math.max(1, Math.min(2, this.options.maxAttempts ?? 2))
    let lastReason = '统计数据不一致，请稍后重试'
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      let data: T
      try {
        data = await this.options.fetchData(context, ticket.controller.signal)
      } catch (error) {
        if (!this.isCurrent(ticket, context)) return
        if (isAbortLike(error)) return
        this.handleError(error, context, ticket)
        return
      }
      if (!this.isCurrent(ticket, context)) return
      let reason: string | null
      try {
        reason = this.options.validate(data, context)
      } catch {
        reason = '响应校验异常'
      }
      if (!reason) {
        this.active = null
        this.options.onState({ status: 'success', data, error: '', errorCode: '' })
        return
      }
      lastReason = reason
      if (attempt < maxAttempts) continue
    }
    if (!this.isCurrent(ticket, context)) return
    this.active = null
    this.options.onState({
      status: 'error',
      data: null,
      error: '统计数据不一致，请稍后重试',
      errorCode: 'STATISTICS_INCONSISTENT',
    })
    void lastReason
  }

  private handleError(
    error: unknown,
    context: FrozenStatisticsContext,
    ticket: { seq: number; controller: AbortController },
  ): void {
    if (!this.isCurrent(ticket, context)) return
    this.active = null
    if (error instanceof ApiError) {
      if (error.status === 401) {
        this.options.onUnauthorized(context)
        this.options.onState({
          status: 'error', data: null,
          error: error.message || '登录已过期，请重新登录。',
          errorCode: error.code || 'UNAUTHENTICATED',
        })
        return
      }
      if (error.status === 403) {
        this.options.onState({
          status: 'forbidden', data: null,
          error: error.message || '无权查看统计数据。',
          errorCode: error.code || 'FORBIDDEN',
        })
        return
      }
      if (error.status === 404) {
        this.options.onState({
          status: 'not-found', data: null,
          error: error.message || '空间不存在。',
          errorCode: error.code || 'NOT_FOUND',
        })
        return
      }
      this.options.onState({
        status: 'error', data: null,
        error: error.message || '统计请求失败，请稍后重试。',
        errorCode: error.code || 'STATISTICS_ERROR',
      })
      return
    }
    this.options.onState({
      status: 'error', data: null,
      error: '无法连接统计服务，请检查网络后重试。',
      errorCode: 'NETWORK_ERROR',
    })
  }
}

export type AuxiliaryRequestResult<T> =
  | { status: 'success'; data: T }
  | { status: 'unauthorized'; error: unknown }
  | { status: 'error'; error: unknown }
  | { status: 'stale' }

export class StatisticsAuxiliaryRequestController<T> {
  private currentAccountKey: string | null = null
  private sequence = 0
  private active: { seq: number; controller: AbortController } | null = null
  private disposed = false
  private readonly onUnauthorized: () => void

  constructor(onUnauthorized: () => void) {
    this.onUnauthorized = onUnauthorized
  }

  get accountKey(): string | null {
    return this.currentAccountKey
  }

  setAccount(accountKey: string | null): void {
    if (accountKey === this.currentAccountKey) return
    this.currentAccountKey = accountKey
    this.invalidate()
  }

  dispose(): void {
    this.disposed = true
    this.invalidate()
  }

  private invalidate(): void {
    this.sequence += 1
    if (this.active) {
      this.active.controller.abort()
      this.active = null
    }
  }

  private isCurrent(
    ticket: { seq: number; controller: AbortController },
    accountKey: string,
  ): boolean {
    return !this.disposed
      && this.active !== null
      && this.active.seq === ticket.seq
      && this.sequence === ticket.seq
      && this.currentAccountKey === accountKey
      && !ticket.controller.signal.aborted
  }

  async load(
    accountKey: string,
    fetchData: (signal: AbortSignal) => Promise<T>,
  ): Promise<AuxiliaryRequestResult<T>> {
    if (this.disposed || !this.currentAccountKey || accountKey !== this.currentAccountKey) {
      return { status: 'stale' }
    }
    this.invalidate()
    const ticket = { seq: this.sequence, controller: new AbortController() }
    this.active = ticket
    try {
      const data = await fetchData(ticket.controller.signal)
      if (!this.isCurrent(ticket, accountKey)) return { status: 'stale' }
      this.active = null
      return { status: 'success', data }
    } catch (error) {
      if (!this.isCurrent(ticket, accountKey)) return { status: 'stale' }
      this.active = null
      if (isAbortLike(error)) return { status: 'stale' }
      if (error instanceof ApiError && error.status === 401) {
        this.onUnauthorized()
        return { status: 'unauthorized', error }
      }
      return { status: 'error', error }
    }
  }
}

export interface AdminConflict {
  reservation_id: number
  seat_number: string
  status: string
  start_time: string
  end_time: string
}

export interface AdminErrorExtra {
  conflict_count?: number
  conflicts?: AdminConflict[]
  current?: Record<string, string | number | boolean | null>
  existing_id?: number
  field?: string
}

const CURRENT_KEYS = new Set([
  'name', 'building', 'floor', 'description', 'status',
  'has_power', 'is_window', 'is_quiet', 'weekday', 'open_time', 'close_time',
  'restricted_until', 'updated_at',
])

function isPrimitive(value: unknown): value is string | number | boolean | null {
  return value === null || typeof value === 'string'
    || (typeof value === 'number' && Number.isFinite(value)) || typeof value === 'boolean'
}

export function extractAdminErrorExtra(body: unknown): AdminErrorExtra {
  if (!body || typeof body !== 'object' || Array.isArray(body)) return {}
  const source = body as Record<string, unknown>
  const extra: AdminErrorExtra = {}
  if (typeof source.conflict_count === 'number' && Number.isInteger(source.conflict_count) && source.conflict_count >= 0) {
    extra.conflict_count = source.conflict_count
  }
  if (Array.isArray(source.conflicts)) {
    const conflicts: AdminConflict[] = []
    for (const item of source.conflicts) {
      if (!item || typeof item !== 'object' || Array.isArray(item)) continue
      const row = item as Record<string, unknown>
      if (typeof row.reservation_id !== 'number' || !Number.isInteger(row.reservation_id) || row.reservation_id <= 0) continue
      if (typeof row.seat_number !== 'string' || typeof row.status !== 'string') continue
      if (typeof row.start_time !== 'string' || typeof row.end_time !== 'string') continue
      conflicts.push({
        reservation_id: row.reservation_id,
        seat_number: row.seat_number,
        status: row.status,
        start_time: row.start_time,
        end_time: row.end_time,
      })
    }
    if (conflicts.length > 0 || source.conflicts.length === 0) extra.conflicts = conflicts
  }
  if (source.current && typeof source.current === 'object' && !Array.isArray(source.current)) {
    const current: Record<string, string | number | boolean | null> = {}
    for (const [key, value] of Object.entries(source.current as Record<string, unknown>)) {
      if (CURRENT_KEYS.has(key) && isPrimitive(value)) current[key] = value
    }
    if (Object.keys(current).length > 0) extra.current = current
  }
  if (typeof source.existing_id === 'number' && Number.isInteger(source.existing_id) && source.existing_id > 0) {
    extra.existing_id = source.existing_id
  }
  if (typeof source.field === 'string' && source.field.trim() && source.field.length <= 100) {
    extra.field = source.field.trim()
  }
  return extra
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly conflict_count?: number
  readonly conflicts?: AdminConflict[]
  readonly current?: Record<string, string | number | boolean | null>
  readonly existing_id?: number
  readonly field?: string

  constructor(status: number, code: string, message: string, extra: AdminErrorExtra = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    if (extra.conflict_count !== undefined) this.conflict_count = extra.conflict_count
    if (extra.conflicts !== undefined) this.conflicts = extra.conflicts
    if (extra.current !== undefined) this.current = extra.current
    if (extra.existing_id !== undefined) this.existing_id = extra.existing_id
    if (extra.field !== undefined) this.field = extra.field
  }
}

let unauthorizedHandler: (() => void) | null = null

export function setUnauthorizedHandler(handler: () => void): void {
  unauthorizedHandler = handler
}

export interface RequestOptions extends RequestInit {
  timeoutMs?: number
  suppressUnauthorized?: boolean
}

interface ErrorBody {
  code?: unknown
  message?: unknown
  [key: string]: unknown
}

export async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { timeoutMs = 12000, suppressUnauthorized = false, signal: externalSignal, headers: customHeaders, ...init } = options
  const controller = new AbortController()
  let timedOut = false
  const timer = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)
  const onAbort = () => controller.abort()
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort()
    else externalSignal.addEventListener('abort', onAbort, { once: true })
  }
  try {
    const headers: Record<string, string> = {
      Accept: 'application/json',
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    }
    if (customHeaders) {
      new Headers(customHeaders).forEach((value, key) => {
        headers[key] = value
      })
    }
    const response = await fetch(path, {
      ...init,
      headers,
      credentials: 'same-origin',
      signal: controller.signal,
    })
    if (!response.ok) {
      let body: ErrorBody = {}
      try {
        const parsed = await response.json()
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) body = parsed as ErrorBody
      } catch {
        body = {}
      }
      const code = typeof body.code === 'string' ? body.code : `HTTP_${response.status}`
      const message = typeof body.message === 'string' ? body.message : `请求失败（${response.status}）`
      const error = new ApiError(response.status, code, message, extractAdminErrorExtra(body))
      if (response.status === 401 && !suppressUnauthorized) unauthorizedHandler?.()
      throw error
    }
    if (response.status === 204) return undefined as T
    return await response.json() as T
  } catch (error) {
    if (timedOut) throw new ApiError(0, 'TIMEOUT', '请求超时，请稍后重试')
    throw error
  } finally {
    clearTimeout(timer)
    externalSignal?.removeEventListener('abort', onAbort)
  }
}

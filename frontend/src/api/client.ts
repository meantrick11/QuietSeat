export class ApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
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
        if (parsed && typeof parsed === 'object') body = parsed as ErrorBody
      } catch {
        body = {}
      }
      const code = typeof body.code === 'string' ? body.code : `HTTP_${response.status}`
      const message = typeof body.message === 'string' ? body.message : `请求失败（${response.status}）`
      const error = new ApiError(response.status, code, message)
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

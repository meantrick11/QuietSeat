export interface PageResult<T> {
  items: T[]
  total: number
}

export interface AllPagesResult<T> {
  items: T[]
  total: number
  pages: number
}

export class IncompleteListError extends Error {
  readonly code = 'INCOMPLETE_LIST'

  constructor(message = '预约列表读取不完整') {
    super(message)
    this.name = 'IncompleteListError'
  }
}

export interface ConsistentPagesOptions<T> {
  pageSize?: number
  maxPages?: number
  maxAttempts?: number
  getId: (item: T) => number
  label?: string
}

export async function fetchConsistentPages<T>(
  fetchPage: (page: number, pageSize: number) => Promise<PageResult<T>>,
  options: ConsistentPagesOptions<T>,
): Promise<AllPagesResult<T>> {
  const pageSize = options.pageSize ?? 100
  const maxPages = options.maxPages ?? 50
  const maxAttempts = options.maxAttempts ?? 2
  if (!Number.isInteger(pageSize) || pageSize < 1) throw new Error('无效分页大小')
  if (!Number.isInteger(maxPages) || maxPages < 1) throw new Error('无效分页上限')
  if (!Number.isInteger(maxAttempts) || maxAttempts < 1) throw new Error('无效重读次数')
  const label = options.label ?? '预约列表'
  let lastReason = '分页数据不完整'
  for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
    const seen = new Set<number>()
    const items: T[] = []
    let expectedTotal: number | null = null
    let pages = 0
    let inconsistent = false
    for (let page = 1; page <= maxPages; page += 1) {
      const result = await fetchPage(page, pageSize)
      pages = page
      if (!result || !Array.isArray(result.items) || typeof result.total !== 'number'
        || !Number.isInteger(result.total) || result.total < 0) {
        lastReason = '分页响应不符合约定'
        inconsistent = true
        break
      }
      if (expectedTotal === null) expectedTotal = result.total
      else if (result.total !== expectedTotal) {
        lastReason = '分页总数发生变化'
        inconsistent = true
        break
      }
      for (const item of result.items) {
        const id = options.getId(item)
        if (typeof id !== 'number' || !Number.isInteger(id) || id <= 0) {
          lastReason = '分页记录标识无效'
          inconsistent = true
          break
        }
        if (seen.has(id)) {
          lastReason = '分页出现重复记录'
          inconsistent = true
          break
        }
        seen.add(id)
        items.push(item)
      }
      if (inconsistent) break
      if (items.length > expectedTotal) {
        lastReason = '分页记录数超过总数'
        inconsistent = true
        break
      }
      if (items.length === expectedTotal) return { items, total: expectedTotal, pages }
      if (result.items.length === 0 || result.items.length < pageSize) {
        lastReason = '分页数据缺失'
        inconsistent = true
        break
      }
    }
    if (!inconsistent) {
      lastReason = '分页数量超过上限'
      inconsistent = true
    }
    if (attempt < maxAttempts) continue
    throw new IncompleteListError(`${label}读取不完整：${lastReason}`)
  }
  throw new IncompleteListError(`${label}读取不完整：${lastReason}`)
}

export async function fetchAllPages<T>(
  fetchPage: (page: number, pageSize: number) => Promise<PageResult<T>>,
  pageSize = 100,
  maxPages = 50,
): Promise<AllPagesResult<T>> {
  if (!Number.isInteger(pageSize) || pageSize < 1) throw new Error('无效分页大小')
  if (!Number.isInteger(maxPages) || maxPages < 1) throw new Error('无效分页上限')
  const items: T[] = []
  let total = 0
  for (let page = 1; page <= maxPages; page += 1) {
    const result = await fetchPage(page, pageSize)
    if (!result || !Array.isArray(result.items) || typeof result.total !== 'number'
      || !Number.isInteger(result.total) || result.total < 0) {
      throw new Error('分页响应不符合约定')
    }
    total = result.total
    items.push(...result.items)
    if (items.length >= total) return { items: items.slice(0, total), total, pages: page }
    if (result.items.length === 0) throw new Error('分页数据不完整')
  }
  throw new Error('分页数量超过上限')
}

export interface RequestTicket {
  id: number
  signal: AbortSignal
  isLatest: () => boolean
}

export interface LatestGate {
  begin: () => RequestTicket
  invalidate: () => void
}

export function createLatestGate(): LatestGate {
  let latest = 0
  let controller: AbortController | null = null
  return {
    begin(): RequestTicket {
      if (controller) controller.abort()
      controller = new AbortController()
      const id = ++latest
      const mine = controller
      return {
        id,
        signal: mine.signal,
        isLatest: () => id === latest && !mine.signal.aborted,
      }
    },
    invalidate(): void {
      latest += 1
      if (controller) {
        controller.abort()
        controller = null
      }
    },
  }
}

export function isAbortError(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'name' in error
    && (error as { name?: unknown }).name === 'AbortError'
}

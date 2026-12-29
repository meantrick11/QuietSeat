export interface PageResult<T> {
  items: T[]
  total: number
}

export interface AllPagesResult<T> {
  items: T[]
  total: number
  pages: number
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

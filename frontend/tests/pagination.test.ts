import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { fetchAllPages } from '../src/lib/dataFlow.ts'

function pageSource(total: number, pageSize = 2) {
  const all = Array.from({ length: total }, (_, index) => index + 1)
  const calls: number[] = []
  const fetchPage = async (page: number) => {
    calls.push(page)
    const start = (page - 1) * pageSize
    return { items: all.slice(start, start + pageSize), total }
  }
  return { fetchPage, calls }
}

describe('分页完整性', () => {
  it('逐页取完全部数据而不是只取当前页', async () => {
    const source = pageSource(5)
    const result = await fetchAllPages(source.fetchPage, 2)
    assert.deepEqual(result.items, [1, 2, 3, 4, 5])
    assert.equal(result.total, 5)
    assert.equal(result.pages, 3)
    assert.deepEqual(source.calls, [1, 2, 3])
  })

  it('空结果与恰好整页都正确终止', async () => {
    const empty = await fetchAllPages(pageSource(0).fetchPage, 2)
    assert.deepEqual(empty.items, [])
    assert.equal(empty.total, 0)
    const exact = await fetchAllPages(pageSource(4).fetchPage, 2)
    assert.deepEqual(exact.items, [1, 2, 3, 4])
    assert.equal(exact.pages, 2)
  })

  it('总数未取完却返回空页时抛错而不伪装完整结果', async () => {
    const broken = async (page: number) => ({ items: page === 1 ? [1, 2] : [], total: 5 })
    await assert.rejects(() => fetchAllPages(broken, 2), /分页数据不完整/)
  })

  it('超过分页上限或响应结构异常时抛错', async () => {
    let count = 0
    const endless = async () => ({ items: [++count], total: 10_000 })
    await assert.rejects(() => fetchAllPages(endless, 1, 3), /分页数量超过上限/)
    const malformed = async () => ({ items: [], total: -1 })
    await assert.rejects(() => fetchAllPages(malformed, 100), /分页响应不符合约定/)
  })
})

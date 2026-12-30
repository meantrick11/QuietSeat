import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { IncompleteListError, fetchConsistentPages } from '../src/lib/dataFlow.ts'

interface Row {
  id: number
}

function page(ids: number[], total: number): { items: Row[]; total: number } {
  return { items: ids.map((id) => ({ id })), total }
}

function sequencePages(pages: Array<{ items: Row[]; total: number }>) {
  let index = 0
  const calls: number[] = []
  const fetchPage = async (pageNumber: number) => {
    calls.push(pageNumber)
    const result = pages[index]
    index += 1
    if (!result) throw new Error('unexpected extra page request')
    return result
  }
  return { fetchPage, calls }
}

describe('本人预约分页一致性与有限重读', () => {
  it('首次分页总数漂移且出现跨页重复时拒绝不完整结果并有限重读成功', async () => {
    const firstPageIds = Array.from({ length: 100 }, (_, i) => i + 1)
    const source = sequencePages([
      page(firstPageIds, 101),
      page([100, 102], 102),
      page(firstPageIds, 102),
      page([101, 102], 102),
    ])
    const result = await fetchConsistentPages<Row>(source.fetchPage, {
      pageSize: 100,
      maxAttempts: 2,
      getId: (item) => item.id,
    })
    assert.deepEqual(source.calls, [1, 2, 1, 2])
    assert.equal(result.total, 102)
    assert.equal(result.items.length, 102)
    assert.equal(new Set(result.items.map((item) => item.id)).size, 102)
    assert.equal(result.items[101].id, 102)
  })

  it('持续总数漂移、重复 id 与缺失记录均抛出读取不完整错误', async () => {
    const firstPageIds = Array.from({ length: 100 }, (_, i) => i + 1)
    const repeatedDrift = async (pageNumber: number) => (
      pageNumber % 2 === 1 ? page(firstPageIds, 101) : page([100, 102], 102)
    )
    await assert.rejects(
      () => fetchConsistentPages<Row>(repeatedDrift, { pageSize: 100, maxAttempts: 2, getId: (item) => item.id }),
      (error: unknown) => error instanceof IncompleteListError && error.code === 'INCOMPLETE_LIST',
    )

    const repeatedDuplicate = async (pageNumber: number) => (
      pageNumber % 2 === 1 ? page([1, 2], 4) : page([2, 3], 4)
    )
    await assert.rejects(
      () => fetchConsistentPages<Row>(repeatedDuplicate, { pageSize: 2, maxAttempts: 2, getId: (item) => item.id }),
      (error: unknown) => error instanceof IncompleteListError && /不完整/.test(error.message),
    )

    const missingPage = async (pageNumber: number) => (
      pageNumber % 2 === 1 ? page([1, 2], 5) : page([], 5)
    )
    await assert.rejects(
      () => fetchConsistentPages<Row>(missingPage, { pageSize: 2, maxAttempts: 2, getId: (item) => item.id }),
      (error: unknown) => error instanceof IncompleteListError && /不完整/.test(error.message),
    )

    const shortPage = async () => page([1], 5)
    await assert.rejects(
      () => fetchConsistentPages<Row>(shortPage, { pageSize: 2, maxAttempts: 2, getId: (item) => item.id }),
      (error: unknown) => error instanceof IncompleteListError && /不完整/.test(error.message),
    )
  })

  it('一致分页、空结果与完整最后一页正常返回且不重读', async () => {
    const source = sequencePages([
      page([1, 2], 4),
      page([3, 4], 4),
    ])
    const result = await fetchConsistentPages<Row>(source.fetchPage, {
      pageSize: 2,
      maxAttempts: 2,
      getId: (item) => item.id,
    })
    assert.deepEqual(source.calls, [1, 2])
    assert.deepEqual(result.items.map((item) => item.id), [1, 2, 3, 4])

    const emptySource = sequencePages([page([], 0)])
    const empty = await fetchConsistentPages<Row>(emptySource.fetchPage, {
      pageSize: 100,
      maxAttempts: 2,
      getId: (item) => item.id,
    })
    assert.deepEqual(empty.items, [])
    assert.equal(empty.total, 0)
  })
})

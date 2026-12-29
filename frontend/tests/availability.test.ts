import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { describeAvailableCount, filterRooms } from '../src/lib/timeQuery.ts'

const ROOMS = [
  { name: '静思自习室', building: '明德楼', floor: 2, description: '靠窗安静区', available_count: 0 },
  { name: '阅览自习室', building: '图书馆', floor: 4, description: '安静阅览环境', available_count: null },
  { name: '求知自习室', building: '明德楼', floor: 3, description: '适合小组自习', available_count: 12 },
]

describe('余座空值与 0 的区分及筛选', () => {
  it('null 与 undefined 显示未查询，0 显示零座可选', () => {
    assert.equal(describeAvailableCount(null), '余座未查询')
    assert.equal(describeAvailableCount(undefined), '余座未查询')
    assert.equal(describeAvailableCount(0), '0 座可选')
    assert.equal(describeAvailableCount(12), '12 座可选')
  })

  it('未启用设施筛选时保留 0 余座与未查询房间', () => {
    const state = { date: '2026-12-28', start: '14:00', end: '16:00', q: '', power: false, window: false, quiet: false }
    assert.equal(filterRooms(ROOMS, state).length, 3)
  })

  it('启用设施筛选时只保留真实有余座房间且按关键字跨字段匹配', () => {
    const state = { date: '2026-12-28', start: '14:00', end: '16:00', q: '明德楼', power: true, window: false, quiet: false }
    const result = filterRooms(ROOMS, state)
    assert.deepEqual(result.map((room) => room.name), ['求知自习室'])
  })

  it('无匹配关键字返回空数组以便呈现空结果恢复', () => {
    const state = { date: '2026-12-28', start: '14:00', end: '16:00', q: '不存在楼宇', power: false, window: false, quiet: false }
    assert.deepEqual(filterRooms(ROOMS, state), [])
  })
})

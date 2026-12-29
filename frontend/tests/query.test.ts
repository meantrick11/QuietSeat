import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  clearExploreFilters,
  hasActiveFilters,
  parseExploreQuery,
  parseTimeQuery,
  serializeExploreQuery,
  serializeTimeQuery,
} from '../src/lib/timeQuery.ts'

const NOW = new Date('2026-12-28T05:50:00Z')

describe('日期时段与查询参数', () => {
  it('缺少或非法查询参数回退到默认时段', () => {
    assert.deepEqual(parseTimeQuery({}, NOW), { date: '2026-12-28', start: '14:00', end: '16:00' })
    assert.deepEqual(parseTimeQuery({ date: 'bad', start: '99:99', end: 'x' }, NOW), {
      date: '2026-12-28', start: '14:00', end: '16:00',
    })
  })

  it('合法查询参数原样保留且序列化可往返', () => {
    const raw = {
      date: '2026-12-29',
      start: '09:30',
      end: '12:00',
      q: '  明德楼  ',
      power: '1',
      window: 'true',
      quiet: '0',
    }
    const parsed = parseExploreQuery(raw, NOW)
    assert.deepEqual(parsed, {
      date: '2026-12-29',
      start: '09:30',
      end: '12:00',
      q: '明德楼',
      power: true,
      window: true,
      quiet: false,
    })
    assert.deepEqual(serializeExploreQuery(parsed), {
      date: '2026-12-29',
      start: '09:30',
      end: '12:00',
      q: '明德楼',
      power: '1',
      window: '1',
    })
    assert.deepEqual(serializeTimeQuery(parsed), { date: '2026-12-29', start: '09:30', end: '12:00' })
  })

  it('数组形式查询值取首项并限制关键字长度', () => {
    const parsed = parseExploreQuery({ date: ['2026-12-29'], q: ['a'.repeat(120)], power: ['1'] }, NOW)
    assert.equal(parsed.date, '2026-12-29')
    assert.equal(parsed.q.length, 60)
    assert.equal(parsed.power, true)
  })

  it('清空筛选保留日期时段并正确判断是否仍有筛选', () => {
    const state = parseExploreQuery({ date: '2026-12-29', start: '09:00', end: '11:00', q: '图书馆', quiet: '1' }, NOW)
    assert.equal(hasActiveFilters(state), true)
    const cleared = clearExploreFilters(state)
    assert.equal(hasActiveFilters(cleared), false)
    assert.deepEqual(serializeExploreQuery(cleared), { date: '2026-12-29', start: '09:00', end: '11:00' })
  })
})

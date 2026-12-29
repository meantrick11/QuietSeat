import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  addDays,
  dayOptions,
  defaultSelection,
  endSlots,
  formatDuration,
  formatTime,
  normalizeSelection,
  parseTime,
  shanghaiParts,
  startSlots,
  toShanghaiISO,
} from '../src/lib/timeQuery.ts'

describe('上海时区与日期时段', () => {
  it('跨 UTC 日期时按 Asia/Shanghai 得到次日与星期', () => {
    const parts = shanghaiParts(new Date('2026-12-27T16:30:00Z'))
    assert.equal(parts.date, '2026-12-28')
    assert.equal(parts.weekday, 1)
    assert.equal(parts.hour, 0)
    assert.equal(parts.minute, 30)
    assert.equal(parts.minutes, 30)
  })

  it('日期选项为今天起 7 天并跨月跨年', () => {
    const options = dayOptions(new Date('2026-12-28T03:50:00Z'))
    assert.equal(options.length, 7)
    assert.equal(options[0].value, '2026-12-28')
    assert.equal(options[0].label, '今天 · 12/28')
    assert.equal(options[1].label, '明天 · 12/29')
    assert.equal(options[4].value, '2027-01-01')
    assert.equal(options[6].value, '2027-01-03')
    assert.equal(addDays('2026-12-31', 1), '2027-01-01')
  })

  it('今天晚间默认跳到明天 08:00，恰在半点可保留当前时段', () => {
    const late = defaultSelection(new Date('2026-12-28T13:30:01Z'))
    assert.equal(late.date, '2026-12-29')
    assert.equal(late.start, '08:00')
    assert.equal(late.end, '10:00')

    const boundary = defaultSelection(new Date('2026-12-28T13:30:00Z'))
    assert.equal(boundary.date, '2026-12-28')
    assert.equal(boundary.start, '21:30')
    assert.equal(boundary.end, '22:00')
  })

  it('默认选择覆盖原型 14:00–16:00 场景并限制最晚结束时间', () => {
    const selection = defaultSelection(new Date('2026-12-28T05:50:00Z'))
    assert.deepEqual(selection, { date: '2026-12-28', start: '14:00', end: '16:00' })
    assert.deepEqual(endSlots(21 * 60 + 30), [22 * 60])
    assert.equal(formatDuration('14:00', '16:00'), '2 小时')
    assert.equal(formatDuration('14:00', '15:30'), '1.5 小时')
  })

  it('结束时间越界或开始时间在过去时归一化回合法范围', () => {
    const now = new Date('2026-12-28T06:20:00Z')
    const stale = normalizeSelection(now, { date: '2026-12-28', start: '13:00', end: '13:30' })
    assert.ok(!startSlots(now, '2026-12-28').includes(parseTime('13:00') as number))
    assert.equal(stale.date, '2026-12-28')
    assert.equal(stale.start, '14:30')
    assert.equal(stale.end, '16:30')
    const tooLong = normalizeSelection(now, { date: '2026-12-29', start: '18:00', end: '22:00' })
    assert.equal(tooLong.end, '22:00')
    const crossDay = normalizeSelection(now, { date: '2026-12-29', start: '21:30', end: '00:30' })
    assert.equal(crossDay.end, '22:00')
  })

  it('ISO 输出固定带 +08:00 偏移并拒绝非法时间', () => {
    assert.equal(toShanghaiISO('2026-12-28', '14:00'), '2026-12-28T14:00:00+08:00')
    assert.equal(formatTime(12 * 60 + 30), '12:30')
    assert.equal(parseTime('12:15'), null)
    assert.throws(() => toShanghaiISO('2026-12-28', '25:00'))
  })
})

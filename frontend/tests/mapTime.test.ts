import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  buildMapReturnRoute,
  formatCheckInNote,
  formatCheckInWindow,
  formatDateLabel,
  isWithinRoomSchedule,
  isoWeekday,
  parseMapQuery,
  selectionValidity,
  serializeMapQuery,
} from '../src/lib/timeQuery.ts'

const NOW = new Date('2026-12-29T06:00:00Z')

describe('地图查询上下文与时段有效性', () => {
  it('地图查询保留时段、设施与搜索并构造返回路由', () => {
    const state = parseMapQuery({
      date: '2026-12-30',
      start: '14:00',
      end: '16:00',
      power: '1',
      quiet: 'true',
      q: ' 明德楼 ',
      from: 'explore',
    }, NOW)
    assert.deepEqual(state, {
      date: '2026-12-30',
      start: '14:00',
      end: '16:00',
      power: true,
      window: false,
      quiet: true,
      q: '明德楼',
      from: 'explore',
    })
    assert.deepEqual(serializeMapQuery(state), {
      date: '2026-12-30',
      start: '14:00',
      end: '16:00',
      q: '明德楼',
      power: '1',
      quiet: '1',
      from: 'explore',
    })
    assert.deepEqual(buildMapReturnRoute(state), {
      path: '/explore',
      query: {
        date: '2026-12-30',
        start: '14:00',
        end: '16:00',
        q: '明德楼',
        power: '1',
        quiet: '1',
      },
    })
    const fromHome = parseMapQuery({ date: '2026-12-30', start: '09:00', end: '11:00', from: 'home' }, NOW)
    assert.equal(fromHome.from, 'home')
    assert.deepEqual(buildMapReturnRoute(fromHome), {
      path: '/home',
      query: { date: '2026-12-30', start: '09:00', end: '11:00' },
    })
    assert.equal(parseMapQuery({ from: 'external' }, NOW).from, 'explore')
  })

  it('长时间停留按上海当前时间与七日窗口判定时段有效性', () => {
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2026-12-29', start: '14:00', end: '16:00' }), { valid: true, reason: 'ok' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2026-12-29', start: '14:00', end: '14:30' }), { valid: true, reason: 'ok' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:01Z'), { date: '2026-12-29', start: '14:00', end: '16:00' }), { valid: false, reason: 'past' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2026-12-28', start: '14:00', end: '16:00' }), { valid: false, reason: 'outside-window' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2027-01-05', start: '14:00', end: '16:00' }), { valid: false, reason: 'outside-window' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2027-01-04', start: '14:00', end: '16:00' }), { valid: true, reason: 'ok' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2026-12-30', start: '14:00', end: '14:00' }), { valid: false, reason: 'invalid-duration' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T06:00:00Z'), { date: '2026-12-30', start: '14:00', end: '18:30' }), { valid: false, reason: 'invalid-duration' })
    assert.deepEqual(selectionValidity(new Date('2026-12-29T15:59:59Z'), { date: '2026-12-29', start: '23:30', end: '23:59' }), { valid: false, reason: 'invalid-duration' })
  })

  it('签到窗口、日期标签与星期计算正确', () => {
    assert.deepEqual(formatCheckInWindow('14:00'), { from: '13:50', to: '14:15' })
    assert.deepEqual(formatCheckInWindow('08:00'), { from: '07:50', to: '08:15' })
    assert.equal(formatCheckInNote('14:00'), '预约成功后请于 13:50 起、14:15 前签到。')
    assert.equal(formatCheckInWindow('invalid'), null)
    assert.equal(formatDateLabel(NOW, '2026-12-29'), '今天 · 12/29')
    assert.equal(formatDateLabel(NOW, '2026-12-30'), '明天 · 12/30')
    assert.equal(formatDateLabel(NOW, '2027-01-02'), '01/02')
    assert.equal(isoWeekday('2026-12-28'), 1)
    assert.equal(isoWeekday('2027-01-03'), 7)
    assert.equal(isoWeekday('bad'), null)
  })

  it('按房间周开放计划判断所选时段是否开放', () => {
    const schedule = Array.from({ length: 7 }, (_, index) => ({
      weekday: index + 1,
      open_time: '08:00',
      close_time: '22:00',
    }))
    assert.equal(isWithinRoomSchedule(schedule, '2026-12-29', '14:00', '16:00'), true)
    assert.equal(isWithinRoomSchedule(schedule, '2026-12-29', '07:30', '09:00'), false)
    assert.equal(isWithinRoomSchedule(schedule, '2026-12-29', '21:00', '22:30'), false)
    const closedSunday = schedule.filter((item) => item.weekday !== 7)
    assert.equal(isWithinRoomSchedule(closedSunday, '2027-01-03', '14:00', '16:00'), false)
    assert.equal(isWithinRoomSchedule([], '2026-12-29', '14:00', '16:00'), null)
    assert.equal(isWithinRoomSchedule(schedule, 'bad-date', '14:00', '16:00'), null)
  })
})

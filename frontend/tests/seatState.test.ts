import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  classifySeat,
  countAvailableSeats,
  findOwnReservedSeats,
  isSeatSelectable,
  resolveSelectionAfterChange,
  seatAriaLabel,
  seatFacilityLabels,
  seatMatchesFilters,
  toggleSeatSelection,
  type SeatFacilityFilters,
  type SeatRecord,
} from '../src/lib/seatState.ts'

const NO_FILTER: SeatFacilityFilters = { power: false, window: false, quiet: false }
const POWER_FILTER: SeatFacilityFilters = { power: true, window: false, quiet: false }

function seat(overrides: Partial<SeatRecord> = {}): SeatRecord {
  return {
    id: 1,
    seat_number: 'A01',
    status: 'ACTIVE',
    available: true,
    has_power: true,
    is_window: false,
    is_quiet: false,
    ...overrides,
  }
}

describe('座位状态与选择规则', () => {
  it('设施匹配仅对选中的正向筛选项生效', () => {
    const value = seat()
    assert.equal(seatMatchesFilters(value, NO_FILTER), true)
    assert.equal(seatMatchesFilters(value, POWER_FILTER), true)
    assert.equal(seatMatchesFilters(value, { power: false, window: true, quiet: false }), false)
    assert.deepEqual(seatFacilityLabels(value), ['电源'])
  })

  it('维修、停用、本人预约与筛选不符优先级正确且不可选', () => {
    const own = new Set([1])
    assert.equal(classifySeat(seat({ status: 'MAINTENANCE' }), NO_FILTER, null, own).state, 'maintenance')
    assert.equal(classifySeat(seat({ status: 'MAINTENANCE' }), NO_FILTER, null, own).selectable, false)
    assert.equal(classifySeat(seat({ status: 'DISABLED' }), NO_FILTER, null, own).state, 'disabled')
    assert.equal(classifySeat(seat(), NO_FILTER, null, own).state, 'mine')
    assert.equal(classifySeat(seat(), NO_FILTER, null, own).selectable, false)
    assert.equal(classifySeat(seat({ has_power: false }), POWER_FILTER, null, new Set()).state, 'filtered')
    assert.equal(classifySeat(seat({ has_power: false }), POWER_FILTER, null, new Set()).selectable, false)
    assert.equal(classifySeat(seat(), POWER_FILTER, 1, new Set()).state, 'selected')
    assert.equal(classifySeat(seat(), POWER_FILTER, 1, new Set()).selectable, true)
    assert.equal(classifySeat(seat(), NO_FILTER, null, new Set()).state, 'available')
    assert.equal(classifySeat(seat({ available: false }), NO_FILTER, null, new Set()).state, 'unavailable')
    assert.equal(classifySeat(seat({ available: false }), NO_FILTER, null, new Set()).label, '当前不可选')
  })

  it('可用数量按完整布局与筛选统计，不含维修与不可选', () => {
    const seats = [
      seat({ id: 1, available: true, has_power: true }),
      seat({ id: 2, available: true, has_power: false }),
      seat({ id: 3, available: false, has_power: true }),
      seat({ id: 4, status: 'MAINTENANCE', available: false, has_power: true }),
    ]
    assert.equal(countAvailableSeats(seats, NO_FILTER), 2)
    assert.equal(countAvailableSeats(seats, POWER_FILTER), 1)
    assert.equal(countAvailableSeats(seats, { power: true, window: true, quiet: false }), 0)
    assert.equal(countAvailableSeats(seats, NO_FILTER, new Set([1])), 1)
    assert.equal(countAvailableSeats(seats, POWER_FILTER, new Set([1])), 0)
  })

  it('本人预约只匹配当前用户预约列表中重叠的有效记录', () => {
    const seats = [seat({ id: 10 }), seat({ id: 11 }), seat({ id: 12 })]
    const reservations = [
      { seat_id: 10, start_time: '2026-12-29T08:00:00+08:00', end_time: '2026-12-29T10:00:00+08:00', status: 'BOOKED' },
      { seat_id: 11, start_time: '2026-12-29T08:00:00+08:00', end_time: '2026-12-29T10:00:00+08:00', status: 'CHECKED_IN' },
      { seat_id: 12, start_time: '2026-12-29T10:00:00+08:00', end_time: '2026-12-29T12:00:00+08:00', status: 'CANCELLED' },
      { seat_id: 999, start_time: '2026-12-29T08:00:00+08:00', end_time: '2026-12-29T10:00:00+08:00', status: 'BOOKED' },
    ]
    const ids = findOwnReservedSeats(reservations, seats, '2026-12-29T09:00:00+08:00', '2026-12-29T11:00:00+08:00')
    assert.deepEqual([...ids].sort(), [10, 11])
    const touching = findOwnReservedSeats(reservations, seats, '2026-12-29T10:00:00+08:00', '2026-12-29T12:00:00+08:00')
    assert.deepEqual([...touching], [])
  })

  it('选择切换、取消、不可选与查询变化后的失效清理', () => {
    const seats = [
      seat({ id: 1, available: true, has_power: true }),
      seat({ id: 2, available: false, has_power: true }),
      seat({ id: 3, status: 'MAINTENANCE', has_power: true }),
      seat({ id: 4, available: true, has_power: false }),
    ]
    const none = new Set<number>()
    assert.equal(toggleSeatSelection(null, 1, seats, NO_FILTER, none), 1)
    assert.equal(toggleSeatSelection(1, 1, seats, NO_FILTER, none), null)
    assert.equal(toggleSeatSelection(1, 2, seats, NO_FILTER, none), 1)
    assert.equal(toggleSeatSelection(1, 3, seats, NO_FILTER, none), 1)
    assert.equal(toggleSeatSelection(null, 4, seats, POWER_FILTER, none), null)
    assert.equal(resolveSelectionAfterChange(1, seats, NO_FILTER, none, true), null)
    assert.equal(resolveSelectionAfterChange(1, seats, NO_FILTER, none, false), 1)
    assert.equal(resolveSelectionAfterChange(1, seats, { power: true, window: true, quiet: false }, none, false), null)
    assert.equal(resolveSelectionAfterChange(2, seats, NO_FILTER, none, false), null)
    assert.equal(isSeatSelectable(seats[0], NO_FILTER, none), true)
    assert.equal(isSeatSelectable(seats[0], NO_FILTER, new Set([1])), false)
  })

  it('无障碍标签包含编号、状态与设施', () => {
    const classification = classifySeat(seat({ seat_number: 'A08', has_power: true, is_quiet: true }), NO_FILTER, 1, new Set())
    const label = seatAriaLabel(seat({ seat_number: 'A08', has_power: true, is_quiet: true }), classification)
    assert.match(label, /A08/)
    assert.match(label, /已选/)
    assert.match(label, /电源、安静/)
  })
})

import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  checkInWindow,
  classifyReservation,
  classifyReservationError,
  currentStudyMinutes,
  extractTimeSelection,
  formatReservationDate,
  formatReservationTimeRange,
  formatStudyMinutes,
  sortCurrentReservations,
  sortHistoryReservations,
  studyMinutes,
  type ReservationLike,
} from '../src/lib/reservationState.ts'

function reservation(overrides: Partial<ReservationLike> = {}): ReservationLike {
  return {
    id: 1,
    seat_id: 18,
    start_time: '2026-12-30T14:00:00+08:00',
    end_time: '2026-12-30T17:00:00+08:00',
    status: 'BOOKED',
    check_in_time: null,
    check_out_time: null,
    cancelled_at: null,
    cancel_reason: null,
    created_at: '2026-12-29T10:00:00+08:00',
    updated_at: '2026-12-29T10:00:00+08:00',
    ...overrides,
  }
}

function at(text: string): number {
  return Date.parse(text)
}

describe('预约业务状态机与时间边界', () => {
  it('14:00 预约在 13:49:59、13:50、14:14:59、14:15 依次拒绝、可签到、仅可签到、超时待确认', () => {
    const beforeWindow = classifyReservation(reservation(), at('2026-12-30T13:49:59+08:00'))
    assert.equal(beforeWindow.stage, 'booked-waiting')
    assert.equal(beforeWindow.canCancel, true)
    assert.equal(beforeWindow.canCheckIn, false)
    assert.equal(beforeWindow.canFinish, false)

    const open = classifyReservation(reservation(), at('2026-12-30T13:50:00+08:00'))
    assert.equal(open.stage, 'booked-checkin')
    assert.equal(open.canCancel, true)
    assert.equal(open.canCheckIn, true)

    const lateWindow = classifyReservation(reservation(), at('2026-12-30T14:14:59+08:00'))
    assert.equal(lateWindow.stage, 'booked-checkin-only')
    assert.equal(lateWindow.canCancel, false)
    assert.equal(lateWindow.canCheckIn, true)

    const closed = classifyReservation(reservation(), at('2026-12-30T14:15:00+08:00'))
    assert.equal(closed.stage, 'booked-overdue')
    assert.equal(closed.canCancel, false)
    assert.equal(closed.canCheckIn, false)
    assert.equal(closed.statusLabel, '状态确认中')
  })

  it('恰好开始时禁止取消，提前签到后开始前不可提前结束', () => {
    const start = classifyReservation(reservation(), at('2026-12-30T14:00:00+08:00'))
    assert.equal(start.canCancel, false)
    assert.equal(start.canCheckIn, true)

    const checkedEarly = reservation({
      status: 'CHECKED_IN',
      check_in_time: '2026-12-30T13:50:00+08:00',
    })
    const early = classifyReservation(checkedEarly, at('2026-12-30T13:50:00+08:00'))
    assert.equal(early.stage, 'checked-in-early')
    assert.equal(early.statusLabel, '已签到')
    assert.equal(early.canFinish, false)

    const studying = classifyReservation(checkedEarly, at('2026-12-30T14:00:00+08:00'))
    assert.equal(studying.stage, 'studying')
    assert.equal(studying.canFinish, true)

    const almostEnd = classifyReservation(checkedEarly, at('2026-12-30T16:59:59+08:00'))
    assert.equal(almostEnd.canFinish, true)

    const pastEnd = classifyReservation(checkedEarly, at('2026-12-30T17:00:00+08:00'))
    assert.equal(pastEnd.stage, 'checked-in-pending')
    assert.equal(pastEnd.canFinish, false)
    assert.equal(pastEnd.statusLabel, '待结算')
  })

  it('终态只读，未知状态与非法时间不提供任何写操作', () => {
    for (const [status, stage] of [['COMPLETED', 'completed'], ['CANCELLED', 'cancelled'], ['NO_SHOW', 'no-show']] as const) {
      const view = classifyReservation(reservation({ status }), at('2026-12-30T15:00:00+08:00'))
      assert.equal(view.stage, stage)
      assert.equal(view.current, false)
      assert.equal(view.canCancel || view.canCheckIn || view.canFinish, false)
    }
    const broken = classifyReservation(reservation({ start_time: 'bad' }), at('2026-12-30T15:00:00+08:00'))
    assert.equal(broken.stage, 'invalid')
    assert.equal(broken.canCancel || broken.canCheckIn || broken.canFinish, false)
  })

  it('学习时长按签到与计划时段重叠区间向下取整并支持进行中计算', () => {
    const early = reservation({
      status: 'COMPLETED',
      start_time: '2026-12-30T14:00:00+08:00',
      end_time: '2026-12-30T15:00:00+08:00',
      check_in_time: '2026-12-30T13:55:00+08:00',
      check_out_time: '2026-12-30T15:00:00+08:00',
    })
    assert.equal(studyMinutes(early), 60)
    const studying = reservation({
      status: 'CHECKED_IN',
      start_time: '2026-12-30T14:00:00+08:00',
      end_time: '2026-12-30T15:00:00+08:00',
      check_in_time: '2026-12-30T13:50:00+08:00',
    })
    assert.equal(currentStudyMinutes(studying, at('2026-12-30T14:15:00+08:00')), 15)
    assert.equal(currentStudyMinutes(studying, at('2026-12-30T15:30:00+08:00')), 60)
    assert.equal(currentStudyMinutes(reservation({ status: 'BOOKED' }), at('2026-12-30T14:15:00+08:00')), null)
    assert.equal(formatStudyMinutes(15), '15 分钟')
    assert.equal(formatStudyMinutes(60), '1 小时')
    assert.equal(formatStudyMinutes(65), '1 小时 5 分钟')
  })

  it('当前列表按开始时间升序与 id 稳定排序，历史按降序排序', () => {
    const items = [
      reservation({ id: 3, start_time: '2026-12-30T16:00:00+08:00', end_time: '2026-12-30T17:00:00+08:00' }),
      reservation({ id: 2, start_time: '2026-12-30T14:00:00+08:00', end_time: '2026-12-30T15:00:00+08:00', status: 'CHECKED_IN' }),
      reservation({ id: 1, start_time: '2026-12-30T14:00:00+08:00', end_time: '2026-12-30T15:00:00+08:00' }),
      reservation({ id: 4, status: 'CANCELLED', start_time: '2026-12-30T10:00:00+08:00', end_time: '2026-12-30T11:00:00+08:00' }),
      reservation({ id: 5, status: 'COMPLETED', start_time: '2026-12-30T12:00:00+08:00', end_time: '2026-12-30T13:00:00+08:00' }),
    ]
    assert.deepEqual(sortCurrentReservations(items).map((item) => item.id), [1, 2, 3])
    assert.deepEqual(sortHistoryReservations(items).map((item) => item.id), [5, 4])
  })

  it('认证与业务错误码按精确口径分类', () => {
    assert.equal(classifyReservationError(401, 'INVALID_CREDENTIALS'), 'invalid-credentials')
    assert.equal(classifyReservationError(401, 'UNAUTHENTICATED'), 'unauthorized')
    assert.equal(classifyReservationError(403, 'ACCOUNT_RESTRICTED'), 'restricted')
    assert.equal(classifyReservationError(403, 'ACCOUNT_DISABLED'), 'account-disabled')
    assert.equal(classifyReservationError(404, 'NOT_FOUND'), 'not-found')
    assert.equal(classifyReservationError(422, 'INVALID_RESERVATION'), 'validation')
    assert.equal(classifyReservationError(409, 'SEAT_TIME_CONFLICT'), 'seat-conflict')
    assert.equal(classifyReservationError(409, 'USER_TIME_CONFLICT'), 'user-conflict')
    assert.equal(classifyReservationError(409, 'DAILY_QUOTA_EXCEEDED'), 'quota-exceeded')
    assert.equal(classifyReservationError(409, 'RESERVATION_STATE_CONFLICT'), 'state-conflict')
    assert.equal(classifyReservationError(409, 'SOMETHING_ELSE'), 'unknown-conflict')
    assert.equal(classifyReservationError(0, 'TIMEOUT'), 'network')
    assert.equal(classifyReservationError(503, 'HTTP_503'), 'server')
  })

  it('上海时间展示与再次选座时间提取', () => {
    const target = reservation()
    assert.equal(formatReservationDate(target.start_time), '12/30 周三')
    assert.equal(formatReservationTimeRange(target.start_time, target.end_time), '14:00 – 17:00')
    assert.deepEqual(extractTimeSelection(target), { date: '2026-12-30', start: '14:00', end: '17:00' })
    assert.deepEqual(checkInWindow(target.start_time), { from: '13:50', to: '14:15' })
    assert.equal(extractTimeSelection(reservation({ start_time: 'bad' })), null)
  })
})

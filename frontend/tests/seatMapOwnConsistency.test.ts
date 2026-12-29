import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  classifySeat,
  countAvailableSeats,
  findOwnReservedSeats,
  isSeatSelectable,
  resolveSelectionAfterChange,
  type SeatRecord,
} from '../src/lib/seatState.ts'
import {
  createRoomMapSession,
  type SessionDeps,
  type SessionInput,
  type SessionReservation,
  type SessionRoom,
  type SessionSeat,
} from '../src/lib/seatMapSession.ts'

const INPUT: SessionInput = {
  roomId: 3,
  date: '2026-12-30',
  start: '14:00',
  end: '16:00',
  power: false,
  window: false,
  quiet: false,
}

const ROOM: SessionRoom = {
  id: 3,
  name: '本人预约一致性验证',
  building: '测试楼',
  floor: 1,
  description: '单座验证',
  image_url: null,
  layout_config: {},
  schedule: Array.from({ length: 7 }, (_, index) => ({ weekday: index + 1, open_time: '08:00', close_time: '22:00' })),
  available_count: null,
}

const SEAT: SessionSeat = {
  id: 18,
  seat_number: 'A18',
  position_x: 2,
  position_y: 2,
  rotation: 0,
  has_power: true,
  is_window: false,
  is_quiet: false,
  status: 'ACTIVE',
  available: true,
}

interface AttemptState {
  seatAvailable: boolean
  availabilityCount: number
  ownStatus?: 'BOOKED' | 'CHECKED_IN' | 'CANCELLED' | 'COMPLETED'
  ownStart?: string
  ownEnd?: string
}

function ownRecord(state: AttemptState): SessionReservation | null {
  if (!state.ownStatus) return null
  return {
    id: 1,
    seat_id: 18,
    start_time: state.ownStart ?? '2026-12-30T14:00:00+08:00',
    end_time: state.ownEnd ?? '2026-12-30T16:00:00+08:00',
    status: state.ownStatus,
    check_in_time: state.ownStatus === 'CHECKED_IN' ? '2026-12-30T13:55:00+08:00' : null,
    check_out_time: null,
    cancelled_at: null,
    cancel_reason: null,
    created_at: '2026-12-29T00:00:00+08:00',
    updated_at: '2026-12-29T00:00:00+08:00',
  }
}

function createScriptedSession(states: AttemptState[], maxAttempts = 2) {
  let currentIndex = 0
  const calls = { room: 0, seats: 0, availability: 0, own: 0, seatInputs: [] as SessionInput[] }
  function stateForAttempt(): AttemptState {
    return states[Math.min(currentIndex, states.length - 1)]
  }
  const deps: SessionDeps = {
    fetchRoom: async () => {
      calls.room += 1
      currentIndex = calls.room - 1
      return ROOM
    },
    fetchSeats: async (input) => {
      calls.seats += 1
      calls.seatInputs.push({ ...input })
      const attempt = stateForAttempt()
      const items = [{ ...SEAT, available: attempt.seatAvailable }]
      return { items, total: items.length, available_count: attempt.seatAvailable ? 1 : 0 }
    },
    fetchAvailability: async () => {
      calls.availability += 1
      return { available_count: stateForAttempt().availabilityCount }
    },
    fetchOwnReservations: async () => {
      calls.own += 1
      const record = ownRecord(stateForAttempt())
      return { items: record ? [record] : [], total: record ? 1 : 0 }
    },
    countAvailable: (seats, filters, ownIds) => countAvailableSeats(seats as SeatRecord[], filters, ownIds),
    findOwnSeatIds: (reservations, seats, startISO, endISO) => findOwnReservedSeats(reservations, seats, startISO, endISO),
    resolveSelection: (currentId, seats, filters, ownIds, timeChanged) => (
      resolveSelectionAfterChange(currentId, seats as SeatRecord[], filters, ownIds, timeChanged)
    ),
    isSeatSelectable: (seat, filters, ownIds) => isSeatSelectable(seat as SeatRecord, filters, ownIds),
  }
  const session = createRoomMapSession(deps, { maxAttempts })
  return { session, calls }
}

describe('本人预约与可用座位一致性', () => {
  it('本人 BOOKED 与完整座位 available=true 冲突时进入错误状态', async () => {
    const { session, calls } = createScriptedSession([{ seatAvailable: true, availabilityCount: 1, ownStatus: 'BOOKED' }])
    const state = await session.load(INPUT)
    assert.equal(state.status, 'error')
    assert.match(state.errorMessage, /变化|重新加载/)
    assert.equal(state.availabilityCount, null)
    assert.equal(state.seats.length, 0)
    assert.equal(state.selectedSeatId, null)
    assert.equal(state.selectionBlocked, true)
    assert.equal(calls.seats, 2)
  })

  it('本人 CHECKED_IN 与完整座位 available=true 冲突时进入错误状态', async () => {
    const { session, calls } = createScriptedSession([{ seatAvailable: true, availabilityCount: 1, ownStatus: 'CHECKED_IN' }])
    const state = await session.load(INPUT)
    assert.equal(state.status, 'error')
    assert.match(state.errorMessage, /变化|重新加载/)
    assert.equal(state.availabilityCount, null)
    assert.equal(state.seats.length, 0)
    assert.equal(calls.seats, 2)
  })

  it('首次冲突但第二次请求恢复一致时有限重试后成功，且可选数与实际资格一致', async () => {
    const { session, calls } = createScriptedSession([
      { seatAvailable: true, availabilityCount: 1, ownStatus: 'BOOKED' },
      { seatAvailable: false, availabilityCount: 0, ownStatus: 'BOOKED' },
    ])
    const state = await session.load(INPUT)
    assert.equal(state.status, 'success')
    assert.equal(calls.seats, 2)
    assert.equal(state.availabilityCount, 0)
    assert.equal(state.seats[0]?.available, false)
    assert.equal(state.ownSeatIds.has(18), true)
    const selectable = countAvailableSeats(state.seats as SeatRecord[], { power: false, window: false, quiet: false }, state.ownSeatIds)
    assert.equal(selectable, state.availabilityCount)
    const classification = classifySeat(state.seats[0] as SeatRecord, { power: false, window: false, quiet: false }, null, state.ownSeatIds)
    assert.equal(classification.state, 'mine')
    assert.equal(classification.selectable, false)
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, null)
  })

  it('持续冲突时最多尝试两次后进入错误状态，不无限重试也不展示矛盾数据', async () => {
    const { session, calls } = createScriptedSession([
      { seatAvailable: true, availabilityCount: 1, ownStatus: 'BOOKED' },
      { seatAvailable: true, availabilityCount: 1, ownStatus: 'BOOKED' },
      { seatAvailable: true, availabilityCount: 1, ownStatus: 'BOOKED' },
    ])
    const state = await session.load(INPUT)
    assert.equal(state.status, 'error')
    assert.equal(calls.seats, 2)
    assert.equal(state.availabilityCount, null)
    assert.equal(state.seats.length, 0)
    assert.equal(state.ownSeatIds.size, 0)
    assert.equal(state.selectedSeatId, null)
  })

  it('本人预约与当前查询时段不重叠时不误判且座位可选', async () => {
    const { session, calls } = createScriptedSession([{
      seatAvailable: true,
      availabilityCount: 1,
      ownStatus: 'BOOKED',
      ownStart: '2026-12-30T16:00:00+08:00',
      ownEnd: '2026-12-30T18:00:00+08:00',
    }])
    const state = await session.load(INPUT)
    assert.equal(state.status, 'success')
    assert.equal(calls.seats, 1)
    assert.equal(state.ownSeatIds.size, 0)
    assert.equal(state.seats[0]?.available, true)
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], { power: false, window: false, quiet: false }, state.ownSeatIds))
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, 18)
  })

  it('正常座位、设施筛选与合法选择保留无回归', async () => {
    const { session, calls } = createScriptedSession([
      { seatAvailable: true, availabilityCount: 1 },
      { seatAvailable: true, availabilityCount: 1 },
    ])
    let state = await session.load(INPUT)
    assert.equal(state.status, 'success')
    assert.equal(state.availabilityCount, 1)
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, 18)
    const filterInput = { ...INPUT, power: true }
    state = await session.load(filterInput)
    assert.equal(state.status, 'success')
    assert.equal(calls.seats, 2)
    assert.equal(calls.seatInputs.at(-1)?.power, true)
    assert.equal(state.selectedSeatId, 18)
    assert.equal(state.availabilityCount, 1)
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], { power: true, window: false, quiet: false }, state.ownSeatIds))
  })
})

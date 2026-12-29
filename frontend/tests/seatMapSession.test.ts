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

const BASE_INPUT: SessionInput = {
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
  name: '静思自习室',
  building: '明德楼',
  floor: 2,
  description: '靠窗安静区',
  image_url: null,
  layout_config: {},
  schedule: Array.from({ length: 7 }, (_, index) => ({ weekday: index + 1, open_time: '08:00', close_time: '22:00' })),
  available_count: null,
}

interface ReservationRecord {
  id: number
  owner: 'me' | 'other'
  seat_id: number
  start_time: string
  end_time: string
  status: string
}

function baseSeats(): SessionSeat[] {
  return [
    { id: 18, seat_number: 'A18', position_x: 2, position_y: 2, rotation: 0, has_power: true, is_window: false, is_quiet: true, status: 'ACTIVE', available: true },
    { id: 19, seat_number: 'A19', position_x: 3, position_y: 2, rotation: 0, has_power: true, is_window: true, is_quiet: false, status: 'ACTIVE', available: true },
    { id: 20, seat_number: 'A20', position_x: 4, position_y: 2, rotation: 0, has_power: true, is_window: true, is_quiet: false, status: 'ACTIVE', available: true },
    { id: 21, seat_number: 'A21', position_x: 5, position_y: 2, rotation: 0, has_power: false, is_window: false, is_quiet: false, status: 'ACTIVE', available: true },
  ]
}

function toReservation(record: ReservationRecord): SessionReservation {
  return {
    id: record.id,
    seat_id: record.seat_id,
    start_time: record.start_time,
    end_time: record.end_time,
    status: record.status,
    check_in_time: null,
    check_out_time: null,
    cancelled_at: null,
    cancel_reason: null,
    created_at: '2026-12-29T00:00:00+08:00',
    updated_at: '2026-12-29T00:00:00+08:00',
  }
}

function overlaps(record: { start_time: string; end_time: string }, input: SessionInput): boolean {
  const startMs = Date.parse(`${input.date}T${input.start}:00+08:00`)
  const endMs = Date.parse(`${input.date}T${input.end}:00+08:00`)
  const recStart = Date.parse(record.start_time)
  const recEnd = Date.parse(record.end_time)
  return recStart < endMs && recEnd > startMs
}

function matchFlags(seat: SessionSeat, input: SessionInput): boolean {
  if (input.power && !seat.has_power) return false
  if (input.window && !seat.is_window) return false
  if (input.quiet && !seat.is_quiet) return false
  return true
}

function createWorld() {
  const seats = baseSeats()
  const reservations: ReservationRecord[] = []
  let nextId = 1
  let mismatchMode: 'none' | 'once' | 'always' = 'none'
  let mismatchUsed = false
  const calls = {
    room: 0,
    seats: 0,
    availability: 0,
    own: 0,
    seatInputs: [] as SessionInput[],
    availabilityInputs: [] as SessionInput[],
    ownCalls: 0,
  }

  function serverSeats(input: SessionInput): SessionSeat[] {
    return seats.map((seat) => {
      const occupied = seat.status === 'ACTIVE' && reservations.some(
        (record) => record.seat_id === seat.id && ['BOOKED', 'CHECKED_IN'].includes(record.status) && overlaps(record, input),
      )
      return { ...seat, available: seat.status === 'ACTIVE' && !occupied }
    })
  }

  const deps: SessionDeps = {
    fetchRoom: async () => {
      calls.room += 1
      return ROOM
    },
    fetchSeats: async (input) => {
      calls.seats += 1
      calls.seatInputs.push({ ...input })
      const items = serverSeats(input)
      return { items, total: items.length, available_count: items.filter((item) => item.available).length }
    },
    fetchAvailability: async (input) => {
      calls.availability += 1
      calls.availabilityInputs.push({ ...input })
      const items = serverSeats(input).filter((item) => item.available && matchFlags(item, input))
      let count = items.length
      const applyMismatch = mismatchMode === 'always' || (mismatchMode === 'once' && !mismatchUsed)
      if (applyMismatch) {
        mismatchUsed = true
        count += 1
      }
      return { available_count: count }
    },
    fetchOwnReservations: async () => {
      calls.own += 1
      calls.ownCalls += 1
      const own = reservations.filter((record) => record.owner === 'me').map(toReservation)
      return { items: own, total: own.length }
    },
    countAvailable: (seatList, filters, ownIds) => countAvailableSeats(seatList as SeatRecord[], filters, ownIds),
    findOwnSeatIds: (reservationsList, seatList, startISO, endISO) => findOwnReservedSeats(reservationsList, seatList, startISO, endISO),
    resolveSelection: (currentId, seatList, filters, ownIds, timeChanged) => (
      resolveSelectionAfterChange(currentId, seatList as SeatRecord[], filters, ownIds, timeChanged)
    ),
    isSeatSelectable: (seat, filters, ownIds) => isSeatSelectable(seat as SeatRecord, filters, ownIds),
  }

  return {
    deps,
    calls,
    occupy(seatId: number, owner: 'me' | 'other' = 'other') {
      reservations.push({
        id: nextId++,
        owner,
        seat_id: seatId,
        start_time: '2026-12-30T14:00:00+08:00',
        end_time: '2026-12-30T16:00:00+08:00',
        status: 'BOOKED',
      })
    },
    release(seatId: number) {
      for (let index = reservations.length - 1; index >= 0; index -= 1) {
        if (reservations[index].seat_id === seatId) reservations.splice(index, 1)
      }
    },
    setMismatch(mode: 'none' | 'once' | 'always') {
      mismatchMode = mode
      mismatchUsed = false
    },
    serverSeats,
  }
}

function stateFilters(input: SessionInput) {
  return { power: input.power, window: input.window, quiet: input.quiet }
}

describe('座位地图数据编排状态一致性', () => {
  it('反例1：原座位可用被外部占用后切换设施，余座、地图状态与原选择同步更新', async () => {
    const world = createWorld()
    world.occupy(19, 'other')
    world.occupy(20, 'other')
    world.occupy(21, 'other')
    const session = createRoomMapSession(world.deps)
    let state = await session.load(BASE_INPUT)
    assert.equal(state.availabilityCount, 1)
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, 18)
    const seatsCallsBefore = world.calls.seats

    world.occupy(18, 'other')
    const filterInput = { ...BASE_INPUT, power: true }
    state = await session.load(filterInput)

    assert.ok(world.calls.seats > seatsCallsBefore, '设施切换必须重新获取完整座位布局状态')
    assert.equal(world.calls.seats, seatsCallsBefore + 1)
    assert.equal(world.calls.availabilityInputs.at(-1)?.power, true)
    assert.equal(state.availabilityCount, 0)
    assert.equal(state.seats.find((seat) => seat.id === 18)?.available, false)
    assert.equal(countAvailableSeats(state.seats as SeatRecord[], stateFilters(filterInput)), 0)
    assert.equal(state.selectedSeatId, null)
    const classification = classifySeat(state.seats.find((seat) => seat.id === 18) as SeatRecord, stateFilters(filterInput), null, state.ownSeatIds)
    assert.equal(classification.state, 'unavailable')
    assert.equal(classification.selectable, false)
  })

  it('反例2：原座位不可用被外部释放后切换设施，座位恢复可选', async () => {
    const world = createWorld()
    world.occupy(18, 'other')
    const session = createRoomMapSession(world.deps)
    let state = await session.load(BASE_INPUT)
    const before = state.seats.find((seat) => seat.id === 18)
    assert.equal(before?.available, false)
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, null)

    world.release(18)
    state = await session.load({ ...BASE_INPUT, power: true })
    const after = state.seats.find((seat) => seat.id === 18)
    assert.equal(after?.available, true)
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], stateFilters({ ...BASE_INPUT, power: true })))
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, 18)
  })

  it('反例3：原有选择仍然合法时，设施切换保留选择', async () => {
    const world = createWorld()
    const session = createRoomMapSession(world.deps)
    let state = await session.load(BASE_INPUT)
    assert.equal(state.availabilityCount, 4)
    session.toggleSeat(18)
    const filterInput = { ...BASE_INPUT, power: true }
    state = await session.load(filterInput)
    assert.equal(state.selectedSeatId, 18)
    assert.equal(state.seats.find((seat) => seat.id === 18)?.available, true)
    assert.equal(state.availabilityCount, 3)
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], stateFilters(filterInput)))
  })

  it('反例4：可用总数不变但具体可选座位交换，地图与选择仍正确更新', async () => {
    const world = createWorld()
    world.occupy(19, 'other')
    world.occupy(20, 'other')
    world.occupy(21, 'other')
    const session = createRoomMapSession(world.deps)
    let state = await session.load(BASE_INPUT)
    assert.equal(state.availabilityCount, 1)
    session.toggleSeat(18)

    world.release(19)
    world.occupy(18, 'other')
    const filterInput = { ...BASE_INPUT, power: true }
    state = await session.load(filterInput)

    assert.equal(state.availabilityCount, 1)
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], stateFilters(filterInput)))
    assert.equal(state.seats.find((seat) => seat.id === 18)?.available, false)
    assert.equal(state.seats.find((seat) => seat.id === 19)?.available, true)
    assert.equal(state.selectedSeatId, null)
  })

  it('反例5：本人预约变化后重新识别本人座位与选择状态', async () => {
    const world = createWorld()
    const session = createRoomMapSession(world.deps)
    await session.load(BASE_INPUT)
    session.toggleSeat(18)
    assert.equal(session.getState().selectedSeatId, 18)

    world.occupy(18, 'me')
    let state = await session.load({ ...BASE_INPUT, quiet: true })
    assert.equal(world.calls.own, 2)
    assert.equal(state.ownSeatIds.has(18), true)
    assert.equal(state.seats.find((seat) => seat.id === 18)?.available, false)
    assert.equal(state.selectedSeatId, null)
    const classification = classifySeat(state.seats.find((seat) => seat.id === 18) as SeatRecord, stateFilters({ ...BASE_INPUT, quiet: true }), null, state.ownSeatIds)
    assert.equal(classification.state, 'mine')
    assert.equal(classification.selectable, false)

    world.release(18)
    state = await session.load({ ...BASE_INPUT, window: true })
    assert.equal(state.ownSeatIds.has(18), false)
    assert.equal(state.seats.find((seat) => seat.id === 18)?.available, true)
    assert.equal(state.seats.find((seat) => seat.id === 19)?.available, true)
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], stateFilters({ ...BASE_INPUT, window: true })))
  })

  it('反例6：快速切换设施与时段时旧响应不覆盖新状态，刷新期间阻止选择', async () => {
    const world = createWorld()
    const baseSession = createRoomMapSession(world.deps)
    await baseSession.load(BASE_INPUT)
    baseSession.toggleSeat(18)
    assert.equal(baseSession.getState().selectedSeatId, 18)

    const pendingOld: Array<{ resolve: (value: { items: SessionSeat[]; total: number; available_count: number }) => void; signal: AbortSignal }> = []
    const deps: SessionDeps = {
      ...world.deps,
      fetchSeats: (input, signal) => {
        if (input.quiet) {
          return new Promise((resolve) => {
            pendingOld.push({ resolve, signal })
          })
        }
        return world.deps.fetchSeats(input, signal)
      },
    }
    const session = createRoomMapSession(deps)
    await session.load(BASE_INPUT)
    session.toggleSeat(18)

    const oldLoad = session.load({ ...BASE_INPUT, quiet: true })
    await Promise.resolve()
    await Promise.resolve()
    assert.equal(session.getState().selectionBlocked, true)
    session.toggleSeat(19)
    assert.equal(session.getState().selectedSeatId, 18, '刷新期间不得依据旧状态改变选择')
    assert.equal(pendingOld.length, 1)

    const newInput: SessionInput = { ...BASE_INPUT, start: '16:00', end: '18:00', window: true }
    const newState = await session.load(newInput)
    assert.equal(newState.status, 'success')
    assert.equal(newState.lastInput?.start, '16:00')
    assert.equal(newState.selectedSeatId, null, '时段变化后应清除旧选择')
    assert.equal(pendingOld[0].signal.aborted, true)

    pendingOld[0].resolve({
      items: baseSeats().map((seat) => ({ ...seat, available: true })),
      total: 4,
      available_count: 4,
    })
    await oldLoad
    const finalState = session.getState()
    assert.equal(finalState.status, 'success')
    assert.equal(finalState.lastInput?.start, '16:00')
    assert.equal(finalState.availabilityCount, newState.availabilityCount)
    assert.equal(finalState.seats.find((seat) => seat.id === 18)?.available, true)
    assert.equal(finalState.selectedSeatId, null)
  })

  it('反例7：更新失败与接口暂时不一致时进入有限重试或可恢复反馈状态', async () => {
    const world = createWorld()
    let failOnce = true
    const failingDeps: SessionDeps = {
      ...world.deps,
      fetchSeats: async (input, signal) => {
        if (failOnce) {
          failOnce = false
          const error = new Error('network down')
          throw error
        }
        return world.deps.fetchSeats(input, signal)
      },
    }
    const session = createRoomMapSession(failingDeps)
    let state = await session.load(BASE_INPUT)
    assert.equal(state.status, 'error')
    assert.match(state.errorMessage, /网络|服务|重试/)
    assert.equal(state.seats.length, 0)
    assert.equal(state.selectionBlocked, true)
    state = await session.reload()
    assert.equal(state.status, 'success')
    assert.equal(state.seats.length, 4)

    const mismatchWorld = createWorld()
    const mismatchSession = createRoomMapSession(mismatchWorld.deps)
    mismatchWorld.setMismatch('once')
    const beforeSeatsCalls = mismatchWorld.calls.seats
    state = await mismatchSession.load(BASE_INPUT)
    assert.equal(state.status, 'success')
    assert.equal(mismatchWorld.calls.seats - beforeSeatsCalls, 2, '不一致时应有限重试一次')
    assert.equal(state.availabilityCount, countAvailableSeats(state.seats as SeatRecord[], stateFilters(BASE_INPUT)))

    const persistentWorld = createWorld()
    const persistentSession = createRoomMapSession(persistentWorld.deps)
    persistentWorld.setMismatch('always')
    const startCalls = persistentWorld.calls.seats
    state = await persistentSession.load(BASE_INPUT)
    assert.equal(state.status, 'error')
    assert.match(state.errorMessage, /重新加载|变化/)
    assert.equal(persistentWorld.calls.seats - startCalls, 2, '不得无限重试')
    assert.equal(state.seats.length, 0)
    assert.equal(state.availabilityCount, null)
    assert.equal(state.selectedSeatId, null)
    assert.equal(state.selectionBlocked, true)
    persistentWorld.setMismatch('none')
    state = await persistentSession.reload()
    assert.equal(state.status, 'success')
    assert.equal(state.availabilityCount, 4)
  })
})

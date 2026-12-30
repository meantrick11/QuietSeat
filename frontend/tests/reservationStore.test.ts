import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  createReservationCoordinator,
  type CoordinatorDeps,
  type CoordinatorStorage,
  type ReservationLike,
} from '../src/lib/reservationCoordinator.ts'
import {
  createReservationDataOrchestrator,
  type ReservationDataState,
} from '../src/lib/reservationData.ts'

class MemoryStorage implements CoordinatorStorage {
  private values = new Map<string, string>()
  getItem(key: string): string | null { return this.values.get(key) ?? null }
  setItem(key: string, value: string): void { this.values.set(key, value) }
  removeItem(key: string): void { this.values.delete(key) }
}

function record(overrides: Partial<ReservationLike> = {}): ReservationLike {
  return {
    id: 5,
    seat_id: 18,
    start_time: '2026-12-30T14:00:00+08:00',
    end_time: '2026-12-30T16:00:00+08:00',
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

function setup(overrides: Partial<CoordinatorDeps> = {}) {
  const state: ReservationDataState<ReservationLike> = {
    reservations: [],
    reservationsLoaded: false,
    reservationsLoading: false,
    reservationsError: '',
  }
  const deps: CoordinatorDeps = {
    storage: new MemoryStorage(),
    createReservation: async () => record({ id: 99, updated_at: '2026-12-30T13:51:00+08:00' }),
    fetchOwnReservations: async () => [],
    fetchReservation: async (id) => record({ id }),
    cancelReservation: async (id) => record({ id, status: 'CANCELLED', cancelled_at: '2026-12-30T13:50:00+08:00' }),
    checkInReservation: async (id) => record({
      id,
      status: 'CHECKED_IN',
      check_in_time: '2026-12-30T13:50:00+08:00',
      updated_at: '2026-12-30T13:50:01+08:00',
    }),
    checkOutReservation: async (id) => record({
      id,
      status: 'COMPLETED',
      check_out_time: '2026-12-30T15:00:00+08:00',
      updated_at: '2026-12-30T15:00:01+08:00',
    }),
    ...overrides,
  }
  const coordinator = createReservationCoordinator(deps)
  const orchestrator = createReservationDataOrchestrator(state)
  coordinator.subscribe((next) => orchestrator.handleCoordinator(next))
  orchestrator.handleCoordinator(coordinator.getState())
  return { coordinator, orchestrator, state }
}

describe('真实 Store 编排层：写入回执仅应用一次且不覆盖较新服务端读取', () => {
  it('旧签到回执在服务端读取 COMPLETED 后遇到无关创建也不会回退终态', async () => {
    const { coordinator, orchestrator, state } = setup()
    coordinator.bindAccount(1)
    await coordinator.performAction('check-in', 5)
    assert.equal(state.reservations.find((item) => item.id === 5)?.status, 'CHECKED_IN')

    const completed = record({
      id: 5,
      status: 'COMPLETED',
      check_in_time: '2026-12-30T13:50:00+08:00',
      check_out_time: '2026-12-30T17:00:00+08:00',
      updated_at: '2026-12-30T17:00:00+08:00',
    })
    orchestrator.applyLoadedList([completed])
    assert.equal(state.reservations[0].status, 'COMPLETED')
    assert.equal(state.reservationsLoaded, true)

    await coordinator.create({
      seatId: 19,
      roomId: 3,
      startISO: '2026-12-30T18:00:00+08:00',
      endISO: '2026-12-30T19:00:00+08:00',
      baselineIds: [],
    })
    assert.equal(state.reservations.find((item) => item.id === 5)?.status, 'COMPLETED')
    assert.ok(state.reservations.find((item) => item.id === 99))
    assert.equal(state.reservations.length, 2)

    const staleApplied = orchestrator.applyReceipt(record({
      id: 5,
      status: 'CHECKED_IN',
      check_in_time: '2026-12-30T13:50:00+08:00',
      updated_at: '2026-12-30T13:50:01+08:00',
    }))
    assert.equal(staleApplied, false)
    assert.equal(state.reservations.find((item) => item.id === 5)?.status, 'COMPLETED')

    orchestrator.handleCoordinator(coordinator.getState())
    orchestrator.handleCoordinator(coordinator.getState())
    assert.equal(state.reservations.length, 2)
    assert.equal(state.reservations.find((item) => item.id === 5)?.status, 'COMPLETED')
  })

  it('较新回执可以应用，终态不被非终态回执覆盖，账号切换清空列表', async () => {
    const { coordinator, orchestrator, state } = setup()
    coordinator.bindAccount(2)
    orchestrator.applyLoadedList([record({ id: 6, status: 'BOOKED', updated_at: '2026-12-30T10:00:00+08:00' })])
    const newer = orchestrator.applyReceipt(record({
      id: 6,
      status: 'CHECKED_IN',
      check_in_time: '2026-12-30T13:50:00+08:00',
      updated_at: '2026-12-30T13:50:01+08:00',
    }))
    assert.equal(newer, true)
    assert.equal(state.reservations[0].status, 'CHECKED_IN')

    orchestrator.applyLoadedList([record({
      id: 6,
      status: 'COMPLETED',
      check_in_time: '2026-12-30T13:50:00+08:00',
      check_out_time: '2026-12-30T17:00:00+08:00',
      updated_at: '2026-12-30T17:00:00+08:00',
    })])
    const terminal = orchestrator.applyReceipt(record({
      id: 6,
      status: 'CHECKED_IN',
      check_in_time: '2026-12-30T13:50:00+08:00',
      updated_at: '2026-12-30T17:00:01+08:00',
    }))
    assert.equal(terminal, false)
    assert.equal(state.reservations[0].status, 'COMPLETED')

    coordinator.bindAccount(3)
    assert.deepEqual(state.reservations, [])
    assert.equal(state.reservationsLoaded, false)
    assert.equal(state.reservationsError, '')
  })

  it('读取不完整错误保留提示，成功读取清除错误', () => {
    const state: ReservationDataState<ReservationLike> = {
      reservations: [],
      reservationsLoaded: false,
      reservationsLoading: false,
      reservationsError: '',
    }
    const orchestrator = createReservationDataOrchestrator(state)
    orchestrator.beginLoad()
    assert.equal(state.reservationsLoading, true)
    orchestrator.applyLoadError('本人预约列表读取不完整，请重试。')
    assert.equal(state.reservationsLoading, false)
    assert.match(state.reservationsError, /不完整/)
    assert.equal(state.reservationsLoaded, false)
    orchestrator.applyLoadedList([record({ id: 7 })])
    assert.equal(state.reservationsError, '')
    assert.equal(state.reservationsLoaded, true)
    assert.equal(state.reservations.length, 1)
  })
})

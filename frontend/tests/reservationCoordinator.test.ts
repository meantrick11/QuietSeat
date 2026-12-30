import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  PENDING_INTENT_STORAGE_KEY,
  canApplyRead,
  createReservationCoordinator,
  readStampOf,
  type CoordinatorDeps,
  type CoordinatorStorage,
  type ReservationLike,
} from '../src/lib/reservationCoordinator.ts'

class FakeApiError extends Error {
  readonly status: number
  readonly code: string

  constructor(status: number, code: string) {
    super(`${status} ${code}`)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

class MemoryStorage implements CoordinatorStorage {
  private values = new Map<string, string>()

  getItem(key: string): string | null {
    return this.values.has(key) ? this.values.get(key)! : null
  }

  setItem(key: string, value: string): void {
    this.values.set(key, value)
  }

  removeItem(key: string): void {
    this.values.delete(key)
  }
}

function reservation(overrides: Partial<ReservationLike> = {}): ReservationLike {
  return {
    id: 100,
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

interface Deferred<T> {
  promise: Promise<T>
  resolve: (value: T) => void
  reject: (error: unknown) => void
}

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void
  let reject!: (error: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function makeDeps(overrides: Partial<CoordinatorDeps> = {}) {
  const calls = {
    create: 0,
    own: 0,
    detail: 0,
    cancel: 0,
    checkIn: 0,
    checkOut: 0,
  }
  const deps: CoordinatorDeps = {
    storage: new MemoryStorage(),
    createReservation: async (input) => {
      calls.create += 1
      return reservation({
        id: 101,
        seat_id: input.seat_id,
        start_time: input.start_time,
        end_time: input.end_time,
      })
    },
    fetchOwnReservations: async () => {
      calls.own += 1
      return []
    },
    fetchReservation: async (id) => {
      calls.detail += 1
      return reservation({ id })
    },
    cancelReservation: async (id) => {
      calls.cancel += 1
      return reservation({ id, status: 'CANCELLED', cancelled_at: '2026-12-30T10:00:00+08:00' })
    },
    checkInReservation: async (id) => {
      calls.checkIn += 1
      return reservation({ id, status: 'CHECKED_IN', check_in_time: '2026-12-30T13:55:00+08:00' })
    },
    checkOutReservation: async (id) => {
      calls.checkOut += 1
      return reservation({ id, status: 'COMPLETED', check_out_time: '2026-12-30T15:00:00+08:00' })
    },
    ...overrides,
  }
  return { deps, calls }
}

const CREATE_INPUT = {
  seatId: 18,
  roomId: 3,
  startISO: '2026-12-30T14:00:00+08:00',
  endISO: '2026-12-30T16:00:00+08:00',
}

describe('预约请求协调器：写锁、防重复与持久意图', () => {
  it('连击只发一次 POST，意图在 POST 前落盘且不包含任何认证凭据', async () => {
    const storage = new MemoryStorage()
    const pending = deferred<ReservationLike>()
    let savedBeforePost = false
    let storedSnapshot = ''
    const { deps, calls } = makeDeps({
      createReservation: (input) => {
        calls.create += 1
        savedBeforePost = storage.getItem(PENDING_INTENT_STORAGE_KEY) !== null
        storedSnapshot = storage.getItem(PENDING_INTENT_STORAGE_KEY) ?? ''
        return pending.promise
      },
      storage,
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(7)

    const first = coordinator.create({ ...CREATE_INPUT, baselineIds: [50] })
    const second = coordinator.create({ ...CREATE_INPUT, baselineIds: [50] })
    assert.equal(calls.create, 1)
    assert.equal(savedBeforePost, true)
    assert.equal(coordinator.getState().createPhase, 'submitting')
    const lower = storedSnapshot.toLowerCase()
    for (const forbidden of ['password', 'cookie', 'token', 'session', 'authorization']) {
      assert.equal(lower.includes(forbidden), false, `待核对意图不得包含 ${forbidden}`)
    }
    const stored = JSON.parse(storedSnapshot) as Record<string, unknown>
    assert.equal(stored.accountId, 7)
    assert.equal(stored.seatId, 18)

    pending.resolve(reservation({ id: 101 }))
    const [one, two] = await Promise.all([first, second])
    assert.equal(one.createPhase, 'accepted')
    assert.equal(two.acceptedReservation?.id, 101)
    assert.equal(calls.create, 1)
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
    assert.ok(coordinator.getState().dataVersion >= 2)
  })

  it('确认弹窗在基线读取期间再次确认不会重复发送 POST', async () => {
    const baseline = deferred<ReservationLike[]>()
    const { deps, calls } = makeDeps({
      fetchOwnReservations: () => {
        calls.own += 1
        return baseline.promise
      },
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(7)
    const first = coordinator.create(CREATE_INPUT)
    const second = coordinator.create(CREATE_INPUT)
    assert.equal(calls.create, 0)
    baseline.resolve([])
    await Promise.all([first, second])
    assert.equal(calls.create, 1)
    assert.equal(coordinator.getState().createPhase, 'accepted')
  })

  it('四类 409 与受限、会话过期按精确 code 恢复并清除意图，不改写原记录', async () => {
    const cases: Array<[number, string, string]> = [
      [409, 'SEAT_TIME_CONFLICT', 'seat-conflict'],
      [409, 'USER_TIME_CONFLICT', 'user-conflict'],
      [409, 'DAILY_QUOTA_EXCEEDED', 'quota-exceeded'],
      [409, 'RESERVATION_STATE_CONFLICT', 'state-conflict'],
      [403, 'ACCOUNT_RESTRICTED', 'restricted'],
      [401, 'UNAUTHENTICATED', 'unauthorized'],
      [401, 'INVALID_CREDENTIALS', 'invalid-credentials'],
      [422, 'INVALID_RESERVATION', 'validation'],
      [404, 'NOT_FOUND', 'not-found'],
    ]
    for (const [status, code, expected] of cases) {
      const storage = new MemoryStorage()
      const { deps, calls } = makeDeps({
        createReservation: async () => {
          calls.create += 1
          throw new FakeApiError(status, code)
        },
        storage,
      })
      const coordinator = createReservationCoordinator(deps)
      coordinator.bindAccount(8)
      await coordinator.create({ ...CREATE_INPUT, baselineIds: [] })
      const state = coordinator.getState()
      assert.equal(state.createPhase, 'rejected', `${status} ${code}`)
      assert.equal(state.createRecovery, expected, `${status} ${code}`)
      assert.equal(state.intent, null)
      assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
      assert.equal(calls.create, 1)
    }
  })

  it('回执丢失只读定位唯一新记录，排除创建前旧记录与取消记录，不再次 POST', async () => {
    const storage = new MemoryStorage()
    const ownItems: ReservationLike[] = [
      reservation({ id: 50, status: 'CANCELLED' }),
      reservation({ id: 55, status: 'BOOKED' }),
      reservation({ id: 60, seat_id: 19 }),
    ]
    const { deps, calls } = makeDeps({
      createReservation: async () => {
        calls.create += 1
        throw new FakeApiError(503, 'HTTP_503')
      },
      fetchOwnReservations: async () => {
        calls.own += 1
        return ownItems
      },
      storage,
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(9)
    await coordinator.create({ ...CREATE_INPUT, baselineIds: [50, 55] })
    assert.equal(coordinator.getState().createPhase, 'pending')
    assert.equal(coordinator.getState().acceptedReservation, null)
    assert.notEqual(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)

    ownItems.push(reservation({ id: 99, seat_id: 18 }))
    await coordinator.reconcileCreate()
    const state = coordinator.getState()
    assert.equal(state.createPhase, 'accepted')
    assert.equal(state.acceptedReservation?.id, 99)
    assert.equal(state.intent, null)
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
    assert.equal(calls.create, 1)
  })

  it('服务端已写但响应未返回后强制刷新：恢复意图并只读定位，不自动 POST 不重复创建', async () => {
    const storage = new MemoryStorage()
    const lost = makeDeps({
      createReservation: () => {
        lost.calls.create += 1
        return new Promise<ReservationLike>(() => {})
      },
      storage,
    })
    const first = createReservationCoordinator(lost.deps)
    first.bindAccount(11)
    void first.create({ ...CREATE_INPUT, baselineIds: [] })
    assert.notEqual(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)

    const reloaded = makeDeps({
      fetchOwnReservations: async () => {
        reloaded.calls.own += 1
        return [reservation({ id: 77, seat_id: 18 })]
      },
      storage,
    })
    const restored = createReservationCoordinator(reloaded.deps)
    restored.bindAccount(11)
    assert.equal(restored.getState().createPhase, 'pending')
    assert.equal(restored.getState().intent?.seatId, 18)
    assert.equal(reloaded.calls.create, 0)
    await restored.reconcileCreate()
    assert.equal(restored.getState().createPhase, 'accepted')
    assert.equal(restored.getState().acceptedReservation?.id, 77)
    assert.equal(reloaded.calls.create, 0)
    assert.equal(reloaded.calls.own, 1)
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
  })

  it('已保存意图但请求未真正发出时查无记录仍保持待核对，不误判成功', async () => {
    const storage = new MemoryStorage()
    const lost = makeDeps({
      createReservation: () => {
        lost.calls.create += 1
        return new Promise<ReservationLike>(() => {})
      },
      storage,
    })
    const first = createReservationCoordinator(lost.deps)
    first.bindAccount(12)
    void first.create({ ...CREATE_INPUT, baselineIds: [] })

    const reloaded = makeDeps({
      fetchOwnReservations: async () => {
        reloaded.calls.own += 1
        return [reservation({ id: 50, seat_id: 18, status: 'CANCELLED' })]
      },
      storage,
    })
    const restored = createReservationCoordinator(reloaded.deps)
    restored.bindAccount(12)
    await restored.reconcileCreate()
    const state = restored.getState()
    assert.equal(state.createPhase, 'pending')
    assert.equal(state.acceptedReservation, null)
    assert.ok(state.intent)
    assert.notEqual(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
    assert.equal(reloaded.calls.create, 0)
  })

  it('账号切换不继承或展示其他账号未决意图，切换前旧响应不能覆盖新账号', async () => {
    const storage = new MemoryStorage()
    const slowCreate = deferred<ReservationLike>()
    const { deps } = makeDeps({
      createReservation: () => slowCreate.promise,
      storage,
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(21)
    const pendingCreate = coordinator.create({ ...CREATE_INPUT, baselineIds: [] })
    coordinator.bindAccount(22)
    let state = coordinator.getState()
    assert.equal(state.accountId, 22)
    assert.equal(state.intent, null)
    assert.equal(state.createPhase, 'idle')
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)

    slowCreate.resolve(reservation({ id: 300 }))
    await pendingCreate
    state = coordinator.getState()
    assert.equal(state.accountId, 22)
    assert.equal(state.acceptedReservation, null)
    assert.equal(state.createPhase, 'idle')
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)

    coordinator.bindAccount(21)
    assert.equal(coordinator.getState().intent, null)
    assert.equal(coordinator.getState().createPhase, 'idle')
  })

  it('强制刷新恢复后若登录其他账号则清除原账号未决意图', async () => {
    const storage = new MemoryStorage()
    const lost = makeDeps({
      createReservation: () => {
        lost.calls.create += 1
        return new Promise<ReservationLike>(() => {})
      },
      storage,
    })
    const first = createReservationCoordinator(lost.deps)
    first.bindAccount(31)
    void first.create({ ...CREATE_INPUT, baselineIds: [] })
    assert.notEqual(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)

    const other = createReservationCoordinator(makeDeps({ storage }).deps)
    other.bindAccount(32)
    assert.equal(other.getState().intent, null)
    assert.equal(other.getState().createPhase, 'idle')
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
  })

  it('写操作重复触发只发一次请求，409 状态冲突按恢复处理，未知结果只读核对', async () => {
    const cancelDeferred = deferred<ReservationLike>()
    const { deps, calls } = makeDeps({
      cancelReservation: () => {
        calls.cancel += 1
        return cancelDeferred.promise
      },
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(41)
    const first = coordinator.performAction('cancel', 5)
    const second = coordinator.performAction('cancel', 5)
    assert.equal(calls.cancel, 1)
    assert.equal(coordinator.getState().actionPhase, 'submitting')
    cancelDeferred.resolve(reservation({ id: 5, status: 'CANCELLED' }))
    await Promise.all([first, second])
    assert.equal(calls.cancel, 1)
    assert.equal(coordinator.getState().actionPhase, 'done')
    assert.equal(coordinator.getState().actionReservation?.status, 'CANCELLED')
    assert.equal(coordinator.getState().pendingAction, null)

    const conflict = makeDeps({
      checkInReservation: async () => {
        conflict.calls.checkIn += 1
        throw new FakeApiError(409, 'RESERVATION_STATE_CONFLICT')
      },
    })
    const conflictCoordinator = createReservationCoordinator(conflict.deps)
    conflictCoordinator.bindAccount(41)
    await conflictCoordinator.performAction('check-in', 6)
    assert.equal(conflictCoordinator.getState().actionPhase, 'failed')
    assert.equal(conflictCoordinator.getState().actionRecovery, 'state-conflict')
    assert.equal(conflict.calls.checkIn, 1)

    const lostAction = makeDeps({
      checkOutReservation: async () => {
        lostAction.calls.checkOut += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchReservation: async (id) => {
        lostAction.calls.detail += 1
        return reservation({ id, status: 'COMPLETED', check_out_time: '2026-12-30T15:00:00+08:00' })
      },
    })
    const actionCoordinator = createReservationCoordinator(lostAction.deps)
    actionCoordinator.bindAccount(41)
    await actionCoordinator.performAction('check-out', 7)
    assert.equal(actionCoordinator.getState().actionPhase, 'pending')
    assert.equal(actionCoordinator.getState().pendingAction?.reservationId, 7)
    await actionCoordinator.reconcileAction()
    assert.equal(actionCoordinator.getState().actionPhase, 'done')
    assert.equal(actionCoordinator.getState().actionReservation?.status, 'COMPLETED')
    assert.equal(lostAction.calls.checkOut, 1)
    assert.equal(lostAction.calls.detail, 1)
  })

  it('写前旧读晚到不能覆盖写后新状态，旧账号读同样被丢弃', async () => {
    const coordinator = createReservationCoordinator(makeDeps().deps)
    coordinator.bindAccount(51)
    const beforeWrite = readStampOf(coordinator.getState())
    await coordinator.create({ ...CREATE_INPUT, baselineIds: [] })
    assert.equal(coordinator.getState().createPhase, 'accepted')
    assert.equal(canApplyRead(beforeWrite, coordinator.getState()), false, '写前旧 GET 晚到必须丢弃')
    const afterWrite = readStampOf(coordinator.getState())
    assert.equal(canApplyRead(afterWrite, coordinator.getState()), true)
    coordinator.bindAccount(52)
    assert.equal(canApplyRead(afterWrite, coordinator.getState()), false, '旧账号响应不得覆盖新账号')
  })

  it('多条疑似匹配保持待核对不猜测，显式放弃清除本地意图', async () => {
    const storage = new MemoryStorage()
    const lost = makeDeps({
      createReservation: () => {
        lost.calls.create += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchOwnReservations: async () => [
        reservation({ id: 201, seat_id: 18 }),
        reservation({ id: 202, seat_id: 18 }),
      ],
      storage,
    })
    const coordinator = createReservationCoordinator(lost.deps)
    coordinator.bindAccount(61)
    await coordinator.create({ ...CREATE_INPUT, baselineIds: [] })
    await coordinator.reconcileCreate()
    assert.equal(coordinator.getState().createPhase, 'pending')
    assert.equal(coordinator.getState().acceptedReservation, null)
    assert.ok(coordinator.getState().intent)
    assert.equal(coordinator.getState().createMessage, '找到多条疑似预约，请核对后再处理。')
    coordinator.abandonCreate()
    assert.equal(coordinator.getState().createPhase, 'idle')
    assert.equal(coordinator.getState().intent, null)
    assert.equal(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
  })

  it('恢复旧存储时只读取非敏感白名单字段，不保留额外认证字段', async () => {
    const storage = new MemoryStorage()
    storage.setItem(PENDING_INTENT_STORAGE_KEY, JSON.stringify({
      id: '71-1-1',
      accountId: 71,
      seatId: 18,
      roomId: 3,
      startISO: CREATE_INPUT.startISO,
      endISO: CREATE_INPUT.endISO,
      baselineIds: [],
      createdAt: 1,
      ['password']: 'leak',
      ['cookie']: 'quietseat_session=leak',
      ['token']: 'leak-token',
    }))
    const coordinator = createReservationCoordinator(makeDeps({ storage }).deps)
    coordinator.bindAccount(71)
    const intent = coordinator.getState().intent as unknown as Record<string, unknown>
    assert.ok(intent)
    assert.equal('password' in intent, false)
    assert.equal('cookie' in intent, false)
    assert.equal('token' in intent, false)
  })

  it('取消回执核对：详情仍为 BOOKED 时保持待核对，CANCELLED 才确认恢复', async () => {
    const world = { detail: reservation({ id: 5, status: 'BOOKED' }) }
    const { deps, calls } = makeDeps({
      cancelReservation: async () => {
        calls.cancel += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchReservation: async () => {
        calls.detail += 1
        return world.detail
      },
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(71)
    await coordinator.performAction('cancel', 5)
    assert.equal(coordinator.getState().actionPhase, 'pending')
    assert.equal(coordinator.getState().pendingAction?.kind, 'cancel')

    await coordinator.reconcileAction()
    let state = coordinator.getState()
    assert.equal(state.actionPhase, 'pending')
    assert.equal(state.actionReservation, null)
    assert.equal(state.pendingAction?.reservationId, 5)
    assert.match(state.actionMessage, /仍待核对|尚未确认/)
    assert.equal(calls.cancel, 1)

    world.detail = reservation({
      id: 5,
      status: 'CANCELLED',
      cancelled_at: '2026-12-30T13:00:00+08:00',
      updated_at: '2026-12-30T13:00:00+08:00',
    })
    await coordinator.reconcileAction()
    state = coordinator.getState()
    assert.equal(state.actionPhase, 'done')
    assert.equal(state.actionReservation?.status, 'CANCELLED')
    assert.equal(state.pendingAction, null)
    assert.equal(calls.cancel, 1)
    assert.equal(calls.detail, 2)
  })

  it('取消未生效且进入其他终态时解释实际状态，不视为完成也不清除为成功', async () => {
    const { deps, calls } = makeDeps({
      cancelReservation: async () => {
        calls.cancel += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchReservation: async (id) => reservation({
        id,
        status: 'COMPLETED',
        check_in_time: '2026-12-30T13:55:00+08:00',
        check_out_time: '2026-12-30T15:00:00+08:00',
        updated_at: '2026-12-30T15:00:00+08:00',
      }),
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(72)
    await coordinator.performAction('cancel', 6)
    await coordinator.reconcileAction()
    const state = coordinator.getState()
    assert.equal(state.actionPhase, 'failed')
    assert.equal(state.pendingAction, null)
    assert.match(state.actionMessage, /已完成/)
    assert.match(state.actionMessage, /取消未生效/)
    assert.equal(calls.cancel, 1)
  })

  it('签到回执核对：原状态保持待核对，有签到事实的后续状态可确认，NO_SHOW 不确认', async () => {
    const cases = [
      { status: 'BOOKED', checkIn: null, expected: 'pending' },
      { status: 'CHECKED_IN', checkIn: '2026-12-30T13:55:00+08:00', expected: 'done' },
      { status: 'COMPLETED', checkIn: '2026-12-30T13:55:00+08:00', expected: 'done' },
      { status: 'NO_SHOW', checkIn: null, expected: 'failed' },
    ] as const
    for (const item of cases) {
      let calls = 0
      const { deps } = makeDeps({
        checkInReservation: async () => {
          calls += 1
          throw new FakeApiError(0, 'TIMEOUT')
        },
        fetchReservation: async (id) => reservation({
          id,
          status: item.status,
          check_in_time: item.checkIn,
          check_out_time: item.status === 'COMPLETED' ? '2026-12-30T17:00:00+08:00' : null,
          updated_at: '2026-12-30T17:00:00+08:00',
        }),
      })
      const coordinator = createReservationCoordinator(deps)
      coordinator.bindAccount(73)
      await coordinator.performAction('check-in', 7)
      await coordinator.reconcileAction()
      const state = coordinator.getState()
      assert.equal(state.actionPhase, item.expected, item.status)
      assert.equal(calls, 1)
      if (item.expected === 'pending') {
        assert.equal(state.actionReservation, null)
        assert.equal(state.pendingAction?.kind, 'check-in')
        assert.match(state.actionMessage, /仍待核对|尚未确认/)
      } else if (item.expected === 'done') {
        assert.equal(state.actionReservation?.status, item.status)
        assert.equal(state.pendingAction, null)
      } else {
        assert.equal(state.pendingAction, null)
        assert.match(state.actionMessage, /已违约/)
        assert.match(state.actionMessage, /签到未生效/)
        assert.notEqual(state.actionMessage, '已核对最新预约状态。')
      }
    }
  })

  it('提前结束回执核对：CHECKED_IN 保持待核对并支持继续查询，COMPLETED 确认，其他终态解释未生效', async () => {
    const world = { detail: reservation({ id: 8, status: 'CHECKED_IN', check_in_time: '2026-12-30T13:55:00+08:00' }) }
    let actions = 0
    const { deps } = makeDeps({
      checkOutReservation: async () => {
        actions += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchReservation: async () => world.detail,
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(74)
    await coordinator.performAction('check-out', 8)
    await coordinator.reconcileAction()
    let state = coordinator.getState()
    assert.equal(state.actionPhase, 'pending')
    assert.equal(state.pendingAction?.kind, 'check-out')
    assert.equal(state.actionReservation, null)
    assert.match(state.actionMessage, /仍待核对|尚未确认/)
    assert.equal(actions, 1)

    world.detail = reservation({
      id: 8,
      status: 'COMPLETED',
      check_in_time: '2026-12-30T13:55:00+08:00',
      check_out_time: '2026-12-30T15:00:00+08:00',
      updated_at: '2026-12-30T15:00:00+08:00',
    })
    await coordinator.reconcileAction()
    state = coordinator.getState()
    assert.equal(state.actionPhase, 'done')
    assert.equal(state.actionReservation?.status, 'COMPLETED')
    assert.equal(state.pendingAction, null)
    assert.equal(actions, 1)

    const otherWorld = { detail: reservation({ id: 9, status: 'CANCELLED', cancelled_at: '2026-12-30T13:00:00+08:00' }) }
    let otherActions = 0
    const other = makeDeps({
      checkOutReservation: async () => {
        otherActions += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchReservation: async () => otherWorld.detail,
    })
    const otherCoordinator = createReservationCoordinator(other.deps)
    otherCoordinator.bindAccount(74)
    await otherCoordinator.performAction('check-out', 9)
    await otherCoordinator.reconcileAction()
    const failed = otherCoordinator.getState()
    assert.equal(failed.actionPhase, 'failed')
    assert.equal(failed.pendingAction, null)
    assert.match(failed.actionMessage, /已取消/)
    assert.match(failed.actionMessage, /提前结束未生效/)
    assert.equal(otherActions, 1)
  })

  it('不完整预约列表不能确认待核对创建', async () => {
    const storage = new MemoryStorage()
    const { deps, calls } = makeDeps({
      createReservation: async () => {
        calls.create += 1
        throw new FakeApiError(0, 'TIMEOUT')
      },
      fetchOwnReservations: async () => {
        calls.own += 1
        const error = new Error('预约列表读取不完整：分页出现重复记录')
        error.name = 'IncompleteListError'
        throw error
      },
      storage,
    })
    const coordinator = createReservationCoordinator(deps)
    coordinator.bindAccount(75)
    await coordinator.create({ ...CREATE_INPUT, baselineIds: [] })
    await coordinator.reconcileCreate()
    const state = coordinator.getState()
    assert.equal(state.createPhase, 'pending')
    assert.equal(state.acceptedReservation, null)
    assert.ok(state.intent)
    assert.notEqual(storage.getItem(PENDING_INTENT_STORAGE_KEY), null)
    assert.equal(calls.create, 1)
  })

  it('存储不可用、写入异常或回读失败时阻止创建 POST 并提示', async () => {
    const noStore = makeDeps({ storage: null })
    const c1 = createReservationCoordinator(noStore.deps)
    c1.bindAccount(81)
    let state = await c1.create({ ...CREATE_INPUT, baselineIds: [] })
    assert.equal(state.createPhase, 'rejected')
    assert.equal(state.createRecovery, 'storage-error')
    assert.match(state.createMessage, /保存|存储/)
    assert.match(state.createMessage, /未提交/)
    assert.equal(state.intent, null)
    assert.equal(noStore.calls.create, 0)

    const throwingStorage: CoordinatorStorage = {
      getItem: () => null,
      setItem: () => {
        throw new Error('QuotaExceededError')
      },
      removeItem: () => {},
    }
    const throwing = makeDeps({ storage: throwingStorage })
    const c2 = createReservationCoordinator(throwing.deps)
    c2.bindAccount(82)
    state = await c2.create({ ...CREATE_INPUT, baselineIds: [] })
    assert.equal(state.createPhase, 'rejected')
    assert.equal(state.createRecovery, 'storage-error')
    assert.equal(state.intent, null)
    assert.equal(throwing.calls.create, 0)

    const noopStorage: CoordinatorStorage = {
      getItem: () => null,
      setItem: () => {},
      removeItem: () => {},
    }
    const noop = makeDeps({ storage: noopStorage })
    const c3 = createReservationCoordinator(noop.deps)
    c3.bindAccount(83)
    state = await c3.create({ ...CREATE_INPUT, baselineIds: [] })
    assert.equal(state.createPhase, 'rejected')
    assert.equal(state.createRecovery, 'storage-error')
    assert.equal(state.intent, null)
    assert.equal(noop.calls.create, 0)

    const fresh = createReservationCoordinator(makeDeps({ storage: throwingStorage }).deps)
    fresh.bindAccount(82)
    assert.equal(fresh.getState().createPhase, 'idle')
    assert.equal(fresh.getState().intent, null)
  })
})

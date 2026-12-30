import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  clearAdminIntent, readAdminIntent, saveAdminIntent, validateIntent,
  type AdminIntent, type AdminIntentKind, type IntentStorage,
} from '../src/lib/adminIntent.ts'
import {
  auditMatchesIntent,
  type AuditEvidence,
} from '../src/lib/adminConsistency.ts'
import {
  prepareAdminIntent, recoverAdminIntent,
} from '../src/lib/adminRecovery.ts'
import {
  normalizeScheduleTime, parseAbsoluteInstant, sameInstantValue,
  sameNullableInstantValue, sameScheduleTimeValue,
} from '../src/lib/adminTime.ts'
import type {
  AdminAuditLog, AdminClosure, AdminReservation, AdminRoomDetail, AdminRoomListItem,
  AdminSeat, AdminUser,
} from '../src/api/admin.ts'
import { isAdminScopeCurrent, syncAdminAccount } from '../src/stores/admin.ts'

class MemoryStorage implements IntentStorage {
  data = new Map<string, string>()
  failWrite = false

  getItem(key: string): string | null {
    return this.data.get(key) ?? null
  }

  setItem(key: string, value: string): void {
    if (this.failWrite) throw new Error('quota')
    this.data.set(key, value)
  }

  removeItem(key: string): void {
    this.data.delete(key)
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

interface MockState {
  audits: AdminAuditLog[]
  rooms: AdminRoomListItem[]
  details: Map<number, AdminRoomDetail>
  users: AdminUser[]
  reservations: AdminReservation[]
  closures: Map<number, AdminClosure[]>
  calls: { method: string; path: string; search: URLSearchParams }[]
  fail?: (method: string, path: string) => boolean
}

function createMockState(partial: Partial<MockState> = {}): MockState {
  return {
    audits: partial.audits ?? [],
    rooms: partial.rooms ?? [],
    details: partial.details ?? new Map(),
    users: partial.users ?? [],
    reservations: partial.reservations ?? [],
    closures: partial.closures ?? new Map(),
    calls: [],
    fail: partial.fail,
  }
}

function paginate<T>(items: T[], search: URLSearchParams) {
  const page = Number(search.get('page') ?? '1')
  const pageSize = Number(search.get('page_size') ?? '20')
  const start = (page - 1) * pageSize
  return { items: items.slice(start, start + pageSize), total: items.length, page, page_size: pageSize }
}

function installMockApi(state: MockState): void {
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const method = (init?.method ?? 'GET').toUpperCase()
    const raw = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url
    const url = new URL(raw, 'http://127.0.0.1')
    state.calls.push({ method, path: url.pathname, search: new URLSearchParams(url.search) })
    if (method !== 'GET') throw new Error(`恢复过程不应发送写请求: ${method} ${url.pathname}`)
    if (state.fail?.(method, url.pathname)) return jsonResponse({ code: 'INTERNAL_ERROR', message: '受控故障' }, 500)
    const search = url.searchParams

    if (url.pathname === '/api/admin/audit-logs') {
      let rows = state.audits.slice()
      const operator = search.get('operator_id')
      if (operator) rows = rows.filter((row) => row.operator_id === Number(operator))
      const table = search.get('table_name')
      if (table) rows = rows.filter((row) => row.table_name === table)
      const recordId = search.get('record_id')
      if (recordId) rows = rows.filter((row) => row.record_id === recordId)
      const operation = search.get('operation')
      if (operation) rows = rows.filter((row) => row.operation === operation)
      rows.sort((a, b) => {
        const diff = Date.parse(b.created_at) - Date.parse(a.created_at)
        return diff !== 0 ? diff : b.id - a.id
      })
      return jsonResponse(paginate(rows, search))
    }
    const closureMatch = /^\/api\/admin\/rooms\/(\d+)\/closures$/.exec(url.pathname)
    if (closureMatch) {
      return jsonResponse(paginate(state.closures.get(Number(closureMatch[1])) ?? [], search))
    }
    const detailMatch = /^\/api\/admin\/rooms\/(\d+)$/.exec(url.pathname)
    if (detailMatch) {
      const detail = state.details.get(Number(detailMatch[1]))
      if (!detail) return jsonResponse({ code: 'NOT_FOUND', message: '空间不存在' }, 404)
      return jsonResponse(detail)
    }
    if (url.pathname === '/api/admin/rooms') {
      let rows = state.rooms.slice()
      const q = search.get('q')
      if (q) rows = rows.filter((row) => `${row.name} ${row.building} ${row.description ?? ''}`.includes(q))
      const status = search.get('status')
      if (status) rows = rows.filter((row) => row.status === status)
      return jsonResponse(paginate(rows, search))
    }
    if (url.pathname === '/api/admin/users') {
      let rows = state.users.slice()
      const q = search.get('q')
      if (q) rows = rows.filter((row) => row.username.includes(q) || row.real_name.includes(q))
      const restricted = search.get('restricted')
      if (restricted === 'true') {
        rows = rows.filter((row) => Boolean(row.restricted_until && Date.parse(row.restricted_until) > Date.now()))
      } else if (restricted === 'false') {
        rows = rows.filter((row) => !row.restricted_until || Date.parse(row.restricted_until) <= Date.now())
      }
      return jsonResponse(paginate(rows, search))
    }
    if (url.pathname === '/api/admin/reservations') {
      let rows = state.reservations.slice()
      const room = search.get('room_id')
      if (room) rows = rows.filter((row) => row.room_id === Number(room))
      const seat = search.get('seat_id')
      if (seat) rows = rows.filter((row) => row.seat_id === Number(seat))
      const user = search.get('user_id')
      if (user) rows = rows.filter((row) => row.user_id === Number(user))
      const status = search.get('status')
      if (status) rows = rows.filter((row) => row.status === status)
      const q = search.get('q')
      if (q) rows = rows.filter((row) => row.username.includes(q) || row.real_name.includes(q))
      return jsonResponse(paginate(rows, search))
    }
    return jsonResponse({ code: 'NOT_FOUND', message: '接口不存在' }, 404)
  }) as typeof fetch
}

const BASE_BASELINE = { latestAuditId: 100, latestAuditCreatedAt: '2026-12-30T05:00:00Z' }
const BASE_NOW = new Date('2026-12-30T05:30:00Z')
const AUDIT_CREATED = '2026-12-30T05:31:00Z'

function makeIntent(
  kind: AdminIntentKind,
  target: Record<string, string | number | boolean | null>,
  options: { baseline?: { latestAuditId: number; latestAuditCreatedAt: string | null }; now?: Date; userId?: number; id?: string } = {},
): AdminIntent {
  const storage = new MemoryStorage()
  const userId = options.userId ?? 7
  const baseline = options.baseline ?? BASE_BASELINE
  const now = options.now ?? BASE_NOW
  const outcome = saveAdminIntent(storage, userId, kind, target, baseline, now, options.id ?? 'intent-test-0001')
  assert.equal(outcome, 'saved')
  const intent = readAdminIntent(storage, userId)
  assert.ok(intent)
  return intent
}

function makeAudit(partial: Partial<AdminAuditLog> & Pick<AdminAuditLog, 'id' | 'table_name' | 'record_id' | 'operation' | 'old_data' | 'new_data'>): AdminAuditLog {
  return {
    operator_id: 7,
    operator_role: 'ADMIN',
    reason: '测试原因',
    created_at: AUDIT_CREATED,
    ...partial,
  }
}

function baseSeat(overrides: Partial<AdminSeat> = {}): AdminSeat {
  return {
    id: 18, room_id: 2, seat_number: 'A18', position_x: 0, position_y: 0, rotation: 0,
    has_power: false, is_window: false, is_quiet: false, status: 'MAINTENANCE',
    ...overrides,
  }
}

function baseRoomDetail(id: number, overrides: Partial<AdminRoomDetail> = {}): AdminRoomDetail {
  return {
    id, name: '静思自习室', building: '明德楼', floor: 3, description: null, status: 'ACTIVE',
    layout_config: {}, seat_count: 1, maintenance_count: 1,
    schedules: [{ weekday: 1, open_time: '08:00:00', close_time: '22:00:00' }],
    seats: [baseSeat()],
    ...overrides,
  }
}

function baseRoomItem(overrides: Partial<AdminRoomListItem> = {}): AdminRoomListItem {
  return {
    id: 2, name: '静思自习室', building: '明德楼', floor: 3, description: null,
    status: 'ACTIVE', seat_count: 1, maintenance_count: 1,
    ...overrides,
  }
}

function baseUser(overrides: Partial<AdminUser> = {}): AdminUser {
  return {
    id: 5, username: '20241001', real_name: '测试学生', status: 'ACTIVE',
    restricted_until: '2027-01-01T00:00:00Z', updated_at: '2026-12-30T05:00:00Z',
    ...overrides,
  }
}

function baseReservation(overrides: Partial<AdminReservation> = {}): AdminReservation {
  return {
    id: 9, user_id: 5, username: '20241001', real_name: '测试学生', room_id: 2,
    room_name: '静思自习室', seat_id: 18, seat_number: 'A18',
    start_time: '2026-12-31T14:00:00+08:00', end_time: '2026-12-31T16:00:00+08:00',
    status: 'CANCELLED', updated_at: '2026-12-30T05:31:00Z',
    cancelled_at: '2026-12-30T05:31:00Z', cancel_reason: '测试原因',
    ...overrides,
  }
}

describe('时间语义统一比较', () => {
  it('带时区绝对时间按时间点比较，覆盖 UTC、上海偏移、秒与小数秒', () => {
    assert.equal(parseAbsoluteInstant('2027-01-01T08:00:00+08:00'), parseAbsoluteInstant('2027-01-01T00:00:00Z'))
    assert.equal(sameInstantValue('2027-01-01T08:00:00+08:00', '2027-01-01T00:00:00Z'), true)
    assert.equal(sameInstantValue('2027-01-01T08:00:00.250+08:00', '2027-01-01T00:00:00.250Z'), true)
    assert.equal(sameInstantValue('2027-01-01T08:00:00.250+08:00', '2027-01-01T00:00:00.251Z'), false)
    assert.equal(sameInstantValue('2027-01-01T08:00+08:00', '2027-01-01T00:00:00Z'), true)
    assert.equal(sameInstantValue('2027-01-01T08:00:00+08:00', '2027-01-01T00:00:00'), false)
    assert.equal(sameInstantValue('2027-02-30T00:00:00Z', '2027-02-30T00:00:00Z'), false)
    assert.equal(sameInstantValue('2027-01-01T25:00:00+08:00', '2027-01-01T25:00:00+08:00'), false)
    assert.equal(sameInstantValue('not-a-time', 'not-a-time'), false)
  })

  it('可空时间支持 null 与空字符串，无效时间不匹配', () => {
    assert.equal(sameNullableInstantValue(null, null), true)
    assert.equal(sameNullableInstantValue(null, ''), true)
    assert.equal(sameNullableInstantValue(null, '2027-01-01T00:00:00Z'), false)
    assert.equal(sameNullableInstantValue('2027-01-01T08:00:00+08:00', '2027-01-01T00:00:00Z'), true)
    assert.equal(sameNullableInstantValue('invalid', 'invalid'), false)
    assert.equal(sameNullableInstantValue(null, 'invalid'), false)
  })

  it('周计划本地时间统一 HH:MM，支持空值、秒格式与无效时间', () => {
    assert.equal(normalizeScheduleTime('08:00:00'), '08:00')
    assert.equal(normalizeScheduleTime('08:00'), '08:00')
    assert.equal(normalizeScheduleTime(null), null)
    assert.equal(normalizeScheduleTime(''), null)
    assert.equal(sameScheduleTimeValue('08:00:00', '08:00'), true)
    assert.equal(sameScheduleTimeValue(null, ''), true)
    assert.equal(sameScheduleTimeValue(null, '08:00'), false)
    assert.equal(sameScheduleTimeValue('25:00', '25:00'), false)
    assert.equal(sameScheduleTimeValue('08:00:30', '08:00'), false)
    assert.equal(sameScheduleTimeValue('08:00', '08:01'), false)
  })
})

describe('意图版本、基线、覆盖保护与按身份清理', () => {
  it('存在未决写入时阻止第二条意图覆盖，并保留原意图与独立标识', () => {
    const storage = new MemoryStorage()
    const first = saveAdminIntent(storage, 7, 'seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, BASE_BASELINE, BASE_NOW, 'intent-first-0001')
    assert.equal(first, 'saved')
    const existing = readAdminIntent(storage, 7)
    assert.ok(existing)
    assert.equal(existing.baseline.latestAuditId, 100)
    assert.equal(existing.baseline.latestAuditCreatedAt, '2026-12-30T05:00:00Z')
    const second = saveAdminIntent(storage, 7, 'room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    }, BASE_BASELINE, BASE_NOW, 'intent-second-0002')
    assert.equal(second, 'pending-exists')
    assert.equal(readAdminIntent(storage, 7)?.id, 'intent-first-0001')
    assert.equal(readAdminIntent(storage, 7)?.kind, 'seat-status')
    assert.equal(readAdminIntent(storage, 8), null)
  })

  it('刷新后仍保留同一意图，仅对应标识可清除，清除后才允许新写入', () => {
    const storage = new MemoryStorage()
    saveAdminIntent(storage, 7, 'seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, BASE_BASELINE, BASE_NOW, 'intent-first-0001')
    const refreshed = readAdminIntent(storage, 7)
    assert.equal(refreshed?.id, 'intent-first-0001')
    assert.equal(clearAdminIntent(storage, 7, 'intent-other-9999'), false)
    assert.equal(readAdminIntent(storage, 7)?.id, 'intent-first-0001')
    assert.equal(clearAdminIntent(storage, 7, 'intent-first-0001'), true)
    assert.equal(readAdminIntent(storage, 7), null)
    const next = saveAdminIntent(storage, 7, 'room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    }, BASE_BASELINE, BASE_NOW)
    assert.equal(next, 'saved')
    const after = readAdminIntent(storage, 7)
    assert.ok(after)
    assert.notEqual(after.id, 'intent-first-0001')
  })

  it('账号切换时各自意图隔离，旧账号清除不影响新账号', () => {
    const storage = new MemoryStorage()
    saveAdminIntent(storage, 7, 'seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, BASE_BASELINE, BASE_NOW, 'intent-adminA-0001')
    saveAdminIntent(storage, 8, 'room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    }, BASE_BASELINE, BASE_NOW, 'intent-adminB-0002')
    assert.equal(clearAdminIntent(storage, 8, 'intent-adminA-0001'), false)
    assert.equal(readAdminIntent(storage, 8)?.id, 'intent-adminB-0002')
    assert.equal(clearAdminIntent(storage, 7, 'intent-adminA-0001'), true)
    assert.equal(readAdminIntent(storage, 8)?.id, 'intent-adminB-0002')
    assert.equal(readAdminIntent(storage, 7), null)
  })

  it('旧账号迟到响应不能匹配新账号作用域，也不能清除新账号意图', () => {
    const intentA = makeIntent('seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, { userId: 7, id: 'intent-old-a-0001' })
    try {
      syncAdminAccount(8)
      assert.equal(isAdminScopeCurrent(intentA, 8), false)
      assert.equal(isAdminScopeCurrent(intentA, 7), false)
      syncAdminAccount(7)
      assert.equal(isAdminScopeCurrent(intentA, 7), true)
      assert.equal(isAdminScopeCurrent(intentA, 8), false)
      syncAdminAccount(null)
      assert.equal(isAdminScopeCurrent(intentA, 7), false)
    } finally {
      syncAdminAccount(null)
    }
  })

  it('存储写失败返回 storage-failed，且拒绝旧版本与缺少基线或敏感字段的意图', () => {
    const storage = new MemoryStorage()
    storage.failWrite = true
    assert.equal(saveAdminIntent(storage, 7, 'cancel-reservation', {
      reservationId: 9, expectedStatus: 'BOOKED', roomId: 2,
    }, BASE_BASELINE, BASE_NOW, 'intent-fail-0001'), 'storage-failed')
    const valid = makeIntent('user-restriction', {
      userId: 5, expectedUpdatedAt: '2026-12-30T05:00:00Z',
      expectedRestrictedUntil: null, targetRestrictedUntil: '2027-01-01T00:00:00+08:00',
    })
    assert.equal(validateIntent({ ...valid, version: 1 }, 7), null)
    assert.equal(validateIntent({ ...valid, target: { ...valid.target, reason: '敏感' } }, 7), null)
    assert.equal(validateIntent({ ...valid, baseline: { latestAuditId: 5, latestAuditCreatedAt: null } }, 7), null)
    const raw = JSON.stringify(valid)
    assert.equal(raw.includes('reason'), false)
    assert.equal(raw.includes('real_name'), false)
  })
})

describe('写入前审计基线与恢复控制器真实 HTTP 路径', () => {
  it('写入前记录同范围最大审计编号与服务器时间基线；已存在未决意图时不再请求或覆盖', async () => {
    const state = createMockState({
      audits: [
        makeAudit({ id: 101, table_name: 'seats', record_id: '18', operation: 'UPDATE', old_data: { status: 'MAINTENANCE' }, new_data: { status: 'ACTIVE' }, created_at: '2026-12-30T05:10:00Z' }),
        makeAudit({ id: 104, table_name: 'seats', record_id: '18', operation: 'UPDATE', old_data: { status: 'ACTIVE' }, new_data: { status: 'MAINTENANCE' }, created_at: '2026-12-30T05:20:00Z' }),
        makeAudit({ id: 108, table_name: 'seats', record_id: '99', operation: 'UPDATE', old_data: { status: 'ACTIVE' }, new_data: { status: 'DISABLED' }, created_at: '2026-12-30T05:30:00Z' }),
      ],
    })
    installMockApi(state)
    const storage = new MemoryStorage()
    const result = await prepareAdminIntent(storage, 7, 'seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, BASE_NOW)
    assert.equal(result.ok, true)
    if (!result.ok) return
    assert.equal(result.intent.baseline.latestAuditId, 104)
    assert.equal(result.intent.baseline.latestAuditCreatedAt, '2026-12-30T05:20:00Z')
    assert.equal(state.calls.filter((call) => call.path === '/api/admin/audit-logs').length, 1)
    const callCountBefore = state.calls.length
    const blocked = await prepareAdminIntent(storage, 7, 'room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    }, BASE_NOW)
    assert.equal(blocked.ok, false)
    if (!blocked.ok) assert.equal(blocked.reason, 'pending')
    assert.equal(state.calls.length, callCountBefore)
    assert.equal(readAdminIntent(storage, 7)?.id, result.intent.id)
  })

  it('审计基线读取失败或会话存储失败时不保存有效意图', async () => {
    const state = createMockState({
      fail: (_method, path) => path === '/api/admin/audit-logs',
    })
    installMockApi(state)
    const storage = new MemoryStorage()
    const baselineFailed = await prepareAdminIntent(storage, 7, 'room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    })
    assert.equal(baselineFailed.ok, false)
    if (!baselineFailed.ok) assert.equal(baselineFailed.reason, 'baseline')
    assert.equal(readAdminIntent(storage, 7), null)

    const goodState = createMockState()
    installMockApi(goodState)
    const failingStorage = new MemoryStorage()
    failingStorage.failWrite = true
    const storageFailed = await prepareAdminIntent(failingStorage, 7, 'room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    })
    assert.equal(storageFailed.ok, false)
    if (!storageFailed.ok) assert.equal(storageFailed.reason, 'storage')
  })

  it('座位状态：历史同名审计、反向变化、缺失字段、其他管理员与多条候选均不确认成功', async () => {
    const intent = makeIntent('seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    })
    const successAudit = makeAudit({
      id: 101, table_name: 'seats', record_id: '18', operation: 'UPDATE',
      old_data: { status: 'ACTIVE' }, new_data: { status: 'MAINTENANCE' },
    })

    const okState = createMockState({
      audits: [successAudit],
      details: new Map([[2, baseRoomDetail(2)]]),
    })
    installMockApi(okState)
    const confirmed = await recoverAdminIntent(intent)
    assert.equal(confirmed.status, 'confirmed')
    assert.ok(okState.calls.every((call) => call.method === 'GET'))

    const oldState = createMockState({
      audits: [{ ...successAudit, id: 50, created_at: '2026-12-30T04:00:00Z' }],
      details: new Map([[2, baseRoomDetail(2)]]),
    })
    installMockApi(oldState)
    const oldVerdict = await recoverAdminIntent(intent)
    assert.equal(oldVerdict.status, 'satisfied-unproven')

    const reversedState = createMockState({
      audits: [{
        ...successAudit,
        old_data: { status: 'MAINTENANCE' }, new_data: { status: 'ACTIVE' },
      }],
      details: new Map([[2, baseRoomDetail(2)]]),
    })
    installMockApi(reversedState)
    const reverseVerdict = await recoverAdminIntent(intent)
    assert.equal(reverseVerdict.status, 'satisfied-unproven')

    const missingFieldState = createMockState({
      audits: [{ ...successAudit, old_data: {}, new_data: {} }],
      details: new Map([[2, baseRoomDetail(2)]]),
    })
    installMockApi(missingFieldState)
    const missingFieldVerdict = await recoverAdminIntent(intent)
    assert.equal(missingFieldVerdict.status, 'satisfied-unproven')

    const otherAdminState = createMockState({
      audits: [{ ...successAudit, operator_id: 8 }],
      details: new Map([[2, baseRoomDetail(2)]]),
    })
    installMockApi(otherAdminState)
    const otherAdminVerdict = await recoverAdminIntent(intent)
    assert.equal(otherAdminVerdict.status, 'satisfied-unproven')

    const multipleState = createMockState({
      audits: [successAudit, { ...successAudit, id: 102, created_at: '2026-12-30T05:32:00Z' }],
      details: new Map([[2, baseRoomDetail(2)]]),
    })
    installMockApi(multipleState)
    const multipleVerdict = await recoverAdminIntent(intent)
    assert.equal(multipleVerdict.status, 'pending')

    const failedState = createMockState({
      audits: [successAudit],
      details: new Map([[2, baseRoomDetail(2)]]),
      fail: (_method, path) => path === '/api/admin/rooms/2',
    })
    installMockApi(failedState)
    const failedVerdict = await recoverAdminIntent(intent)
    assert.equal(failedVerdict.status, 'pending')
  })

  it('房间启停、周计划新增/修改/移除、管理取消、学生限制/解除、闭馆与新建房间均可核对', async () => {
    const roomIntent = makeIntent('room-status', {
      roomId: 2, expectedStatus: 'ACTIVE', targetStatus: 'DISABLED',
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'study_rooms', record_id: '2', operation: 'UPDATE',
        old_data: { status: 'ACTIVE' }, new_data: { status: 'DISABLED' },
      })],
      details: new Map([[2, baseRoomDetail(2, { status: 'DISABLED' })]]),
    }))
    assert.equal((await recoverAdminIntent(roomIntent)).status, 'confirmed')

    const addIntent = makeIntent('schedule', {
      roomId: 2, weekday: 3, expectedOpen: '', expectedClose: '', targetOpen: '09:00', targetClose: '17:00',
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'room_schedules', record_id: '2:3', operation: 'INSERT',
        old_data: null, new_data: { room_id: 2, weekday: 3, open_time: '09:00:00', close_time: '17:00:00' },
      })],
      details: new Map([[2, baseRoomDetail(2, {
        schedules: [
          { weekday: 1, open_time: '08:00:00', close_time: '22:00:00' },
          { weekday: 3, open_time: '09:00:00', close_time: '17:00:00' },
        ],
      })]]),
    }))
    assert.equal((await recoverAdminIntent(addIntent)).status, 'confirmed')

    const updateIntent = makeIntent('schedule', {
      roomId: 2, weekday: 1, expectedOpen: '08:00:00', expectedClose: '22:00:00',
      targetOpen: '08:00', targetClose: '21:00',
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'room_schedules', record_id: '2:1', operation: 'UPDATE',
        old_data: { close_time: '22:00:00' }, new_data: { close_time: '21:00:00' },
      })],
      details: new Map([[2, baseRoomDetail(2, {
        schedules: [{ weekday: 1, open_time: '08:00:00', close_time: '21:00:00' }],
      })]]),
    }))
    assert.equal((await recoverAdminIntent(updateIntent)).status, 'confirmed')

    const removeIntent = makeIntent('schedule', {
      roomId: 2, weekday: 1, expectedOpen: '08:00', expectedClose: '22:00', targetOpen: '', targetClose: '',
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'room_schedules', record_id: '2:1', operation: 'DELETE',
        old_data: { room_id: 2, weekday: 1, open_time: '08:00:00', close_time: '22:00:00' }, new_data: null,
      })],
      details: new Map([[2, baseRoomDetail(2, { schedules: [] })]]),
    }))
    assert.equal((await recoverAdminIntent(removeIntent)).status, 'confirmed')

    const cancelIntent = makeIntent('cancel-reservation', {
      reservationId: 9, expectedStatus: 'BOOKED', roomId: 2,
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'reservations', record_id: '9', operation: 'UPDATE',
        old_data: { status: 'BOOKED' },
        new_data: { status: 'CANCELLED', cancelled_at: '2026-12-30T05:31:00Z' },
      })],
      reservations: [baseReservation()],
    }))
    assert.equal((await recoverAdminIntent(cancelIntent)).status, 'confirmed')

    const limitIntent = makeIntent('user-restriction', {
      userId: 5, expectedUpdatedAt: '2026-12-30T05:00:00Z',
      expectedRestrictedUntil: null, targetRestrictedUntil: '2027-01-01T08:00:00+08:00',
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'users', record_id: '5', operation: 'UPDATE',
        old_data: { restricted_until: null }, new_data: { restricted_until: '2027-01-01T00:00:00Z' },
      })],
      users: [baseUser({ restricted_until: '2027-01-01T00:00:00Z' })],
    }))
    assert.equal((await recoverAdminIntent(limitIntent)).status, 'confirmed')

    const unlockIntent = makeIntent('user-restriction', {
      userId: 5, expectedUpdatedAt: '2026-12-30T05:00:00Z',
      expectedRestrictedUntil: '2027-01-01T08:00:00+08:00', targetRestrictedUntil: null,
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'users', record_id: '5', operation: 'UPDATE',
        old_data: { restricted_until: '2027-01-01T00:00:00Z' }, new_data: { restricted_until: null },
      })],
      users: [baseUser({ restricted_until: null })],
    }))
    assert.equal((await recoverAdminIntent(unlockIntent)).status, 'confirmed')

    const closureIntent = makeIntent('create-closure', {
      roomId: 2, startTime: '2027-01-01T08:00:00+08:00', endTime: '2027-01-01T10:00:00+08:00',
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'room_closures', record_id: '55', operation: 'INSERT',
        old_data: null,
        new_data: {
          room_id: 2, start_time: '2027-01-01T00:00:00Z', end_time: '2027-01-01T02:00:00Z',
        },
      })],
      closures: new Map([[2, [{
        id: 55, room_id: 2, start_time: '2027-01-01T00:00:00Z', end_time: '2027-01-01T02:00:00Z', reason: '测试闭馆',
      }]]]),
    }))
    assert.equal((await recoverAdminIntent(closureIntent)).status, 'confirmed')

    const createRoomIntent = makeIntent('create-room', {
      name: '新空间', building: '明德楼', floor: 5, seatCount: 16,
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'study_rooms', record_id: '77', operation: 'INSERT',
        old_data: null,
        new_data: { name: '新空间', building: '明德楼', floor: 5, description: null, status: 'DISABLED' },
      })],
      rooms: [baseRoomItem({ id: 77, name: '新空间', building: '明德楼', floor: 5, status: 'DISABLED', seat_count: 16 })],
    }))
    assert.equal((await recoverAdminIntent(createRoomIntent)).status, 'confirmed')
  })

  it('新建房间或闭馆资源多匹配、时间无效或历史审计时不确认成功', async () => {
    const closureIntent = makeIntent('create-closure', {
      roomId: 2, startTime: '2027-01-01T08:00:00+08:00', endTime: '2027-01-01T10:00:00+08:00',
    })
    const closureAudit = makeAudit({
      id: 101, table_name: 'room_closures', record_id: '55', operation: 'INSERT',
      old_data: null,
      new_data: { room_id: 2, start_time: '2027-01-01T00:00:00Z', end_time: '2027-01-01T02:00:00Z' },
    })
    installMockApi(createMockState({
      audits: [{ ...closureAudit, id: 50, created_at: '2026-12-30T04:00:00Z' }],
      closures: new Map([[2, [{
        id: 55, room_id: 2, start_time: '2027-01-01T00:00:00Z', end_time: '2027-01-01T02:00:00Z', reason: '旧闭馆',
      }]]]),
    }))
    assert.equal((await recoverAdminIntent(closureIntent)).status, 'satisfied-unproven')

    installMockApi(createMockState({
      audits: [closureAudit],
      closures: new Map([[2, [
        { id: 55, room_id: 2, start_time: '2027-01-01T00:00:00Z', end_time: '2027-01-01T02:00:00Z', reason: '一' },
        { id: 56, room_id: 2, start_time: '2027-01-01T08:00:00+08:00', end_time: '2027-01-01T10:00:00+08:00', reason: '二' },
      ]]]),
    }))
    assert.notEqual((await recoverAdminIntent(closureIntent)).status, 'confirmed')

    const createRoomIntent = makeIntent('create-room', {
      name: '重复空间', building: '明德楼', floor: 5, seatCount: 16,
    })
    installMockApi(createMockState({
      audits: [makeAudit({
        id: 101, table_name: 'study_rooms', record_id: '77', operation: 'INSERT',
        old_data: null, new_data: { name: '重复空间', building: '明德楼', floor: 5 },
      })],
      rooms: [
        baseRoomItem({ id: 77, name: '重复空间', building: '明德楼', floor: 5 }),
        baseRoomItem({ id: 78, name: '重复空间', building: '明德楼', floor: 5 }),
      ],
    }))
    assert.notEqual((await recoverAdminIntent(createRoomIntent)).status, 'confirmed')
  })

  async function recoverCreateRoomWithSeatCount(seatCount: unknown, include = true) {
    const intent = makeIntent('create-room', {
      name: '座位数核对空间', building: '明德楼', floor: 5, seatCount: 16,
    }, { id: 'intent-room-seatcount-01' })
    const audit = makeAudit({
      id: 101, table_name: 'study_rooms', record_id: '77', operation: 'INSERT',
      old_data: null,
      new_data: { name: '座位数核对空间', building: '明德楼', floor: 5, description: null, status: 'DISABLED' },
    })
    const room = baseRoomItem({
      id: 77, name: '座位数核对空间', building: '明德楼', floor: 5, status: 'DISABLED',
    }) as unknown as Record<string, unknown>
    if (include) room.seat_count = seatCount
    else delete room.seat_count
    installMockApi(createMockState({ audits: [audit], rooms: [room as unknown as AdminRoomListItem] }))
    return recoverAdminIntent(intent)
  }

  it('新建空间座位数 16/16 一致时确认成功', async () => {
    const verdict = await recoverCreateRoomWithSeatCount(16)
    assert.equal(verdict.status, 'confirmed')
  })

  it('新建空间座位数 16/8 不一致时不得确认成功', async () => {
    const verdict = await recoverCreateRoomWithSeatCount(8)
    assert.equal(verdict.status, 'pending')
  })

  it('新建空间 seat_count 缺失时不得确认成功', async () => {
    const verdict = await recoverCreateRoomWithSeatCount(undefined, false)
    assert.equal(verdict.status, 'pending')
  })

  it('新建空间 seat_count 非法值不得确认成功', async () => {
    for (const invalid of ['16', null, -1, 0, 16.5, true]) {
      const verdict = await recoverCreateRoomWithSeatCount(invalid)
      assert.notEqual(verdict.status, 'confirmed', `非法 seat_count=${String(invalid)} 不得确认`)
    }
  })

  it('审计匹配函数逐一校验操作目标、业务表、事件类型、操作者、方向与基线', () => {
    const cases: { intent: AdminIntent; audit: AuditEvidence; recordId?: string; success: boolean }[] = [
      {
        intent: makeIntent('seat-status', { roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE' }, { id: 'intent-case-seat-01' }),
        audit: {
          id: 101, created_at: AUDIT_CREATED, operator_id: 7, operator_role: 'ADMIN', operation: 'UPDATE',
          table_name: 'seats', record_id: '18', old_data: { status: 'ACTIVE' }, new_data: { status: 'MAINTENANCE' },
        },
        success: true,
      },
      {
        intent: makeIntent('create-closure', { roomId: 2, startTime: '2027-01-01T08:00:00+08:00', endTime: '2027-01-01T10:00:00+08:00' }, { id: 'intent-case-closure-01' }),
        audit: {
          id: 101, created_at: AUDIT_CREATED, operator_id: 7, operator_role: 'ADMIN', operation: 'INSERT',
          table_name: 'room_closures', record_id: '55', old_data: null,
          new_data: { room_id: 2, start_time: '2027-01-01T00:00:00Z', end_time: '2027-01-01T02:00:00Z' },
        },
        recordId: '55',
        success: true,
      },
    ]
    for (const item of cases) {
      assert.equal(auditMatchesIntent(item.intent, item.audit, item.recordId), item.success)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, table_name: 'other_table' }, item.recordId), false)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, operation: 'DELETE' }, item.recordId), false)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, operator_id: 8 }, item.recordId), false)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, operator_role: 'SYSTEM' }, item.recordId), false)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, record_id: '999' }, item.recordId), false)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, id: 50 }, item.recordId), false)
      assert.equal(auditMatchesIntent(item.intent, { ...item.audit, created_at: 'invalid' }, item.recordId), false)
    }
  })
})

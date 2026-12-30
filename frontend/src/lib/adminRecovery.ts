import {
  fetchAdminAuditLogs, fetchAdminClosures, fetchAdminReservations, fetchAdminRoomDetail,
  fetchAdminUsers, fetchAllAdminRooms,
  type AdminAuditLog,
} from '../api/admin.ts'
import { fetchConsistentPages } from './dataFlow.ts'
import {
  createAdminIntentId, readAdminIntent, saveAdminIntent,
  type AdminIntent, type AdminIntentKind, type AuditBaseline, type IntentStorage,
} from './adminIntent.ts'
import {
  auditTableForKind, expectedAuditOperation, expectedOperationFor, expectedRecordIdFor,
  runRecoveryCheck, type AuditEvidence, type RecoveryDeps, type RecoveryTargetProbe, type RecoveryVerdict,
} from './adminConsistency.ts'
import {
  normalizeScheduleTime, parseAbsoluteInstant, sameInstantValue, sameNullableInstantValue,
} from './adminTime.ts'

async function fetchAllAuditLogs(params: {
  operator_id?: number | ''
  table_name?: string
  record_id?: string
  operation?: 'INSERT' | 'UPDATE' | 'DELETE' | ''
}): Promise<AdminAuditLog[]> {
  const result = await fetchConsistentPages<AdminAuditLog>(
    (page, pageSize) => fetchAdminAuditLogs({ ...params, page, page_size: pageSize }),
    { pageSize: 100, maxAttempts: 2, label: '审计日志', getId: (item) => item.id },
  )
  return result.items
}

function toEvidence(row: AdminAuditLog): AuditEvidence {
  return {
    id: row.id,
    created_at: row.created_at,
    operator_id: row.operator_id,
    operator_role: row.operator_role,
    operation: row.operation,
    table_name: row.table_name,
    record_id: row.record_id,
    old_data: row.old_data,
    new_data: row.new_data,
    reason: row.reason,
  }
}

async function fetchClosureBaselineRows(
  kind: AdminIntentKind,
  userId: number,
  target: AdminIntent['target'],
): Promise<AdminAuditLog[]> {
  const operation = expectedOperationFor(kind, target)
  if (!operation) throw new Error('无法确定审计操作类型')
  return fetchAllAuditLogs({
    operator_id: userId,
    table_name: auditTableForKind(kind),
    record_id: expectedRecordIdFor(kind, target) ?? undefined,
    operation,
  })
}

export async function fetchAuditBaselineForWrite(
  kind: AdminIntentKind,
  userId: number,
  target: AdminIntent['target'],
): Promise<AuditBaseline> {
  const rows = await fetchClosureBaselineRows(kind, userId, target)
  let latestAuditId = 0
  let latestCreatedAtMs: number | null = null
  let latestAuditCreatedAt: string | null = null
  for (const row of rows) {
    if (!Number.isInteger(row.id) || row.id <= 0) throw new Error('审计基线记录编号无效')
    const createdMs = parseAbsoluteInstant(row.created_at)
    if (createdMs === null) throw new Error('审计基线记录时间无效')
    if (row.id > latestAuditId) latestAuditId = row.id
    if (latestCreatedAtMs === null || createdMs > latestCreatedAtMs) {
      latestCreatedAtMs = createdMs
      latestAuditCreatedAt = row.created_at
    }
  }
  return { latestAuditId, latestAuditCreatedAt }
}

export type PrepareIntentResult =
  | { ok: true; intent: AdminIntent }
  | { ok: false; reason: 'pending' | 'baseline' | 'storage' | 'invalid' }

export async function prepareAdminIntent(
  storage: IntentStorage | null | undefined,
  userId: number,
  kind: AdminIntentKind,
  target: Record<string, string | number | boolean | null>,
  now: Date = new Date(),
): Promise<PrepareIntentResult> {
  if (!storage || !Number.isInteger(userId) || userId <= 0) return { ok: false, reason: 'invalid' }
  if (!expectedOperationFor(kind, target)) return { ok: false, reason: 'invalid' }
  if (readAdminIntent(storage, userId)) return { ok: false, reason: 'pending' }
  let baseline: AuditBaseline
  try {
    baseline = await fetchAuditBaselineForWrite(kind, userId, target)
  } catch {
    return { ok: false, reason: 'baseline' }
  }
  const intentId = createAdminIntentId(now)
  const outcome = saveAdminIntent(storage, userId, kind, target, baseline, now, intentId)
  if (outcome === 'pending-exists') return { ok: false, reason: 'pending' }
  if (outcome === 'storage-failed') return { ok: false, reason: 'storage' }
  if (outcome !== 'saved') return { ok: false, reason: 'invalid' }
  const intent = readAdminIntent(storage, userId)
  return intent ? { ok: true, intent } : { ok: false, reason: 'storage' }
}

async function findClosure(roomId: number, startTime: unknown, endTime: unknown) {
  const result = await fetchConsistentPages(
    (page, pageSize) => fetchAdminClosures(roomId, { page, page_size: pageSize }),
    { pageSize: 100, maxAttempts: 2, label: '闭馆列表', getId: (item) => item.id },
  )
  return result.items.filter((item) => item.room_id === roomId
    && sameInstantValue(item.start_time, startTime)
    && sameInstantValue(item.end_time, endTime))
}

async function findUser(userId: number) {
  const result = await fetchConsistentPages(
    (page, pageSize) => fetchAdminUsers({ page, page_size: pageSize }),
    { pageSize: 100, maxAttempts: 2, label: '学生列表', getId: (item) => item.id },
  )
  return result.items.find((item) => item.id === userId) ?? null
}

async function findReservation(roomId: number, reservationId: number) {
  const result = await fetchConsistentPages(
    (page, pageSize) => fetchAdminReservations({ room_id: roomId, page, page_size: pageSize }),
    { pageSize: 100, maxAttempts: 2, label: '预约列表', getId: (item) => item.id },
  )
  return result.items.find((item) => item.id === reservationId) ?? null
}

async function buildTargetProbe(intent: AdminIntent): Promise<RecoveryTargetProbe> {
  const t = intent.target
  if (intent.kind === 'seat-status') {
    const detail = await fetchAdminRoomDetail(Number(t.roomId))
    const seat = detail.seats.find((item) => item.id === Number(t.seatId) && item.room_id === Number(t.roomId))
    return {
      state: seat && seat.status === String(t.targetStatus) ? 'satisfied' : 'not-satisfied',
      matches: seat ? 1 : 0,
    }
  }
  if (intent.kind === 'room-status') {
    const detail = await fetchAdminRoomDetail(Number(t.roomId))
    return {
      state: detail.status === String(t.targetStatus) ? 'satisfied' : 'not-satisfied',
      matches: 1,
    }
  }
  if (intent.kind === 'schedule') {
    const detail = await fetchAdminRoomDetail(Number(t.roomId))
    const day = detail.schedules.find((item) => item.weekday === Number(t.weekday))
    const actualOpen = normalizeScheduleTime(day ? day.open_time : null)
    const actualClose = normalizeScheduleTime(day ? day.close_time : null)
    const targetOpen = normalizeScheduleTime(t.targetOpen)
    const targetClose = normalizeScheduleTime(t.targetClose)
    const operation = expectedOperationFor(intent.kind, t)
    const valid = operation !== null && actualOpen !== undefined && actualClose !== undefined
      && targetOpen !== undefined && targetClose !== undefined
    const satisfied = valid && actualOpen === targetOpen && actualClose === targetClose
    return { state: satisfied ? 'satisfied' : 'not-satisfied', matches: 1 }
  }
  if (intent.kind === 'cancel-reservation') {
    const row = await findReservation(Number(t.roomId), Number(t.reservationId))
    return {
      state: row && row.status === 'CANCELLED' ? 'satisfied' : 'not-satisfied',
      matches: row ? 1 : 0,
    }
  }
  if (intent.kind === 'user-restriction') {
    const user = await findUser(Number(t.userId))
    const satisfied = Boolean(user) && sameNullableInstantValue(user?.restricted_until ?? null, t.targetRestrictedUntil)
    return { state: satisfied ? 'satisfied' : 'not-satisfied', matches: user ? 1 : 0 }
  }
  if (intent.kind === 'create-closure') {
    const matches = await findClosure(Number(t.roomId), t.startTime, t.endTime)
    return {
      state: matches.length === 1 ? 'satisfied' : 'not-satisfied',
      matches: matches.length,
      recordId: matches.length === 1 ? String(matches[0].id) : undefined,
    }
  }
  if (intent.kind === 'create-room') {
    const all = await fetchAllAdminRooms()
    const matches = all.items.filter((room) => room.name === String(t.name)
      && room.building === String(t.building) && room.floor === Number(t.floor))
    const expectedSeatCount = t.seatCount
    const expectedValid = typeof expectedSeatCount === 'number'
      && Number.isInteger(expectedSeatCount) && expectedSeatCount > 0
    const actualSeatCount: unknown = matches.length === 1 ? matches[0].seat_count : undefined
    const actualValid = typeof actualSeatCount === 'number'
      && Number.isInteger(actualSeatCount) && actualSeatCount > 0
    const seatCountMatches = expectedValid && actualValid && actualSeatCount === expectedSeatCount
    return {
      state: matches.length === 1 && seatCountMatches ? 'satisfied' : 'not-satisfied',
      matches: matches.length,
      recordId: matches.length === 1 ? String(matches[0].id) : undefined,
    }
  }
  return { state: 'unknown', matches: 0 }
}

async function fetchAuditRowsForRecovery(
  intent: AdminIntent,
  target: RecoveryTargetProbe,
): Promise<AuditEvidence[]> {
  const operation = expectedAuditOperation(intent)
  if (!operation) throw new Error('无法确定审计操作类型')
  const recordId = expectedRecordIdFor(intent.kind, intent.target) ?? target.recordId
  if (intent.kind === 'create-closure' || intent.kind === 'create-room') {
    if (!recordId) return []
  }
  const rows = await fetchAllAuditLogs({
    operator_id: intent.userId,
    table_name: auditTableForKind(intent.kind),
    record_id: recordId ?? undefined,
    operation,
  })
  return rows.map(toEvidence)
}

export function buildRecoveryDeps(intent: AdminIntent): RecoveryDeps {
  return {
    fetchTarget: buildTargetProbe,
    fetchAudit: fetchAuditRowsForRecovery,
  }
}

export async function recoverAdminIntent(intent: AdminIntent): Promise<RecoveryVerdict> {
  return runRecoveryCheck(intent, buildRecoveryDeps(intent))
}

export async function fetchAdminRoomActiveReservations(roomId: number) {
  const booked = await fetchConsistentPages(
    (page, pageSize) => fetchAdminReservations({ room_id: roomId, status: 'BOOKED', page, page_size: pageSize }),
    { pageSize: 100, maxAttempts: 2, label: '有效预约', getId: (item) => item.id },
  )
  const checked = await fetchConsistentPages(
    (page, pageSize) => fetchAdminReservations({ room_id: roomId, status: 'CHECKED_IN', page, page_size: pageSize }),
    { pageSize: 100, maxAttempts: 2, label: '有效预约', getId: (item) => item.id },
  )
  return [...booked.items, ...checked.items]
}

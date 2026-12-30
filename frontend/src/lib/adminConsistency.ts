import { ApiError } from '../api/client.ts'
import type { AdminIntent } from './adminIntent.ts'
import {
  normalizeScheduleTime, parseAbsoluteInstant, sameInstantValue,
  sameNullableInstantValue, sameScheduleTimeValue,
} from './adminTime.ts'

export type WritePhase = 'idle' | 'submitting' | 'committed-awaiting-refresh' | 'rejected' | 'unknown'

export class WriteGate {
  private activeKey: string | null = null

  tryBegin(key: string): boolean {
    if (this.activeKey !== null) return false
    this.activeKey = key
    return true
  }

  end(key: string): void {
    if (this.activeKey === key) this.activeKey = null
  }

  isActive(key?: string): boolean {
    return key === undefined ? this.activeKey !== null : this.activeKey === key
  }
}

export function isUnknownWriteOutcome(error: unknown): boolean {
  if (error instanceof ApiError) {
    if (error.code === 'TIMEOUT' || error.status === 0 || error.status >= 500) return true
    if (error.code.startsWith('HTTP_5')) return true
    return false
  }
  return true
}

export function classifyApiFailure(error: unknown): {
  phase: WritePhase
  kind: 'conflict' | 'stale' | 'duplicate' | 'state-conflict' | 'validation' | 'forbidden' | 'not-found' | 'unauthenticated' | 'unknown' | 'rejected'
  message: string
} {
  if (!(error instanceof ApiError)) {
    return { phase: 'unknown', kind: 'unknown', message: '写入结果未知，请通过只读查询核对，不要重复提交。' }
  }
  if (error.code === 'TIMEOUT' || error.status === 0 || error.status >= 500) {
    return { phase: 'unknown', kind: 'unknown', message: '写入结果未知，请通过只读查询核对，不要重复提交。' }
  }
  if (error.status === 401) return { phase: 'rejected', kind: 'unauthenticated', message: error.message }
  if (error.status === 403) return { phase: 'rejected', kind: 'forbidden', message: error.message }
  if (error.status === 404) return { phase: 'rejected', kind: 'not-found', message: error.message }
  if (error.status === 409) {
    if (error.code === 'ACTIVE_RESERVATION_CONFLICT') return { phase: 'rejected', kind: 'conflict', message: error.message }
    if (error.code === 'STALE_WRITE') return { phase: 'rejected', kind: 'stale', message: error.message }
    if (error.code === 'DUPLICATE_RESOURCE') return { phase: 'rejected', kind: 'duplicate', message: error.message }
    if (error.code === 'RESERVATION_STATE_CONFLICT') return { phase: 'rejected', kind: 'state-conflict', message: error.message }
    return { phase: 'rejected', kind: 'rejected', message: error.message }
  }
  if (error.status === 422) return { phase: 'rejected', kind: 'validation', message: error.message }
  return { phase: 'rejected', kind: 'rejected', message: error.message }
}

export interface AuditEvidence {
  id: number
  created_at: string
  operator_id: number | null
  operator_role: string
  operation: string
  table_name: string
  record_id: string
  old_data: Record<string, unknown> | null
  new_data: Record<string, unknown> | null
  reason?: string | null
}

export type TargetState = 'satisfied' | 'not-satisfied' | 'unknown'

export interface RecoveryTargetProbe {
  state: TargetState
  matches: number
  recordId?: string
}

export interface RecoveryEvidence {
  queryFailed: boolean
  targetState: TargetState
  resourceMatches: number
  candidateAudits: AuditEvidence[]
}

export interface RecoveryVerdict {
  status: 'confirmed' | 'satisfied-unproven' | 'pending'
  message: string
}

export interface RecoveryDeps {
  fetchTarget: (intent: AdminIntent) => Promise<RecoveryTargetProbe>
  fetchAudit: (intent: AdminIntent, target: RecoveryTargetProbe) => Promise<AuditEvidence[]>
}

const CLOCK_SKEW_TOLERANCE_MS = 5 * 60 * 1000

const TABLE_BY_KIND: Record<AdminIntent['kind'], string> = {
  'seat-status': 'seats',
  'room-status': 'study_rooms',
  schedule: 'room_schedules',
  'cancel-reservation': 'reservations',
  'user-restriction': 'users',
  'create-closure': 'room_closures',
  'create-room': 'study_rooms',
}

function hasField(value: Record<string, unknown>, field: string): boolean {
  return Object.prototype.hasOwnProperty.call(value, field)
}

function exactSame(left: unknown, right: unknown): boolean {
  return left === right
}

interface FieldPair {
  field: string
  before: unknown
  after: unknown
  same: (left: unknown, right: unknown) => boolean
}

function matchUpdateTransition(
  oldData: Record<string, unknown>,
  newData: Record<string, unknown>,
  pairs: FieldPair[],
): boolean {
  let changed = 0
  for (const pair of pairs) {
    const differs = !pair.same(pair.before, pair.after)
    const oldHas = hasField(oldData, pair.field)
    const newHas = hasField(newData, pair.field)
    if (differs) {
      if (!oldHas || !newHas) return false
      if (!pair.same(oldData[pair.field], pair.before)) return false
      if (!pair.same(newData[pair.field], pair.after)) return false
      changed += 1
    } else if (oldHas || newHas) {
      if (!oldHas || !newHas) return false
      if (!pair.same(oldData[pair.field], pair.before)) return false
      if (!pair.same(newData[pair.field], pair.after)) return false
    }
  }
  return changed > 0
}

function matchInsert(
  oldData: Record<string, unknown> | null,
  newData: Record<string, unknown> | null,
  fields: { field: string; after: unknown; same: (left: unknown, right: unknown) => boolean }[],
): boolean {
  if (oldData !== null || !newData) return false
  for (const item of fields) {
    if (!hasField(newData, item.field)) return false
    if (!item.same(newData[item.field], item.after)) return false
  }
  return true
}

function matchDelete(
  oldData: Record<string, unknown> | null,
  newData: Record<string, unknown> | null,
  fields: { field: string; before: unknown; same: (left: unknown, right: unknown) => boolean }[],
): boolean {
  if (newData !== null || !oldData) return false
  for (const item of fields) {
    if (!hasField(oldData, item.field)) return false
    if (!item.same(oldData[item.field], item.before)) return false
  }
  return true
}

function scheduleOperationForTarget(target: AdminIntent['target']): 'INSERT' | 'UPDATE' | 'DELETE' | null {
  const expectedOpen = normalizeScheduleTime(target.expectedOpen)
  const expectedClose = normalizeScheduleTime(target.expectedClose)
  const targetOpen = normalizeScheduleTime(target.targetOpen)
  const targetClose = normalizeScheduleTime(target.targetClose)
  if (expectedOpen === undefined || expectedClose === undefined) return null
  if (targetOpen === undefined || targetClose === undefined) return null
  if ((expectedOpen === null) !== (expectedClose === null)) return null
  if ((targetOpen === null) !== (targetClose === null)) return null
  if (expectedOpen === null && targetOpen === null) return null
  if (expectedOpen === null) return 'INSERT'
  if (targetOpen === null) return 'DELETE'
  if (expectedOpen === targetOpen && expectedClose === targetClose) return null
  return 'UPDATE'
}

export function expectedOperationFor(
  kind: AdminIntent['kind'],
  target: AdminIntent['target'],
): 'INSERT' | 'UPDATE' | 'DELETE' | null {
  switch (kind) {
    case 'create-room':
    case 'create-closure':
      return 'INSERT'
    case 'seat-status':
    case 'room-status':
    case 'cancel-reservation':
    case 'user-restriction':
      return 'UPDATE'
    case 'schedule':
      return scheduleOperationForTarget(target)
    default:
      return null
  }
}

export function expectedAuditOperation(intent: AdminIntent): 'INSERT' | 'UPDATE' | 'DELETE' | null {
  return expectedOperationFor(intent.kind, intent.target)
}

export function expectedRecordIdFor(kind: AdminIntent['kind'], target: AdminIntent['target']): string | null {
  switch (kind) {
    case 'seat-status':
      return hasField(target, 'seatId') ? String(target.seatId) : null
    case 'room-status':
      return hasField(target, 'roomId') ? String(target.roomId) : null
    case 'schedule':
      return `${String(target.roomId)}:${String(target.weekday)}`
    case 'cancel-reservation':
      return String(target.reservationId)
    case 'user-restriction':
      return String(target.userId)
    case 'create-closure':
    case 'create-room':
      return null
    default:
      return null
  }
}

export function expectedAuditRecordId(intent: AdminIntent): string | null {
  return expectedRecordIdFor(intent.kind, intent.target)
}

export function auditTableForKind(kind: AdminIntent['kind']): string {
  return TABLE_BY_KIND[kind]
}

function auditWithinBaselineRange(intent: AdminIntent, audit: AuditEvidence): boolean {
  if (!Number.isInteger(audit.id) || audit.id <= 0) return false
  if (audit.id <= intent.baseline.latestAuditId) return false
  const auditMs = parseAbsoluteInstant(audit.created_at)
  if (auditMs === null) return false
  const createdMs = parseAbsoluteInstant(intent.createdAt)
  if (createdMs === null) return false
  let lowerBound = createdMs - CLOCK_SKEW_TOLERANCE_MS
  if (intent.baseline.latestAuditId > 0) {
    const baselineMs = parseAbsoluteInstant(intent.baseline.latestAuditCreatedAt)
    if (baselineMs === null) return false
    lowerBound = baselineMs
  } else if (intent.baseline.latestAuditCreatedAt !== null) {
    const baselineMs = parseAbsoluteInstant(intent.baseline.latestAuditCreatedAt)
    if (baselineMs === null) return false
    lowerBound = baselineMs
  }
  return auditMs >= lowerBound
}

function auditMatchesTransition(intent: AdminIntent, audit: AuditEvidence): boolean {
  const t = intent.target
  const oldData = audit.old_data
  const newData = audit.new_data
  if (intent.kind === 'seat-status' || intent.kind === 'room-status') {
    if (!oldData || !newData) return false
    const before = t.expectedStatus
    const after = t.targetStatus
    if (typeof before !== 'string' || typeof after !== 'string' || before === after) return false
    return matchUpdateTransition(oldData, newData, [
      { field: 'status', before, after, same: exactSame },
    ])
  }
  if (intent.kind === 'schedule') {
    const operation = scheduleOperationForTarget(t)
    if (!operation) return false
    const expectedOpen = normalizeScheduleTime(t.expectedOpen) as string | null
    const expectedClose = normalizeScheduleTime(t.expectedClose) as string | null
    const targetOpen = normalizeScheduleTime(t.targetOpen) as string | null
    const targetClose = normalizeScheduleTime(t.targetClose) as string | null
    if (operation === 'INSERT') {
      return matchInsert(oldData, newData, [
        { field: 'open_time', after: targetOpen, same: sameScheduleTimeValue },
        { field: 'close_time', after: targetClose, same: sameScheduleTimeValue },
      ])
    }
    if (operation === 'DELETE') {
      return matchDelete(oldData, newData, [
        { field: 'open_time', before: expectedOpen, same: sameScheduleTimeValue },
        { field: 'close_time', before: expectedClose, same: sameScheduleTimeValue },
      ])
    }
    if (!oldData || !newData) return false
    return matchUpdateTransition(oldData, newData, [
      { field: 'open_time', before: expectedOpen, after: targetOpen, same: sameScheduleTimeValue },
      { field: 'close_time', before: expectedClose, after: targetClose, same: sameScheduleTimeValue },
    ])
  }
  if (intent.kind === 'cancel-reservation') {
    if (!oldData || !newData) return false
    if (t.expectedStatus !== 'BOOKED') return false
    if (!matchUpdateTransition(oldData, newData, [
      { field: 'status', before: 'BOOKED', after: 'CANCELLED', same: exactSame },
    ])) return false
    if (!hasField(newData, 'cancelled_at')) return false
    return parseAbsoluteInstant(newData.cancelled_at) !== null
  }
  if (intent.kind === 'user-restriction') {
    if (!oldData || !newData) return false
    const before = t.expectedRestrictedUntil
    const after = t.targetRestrictedUntil
    if (sameNullableInstantValue(before, after)) return false
    return matchUpdateTransition(oldData, newData, [
      { field: 'restricted_until', before, after, same: sameNullableInstantValue },
    ])
  }
  if (intent.kind === 'create-closure') {
    if (!newData) return false
    return matchInsert(oldData, newData, [
      { field: 'room_id', after: Number(t.roomId), same: exactSame },
      { field: 'start_time', after: t.startTime, same: sameInstantValue },
      { field: 'end_time', after: t.endTime, same: sameInstantValue },
    ])
  }
  if (intent.kind === 'create-room') {
    if (!newData) return false
    return matchInsert(oldData, newData, [
      { field: 'name', after: t.name, same: exactSame },
      { field: 'building', after: t.building, same: exactSame },
      { field: 'floor', after: Number(t.floor), same: exactSame },
    ])
  }
  return false
}

export function auditMatchesIntent(
  intent: AdminIntent,
  audit: AuditEvidence,
  resolvedRecordId?: string,
): boolean {
  if (!auditWithinBaselineRange(intent, audit)) return false
  if (!Number.isInteger(audit.operator_id) || audit.operator_id !== intent.userId) return false
  if (audit.operator_role !== 'ADMIN') return false
  const operation = expectedAuditOperation(intent)
  if (!operation || audit.operation !== operation) return false
  if (audit.table_name !== TABLE_BY_KIND[intent.kind]) return false
  const expectedRecordId = expectedAuditRecordId(intent)
  if (expectedRecordId === null) {
    if (!resolvedRecordId || audit.record_id !== resolvedRecordId) return false
  } else if (audit.record_id !== expectedRecordId) {
    return false
  }
  const oldData = audit.old_data
  const newData = audit.new_data
  if (oldData !== null && (typeof oldData !== 'object' || Array.isArray(oldData))) return false
  if (newData !== null && (typeof newData !== 'object' || Array.isArray(newData))) return false
  return auditMatchesTransition(intent, audit)
}

export function evaluateRecoveryEvidence(
  _intent: AdminIntent,
  evidence: RecoveryEvidence,
): RecoveryVerdict {
  if (evidence.queryFailed) {
    return { status: 'pending', message: '只读查询失败，无法确认本次提交结果，保持待核对，不会自动重发写入。' }
  }
  if (evidence.candidateAudits.length > 1) {
    return { status: 'pending', message: '发现多条可能匹配的审计记录，无法唯一证明本次提交，保持待核对。' }
  }
  if (evidence.resourceMatches > 1) {
    return { status: 'pending', message: '目标存在多条匹配记录，无法唯一确认本次提交，保持待核对。' }
  }
  if (evidence.targetState === 'satisfied' && evidence.resourceMatches !== 1) {
    return { status: 'pending', message: '目标状态与资源匹配数量不一致，无法确认本次提交，保持待核对。' }
  }
  const candidate = evidence.candidateAudits.length === 1 ? evidence.candidateAudits[0] : null
  if (evidence.targetState === 'satisfied' && evidence.resourceMatches === 1) {
    if (candidate) {
      return { status: 'confirmed', message: '已通过当前状态与本次提交后的唯一审计记录，证明本次提交成功。' }
    }
    return {
      status: 'satisfied-unproven',
      message: '当前状态已满足，但未找到可归属于本次提交且排除历史记录的审计证据，无法确认本次提交是否成功，保持待核对。',
    }
  }
  if (candidate) {
    return { status: 'pending', message: '发现审计记录但当前目标状态不一致，无法确认本次提交，保持待核对。' }
  }
  if (evidence.targetState === 'satisfied') {
    return { status: 'satisfied-unproven', message: '当前状态已满足，但无法确认本次提交是否成功，保持待核对。' }
  }
  return { status: 'pending', message: '尚未取得可证明本次提交成功的只读证据，保持待核对，不会自动重发写入。' }
}

export async function runRecoveryCheck(intent: AdminIntent, deps: RecoveryDeps): Promise<RecoveryVerdict> {
  let target: RecoveryTargetProbe
  try {
    target = await deps.fetchTarget(intent)
  } catch {
    return { status: 'pending', message: '只读查询失败，无法确认本次提交结果，保持待核对，不会自动重发写入。' }
  }
  try {
    const auditRows = await deps.fetchAudit(intent, target)
    const candidateAudits = auditRows.filter((row) => auditMatchesIntent(intent, row, target.recordId))
    return evaluateRecoveryEvidence(intent, {
      queryFailed: false,
      targetState: target.state,
      resourceMatches: target.matches,
      candidateAudits,
    })
  } catch {
    return { status: 'pending', message: '只读查询失败，无法确认本次提交结果，保持待核对，不会自动重发写入。' }
  }
}

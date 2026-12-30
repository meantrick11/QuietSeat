import { parseAbsoluteInstant } from './adminTime.ts'

export type AdminIntentKind =
  | 'create-room'
  | 'create-closure'
  | 'cancel-reservation'
  | 'seat-status'
  | 'room-status'
  | 'schedule'
  | 'user-restriction'

export type IntentValue = string | number | boolean | null

export interface AuditBaseline {
  latestAuditId: number
  latestAuditCreatedAt: string | null
}

export interface AdminIntent {
  version: 2
  id: string
  userId: number
  kind: AdminIntentKind
  target: Record<string, IntentValue>
  createdAt: string
  baseline: AuditBaseline
}

const ALLOWED_FIELDS: Record<AdminIntentKind, string[]> = {
  'create-room': ['name', 'building', 'floor', 'seatCount'],
  'create-closure': ['roomId', 'startTime', 'endTime'],
  'cancel-reservation': ['reservationId', 'expectedStatus', 'roomId'],
  'seat-status': ['roomId', 'seatId', 'expectedStatus', 'targetStatus'],
  'room-status': ['roomId', 'expectedStatus', 'targetStatus'],
  'schedule': ['roomId', 'weekday', 'expectedOpen', 'expectedClose', 'targetOpen', 'targetClose'],
  'user-restriction': ['userId', 'expectedUpdatedAt', 'expectedRestrictedUntil', 'targetRestrictedUntil'],
}

const REQUIRED_FIELDS: Record<AdminIntentKind, string[]> = {
  'create-room': ['name', 'building', 'floor', 'seatCount'],
  'create-closure': ['roomId', 'startTime', 'endTime'],
  'cancel-reservation': ['reservationId', 'expectedStatus', 'roomId'],
  'seat-status': ['roomId', 'seatId', 'expectedStatus', 'targetStatus'],
  'room-status': ['roomId', 'expectedStatus', 'targetStatus'],
  'schedule': ['roomId', 'weekday', 'expectedOpen', 'expectedClose', 'targetOpen', 'targetClose'],
  'user-restriction': ['userId', 'expectedUpdatedAt', 'expectedRestrictedUntil', 'targetRestrictedUntil'],
}

const FORBIDDEN_KEYS = /reason|password|token|session|cookie|real_name|username|name$/i
const INTENT_ID = /^[A-Za-z0-9_-]{8,80}$/
let fallbackSequence = 0

export type SaveIntentOutcome = 'saved' | 'pending-exists' | 'storage-failed' | 'invalid'

function isPrimitive(value: unknown): value is IntentValue {
  return value === null || typeof value === 'boolean'
    || (typeof value === 'number' && Number.isFinite(value))
    || (typeof value === 'string' && value.length <= 120 && !/[\u0000-\u001f]/.test(value))
}

export function createAdminIntentId(now: Date = new Date()): string {
  const cryptoApi = globalThis.crypto
  if (cryptoApi && typeof cryptoApi.randomUUID === 'function') return cryptoApi.randomUUID()
  fallbackSequence += 1
  return `intent-${now.getTime().toString(36)}-${fallbackSequence}-${Math.random().toString(36).slice(2, 10)}`
}

export function intentStorageKey(userId: number): string {
  return `quietseat.admin.intent.${userId}`
}

function validateBaseline(raw: unknown): AuditBaseline | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = raw as Record<string, unknown>
  if (typeof value.latestAuditId !== 'number' || !Number.isInteger(value.latestAuditId) || value.latestAuditId < 0) return null
  if (value.latestAuditCreatedAt !== null && typeof value.latestAuditCreatedAt !== 'string') return null
  if (value.latestAuditId > 0 && parseAbsoluteInstant(value.latestAuditCreatedAt) === null) return null
  if (value.latestAuditCreatedAt !== null && value.latestAuditId === 0 && parseAbsoluteInstant(value.latestAuditCreatedAt) === null) return null
  return {
    latestAuditId: value.latestAuditId,
    latestAuditCreatedAt: value.latestAuditCreatedAt as string | null,
  }
}

export function validateIntent(raw: unknown, expectedUserId?: number): AdminIntent | null {
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null
  const value = raw as Record<string, unknown>
  if (value.version !== 2) return null
  if (typeof value.id !== 'string' || !INTENT_ID.test(value.id)) return null
  if (typeof value.userId !== 'number' || !Number.isInteger(value.userId) || value.userId <= 0) return null
  if (expectedUserId !== undefined && value.userId !== expectedUserId) return null
  if (typeof value.kind !== 'string' || !(value.kind in ALLOWED_FIELDS)) return null
  const kind = value.kind as AdminIntentKind
  if (!value.target || typeof value.target !== 'object' || Array.isArray(value.target)) return null
  const allowed = ALLOWED_FIELDS[kind]
  const target: Record<string, IntentValue> = {}
  for (const [key, item] of Object.entries(value.target as Record<string, unknown>)) {
    if (!allowed.includes(key)) return null
    if (FORBIDDEN_KEYS.test(key) && key !== 'name') return null
    if (!isPrimitive(item)) return null
    target[key] = item
  }
  for (const required of REQUIRED_FIELDS[kind]) {
    if (!Object.prototype.hasOwnProperty.call(target, required)) return null
  }
  if (Object.keys(target).length === 0) return null
  if (typeof value.createdAt !== 'string' || parseAbsoluteInstant(value.createdAt) === null) return null
  const baseline = validateBaseline(value.baseline)
  if (!baseline) return null
  return { version: 2, id: value.id, userId: value.userId, kind, target, createdAt: value.createdAt, baseline }
}

function readValidIntent(storage: IntentStorage, userId: number): AdminIntent | null {
  try {
    const text = storage.getItem(intentStorageKey(userId))
    if (!text) return null
    return validateIntent(JSON.parse(text), userId)
  } catch {
    return null
  }
}

export interface IntentStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

export function saveAdminIntent(
  storage: IntentStorage | null | undefined,
  userId: number,
  kind: AdminIntentKind,
  target: Record<string, IntentValue>,
  baseline: AuditBaseline,
  now: Date = new Date(),
  intentId: string = createAdminIntentId(now),
): SaveIntentOutcome {
  if (!storage || !Number.isInteger(userId) || userId <= 0) return 'invalid'
  if (!(kind in ALLOWED_FIELDS)) return 'invalid'
  if (!target || typeof target !== 'object') return 'invalid'
  try {
    if (readValidIntent(storage, userId)) return 'pending-exists'
  } catch {
    return 'storage-failed'
  }
  const candidate: AdminIntent = {
    version: 2,
    id: intentId,
    userId,
    kind,
    target: { ...target },
    createdAt: now.toISOString(),
    baseline: { ...baseline },
  }
  const normalized = validateIntent(candidate, userId)
  if (!normalized) return 'invalid'
  const text = JSON.stringify(normalized)
  try {
    const key = intentStorageKey(userId)
    storage.setItem(key, text)
    const back = storage.getItem(key)
    if (back !== text) return 'storage-failed'
    return validateIntent(JSON.parse(back), userId) ? 'saved' : 'storage-failed'
  } catch {
    return 'storage-failed'
  }
}

export function readAdminIntent(
  storage: IntentStorage | null | undefined,
  userId: number,
): AdminIntent | null {
  if (!storage || !Number.isInteger(userId) || userId <= 0) return null
  try {
    const key = intentStorageKey(userId)
    const text = storage.getItem(key)
    if (!text) return null
    const parsed = validateIntent(JSON.parse(text), userId)
    if (!parsed) {
      storage.removeItem(key)
      return null
    }
    return parsed
  } catch {
    return null
  }
}

export function clearAdminIntent(
  storage: IntentStorage | null | undefined,
  userId: number,
  intentId: string,
): boolean {
  if (!storage || !Number.isInteger(userId) || userId <= 0 || !INTENT_ID.test(intentId)) return false
  try {
    const existing = readValidIntent(storage, userId)
    if (!existing || existing.id !== intentId) return false
    storage.removeItem(intentStorageKey(userId))
    return storage.getItem(intentStorageKey(userId)) === null
  } catch {
    return false
  }
}

export function prepareFailureMessage(reason: 'pending' | 'baseline' | 'storage' | 'invalid'): string {
  if (reason === 'pending') return '存在待核对操作，请先在页面顶部完成只读核对或明确放弃后，再发起新的写入。'
  if (reason === 'baseline') return '无法读取审计核对基线，未发送写入请求，请稍后重试。'
  if (reason === 'storage') return '浏览器会话存储不可用，无法记录待核对意图，未发送写入请求。'
  return '待核对操作信息无效，未发送写入请求。'
}

const KIND_STATUS_LABELS: Record<string, string> = {
  ACTIVE: '正常', DISABLED: '停用', MAINTENANCE: '维修', BOOKED: '待签到', CANCELLED: '已取消',
}

export function describeAdminIntent(intent: AdminIntent): string {
  const t = intent.target
  switch (intent.kind) {
    case 'create-room':
      return `新建空间「${String(t.name ?? '未知')}」`
    case 'create-closure':
      return `空间 #${String(t.roomId)} 新增临时闭馆`
    case 'cancel-reservation':
      return `管理取消预约 #${String(t.reservationId)}`
    case 'seat-status':
      return `座位 #${String(t.seatId)} 状态变更为${KIND_STATUS_LABELS[String(t.targetStatus)] ?? String(t.targetStatus)}`
    case 'room-status':
      return `空间 #${String(t.roomId)} 状态变更为${KIND_STATUS_LABELS[String(t.targetStatus)] ?? String(t.targetStatus)}`
    case 'schedule':
      return `空间 #${String(t.roomId)} 周${String(t.weekday)} 开放计划变更`
    case 'user-restriction':
      return `学生 #${String(t.userId)} ${t.targetRestrictedUntil === null || t.targetRestrictedUntil === '' ? '解除预约限制' : '设置预约限制'}`
    default:
      return '管理操作待核对'
  }
}

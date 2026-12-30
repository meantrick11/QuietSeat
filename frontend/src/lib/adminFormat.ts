import type {
  AdminAuditLog, AdminRoomSeatInput, AdminScheduleDay, AdminScheduleInput,
} from '../api/admin.ts'
import type { AdminConflict, ApiError } from '../api/client.ts'
import { shanghaiParts } from './timeQuery.ts'

export const TABLE_LABELS: Record<string, string> = {
  users: '学生账户',
  study_rooms: '空间',
  seats: '座位',
  room_schedules: '开放计划',
  room_closures: '临时闭馆',
  reservations: '预约记录',
  violations: '违约记录',
}

export const FIELD_LABELS: Record<string, string> = {
  restricted_until: '限制至',
  name: '空间名称',
  building: '楼宇',
  floor: '楼层',
  description: '描述',
  status: '状态',
  room_id: '所属空间',
  seat_number: '座号',
  position_x: 'X 坐标',
  position_y: 'Y 坐标',
  rotation: '朝向',
  has_power: '电源',
  is_window: '靠窗',
  is_quiet: '安静',
  weekday: '星期',
  open_time: '开放时间',
  close_time: '关闭时间',
  start_time: '开始时间',
  end_time: '结束时间',
  user_id: '学生编号',
  seat_id: '座位编号',
  check_in_time: '签到时间',
  check_out_time: '签退时间',
  cancelled_at: '取消时间',
  cancel_reason: '取消原因',
  reservation_id: '预约编号',
  type: '违约类型',
  created_at: '发生时间',
  updated_at: '更新时间',
}

export const OPERATION_LABELS: Record<string, string> = {
  INSERT: '新增',
  UPDATE: '修改',
  DELETE: '删除',
}

export const STATUS_LABELS: Record<string, string> = {
  ACTIVE: '正常',
  DISABLED: '停用',
  MAINTENANCE: '维修',
  BOOKED: '待签到',
  CHECKED_IN: '已签到',
  COMPLETED: '已完成',
  CANCELLED: '已取消',
  NO_SHOW: '已违约',
}

export const WEEKDAY_LABELS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

export function tableLabel(tableName: string): string {
  return TABLE_LABELS[tableName] ?? tableName
}

export function fieldLabel(field: string): string {
  return FIELD_LABELS[field] ?? field
}

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status
}

export function weekdayLabel(value: number): string {
  return WEEKDAY_LABELS[value - 1] ?? `周${value}`
}

export function todayShanghaiDate(now: Date = new Date()): string {
  return shanghaiParts(now).date
}

function pad2(value: number): string {
  return String(value).padStart(2, '0')
}

export function formatShanghaiDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const ms = Date.parse(value)
  if (!Number.isFinite(ms)) return value
  const parts = shanghaiParts(new Date(ms))
  return `${parts.date} ${pad2(parts.hour)}:${pad2(parts.minute)}`
}

export function formatShanghaiDate(value: string | null | undefined): string {
  if (!value) return '—'
  const ms = Date.parse(value)
  if (!Number.isFinite(ms)) return value
  return shanghaiParts(new Date(ms)).date
}

export function formatShanghaiTime(value: string | null | undefined): string {
  if (!value) return '—'
  const ms = Date.parse(value)
  if (!Number.isFinite(ms)) return value
  const parts = shanghaiParts(new Date(ms))
  return `${pad2(parts.hour)}:${pad2(parts.minute)}`
}

export function shanghaiDateToISO(dateText: string, timeText = '00:00'): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateText)) return null
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(timeText)) return null
  const [year, month, day] = dateText.split('-').map(Number)
  const probe = new Date(Date.UTC(year, month - 1, day))
  if (probe.getUTCFullYear() !== year || probe.getUTCMonth() !== month - 1 || probe.getUTCDate() !== day) return null
  return `${dateText}T${timeText}:00+08:00`
}

export function shanghaiDateTimeToISO(dateText: string, timeText: string): string | null {
  return shanghaiDateToISO(dateText, timeText || '00:00')
}

export function splitShanghaiDate(value: string | null | undefined): string {
  return value ? formatShanghaiDate(value) : ''
}

export function splitShanghaiTime(value: string | null | undefined): string {
  return value ? formatShanghaiTime(value) : ''
}

export function formatAuditValue(value: unknown): string {
  if (value === null) return '空'
  if (value === undefined) return '未记录'
  if (typeof value === 'boolean') return value ? '是' : '否'
  if (typeof value === 'number') return String(value)
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

export function formatAuditScalar(field: string, value: unknown): string {
  if (value === null || value === undefined) return formatAuditValue(value)
  if (field === 'status' && typeof value === 'string') return statusLabel(value)
  if (['start_time', 'end_time', 'check_in_time', 'check_out_time', 'cancelled_at', 'created_at', 'updated_at', 'restricted_until'].includes(field) && typeof value === 'string') {
    return formatShanghaiDateTime(value)
  }
  return formatAuditValue(value)
}

export function formatRecordKey(tableName: string, recordId: string): string {
  if (tableName === 'room_schedules') {
    const [roomId, weekday] = recordId.split(':')
    const week = Number(weekday)
    if (roomId && Number.isInteger(week) && week >= 1 && week <= 7) return `房间 #${roomId} · ${weekdayLabel(week)}`
  }
  return `#${recordId}`
}

export function formatStaleFields(value: Record<string, unknown> | null): string {
  return Object.entries(value ?? {})
    .map(([key, item]) => `${fieldLabel(key)}：${formatAuditScalar(key, item)}`)
    .join('，')
}

export function formatOperator(operatorRole: string, operatorId: number | null): string {
  if (operatorRole === 'SYSTEM' || operatorId === null) return '系统任务'
  if (operatorRole === 'ADMIN') return `管理员 #${operatorId}`
  if (operatorRole === 'STUDENT') return `学生 #${operatorId}`
  return `操作者 #${operatorId}`
}

export interface AuditDiffRow {
  field: string
  label: string
  before: string
  after: string
  change: 'added' | 'removed' | 'changed'
}

export interface AuditDiffView {
  objectLabel: string
  operatorLabel: string
  timeLabel: string
  reasonLabel: string
  rows: AuditDiffRow[]
}

function isSameValue(left: unknown, right: unknown): boolean {
  return left === right || (left === undefined && right === null) || (left === null && right === undefined)
}

export function buildAuditDiff(entry: AdminAuditLog): AuditDiffView {
  const oldData = entry.old_data ?? {}
  const newData = entry.new_data ?? {}
  const keys = Array.from(new Set([...Object.keys(oldData), ...Object.keys(newData)]))
  const rows: AuditDiffRow[] = []
  for (const key of keys) {
    const before = oldData[key]
    const after = newData[key]
    if (entry.operation === 'UPDATE' && isSameValue(before, after)) continue
    let change: AuditDiffRow['change'] = 'changed'
    if (entry.operation === 'INSERT' || (before === undefined && after !== undefined)) change = 'added'
    else if (entry.operation === 'DELETE' || (after === undefined && before !== undefined)) change = 'removed'
    rows.push({
      field: key,
      label: fieldLabel(key),
      before: before === undefined ? '未记录' : formatAuditScalar(key, before),
      after: after === undefined ? '未记录' : formatAuditScalar(key, after),
      change,
    })
  }
  return {
    objectLabel: `${tableLabel(entry.table_name)} ${formatRecordKey(entry.table_name, entry.record_id)}`,
    operatorLabel: formatOperator(entry.operator_role, entry.operator_id),
    timeLabel: formatShanghaiDateTime(entry.created_at),
    reasonLabel: entry.reason?.trim() || '未填写原因',
    rows,
  }
}

export interface LayoutPreset {
  id: string
  label: string
  rows: number
  columns: number
  seats: AdminRoomSeatInput[]
}

export function buildSeatPreset(rows: number, columns = 8, prefix = 'A'): AdminRoomSeatInput[] {
  const seats: AdminRoomSeatInput[] = []
  const total = rows * columns
  for (let index = 0; index < total; index += 1) {
    const row = Math.floor(index / columns)
    const col = index % columns
    const number = total <= 99 ? `${prefix}${pad2(index + 1)}` : `${prefix}${index + 1}`
    seats.push({
      seat_number: number,
      position_x: col,
      position_y: row,
      rotation: 0,
      has_power: false,
      is_window: false,
      is_quiet: false,
    })
  }
  return seats
}

export const LAYOUT_PRESETS: LayoutPreset[] = [
  { id: '2x8', label: '16 座 · 两排（8 列）', rows: 2, columns: 8, seats: buildSeatPreset(2, 8) },
  { id: '3x8', label: '24 座 · 三排（8 列）', rows: 3, columns: 8, seats: buildSeatPreset(3, 8) },
]

export function defaultSchedules(openTime = '08:00', closeTime = '22:00'): AdminScheduleInput[] {
  return Array.from({ length: 7 }, (_, index) => ({
    weekday: index + 1,
    open_time: openTime,
    close_time: closeTime,
  }))
}

export function scheduleInputFromDays(days: AdminScheduleDay[]): Record<number, { open: string; close: string } | null> {
  const result: Record<number, { open: string; close: string } | null> = {}
  for (let weekday = 1; weekday <= 7; weekday += 1) {
    const day = days.find((item) => item.weekday === weekday)
    result[weekday] = day && day.open_time && day.close_time
      ? { open: day.open_time.slice(0, 5), close: day.close_time.slice(0, 5) }
      : null
  }
  return result
}

export interface ConflictSummary {
  total: number
  shown: AdminConflict[]
  truncated: boolean
}

export function summarizeConflicts(error: Pick<ApiError, 'conflict_count' | 'conflicts' | 'message'>): ConflictSummary {
  const list = Array.isArray(error.conflicts) ? error.conflicts.slice(0, 10) : []
  const declared = typeof error.conflict_count === 'number' ? error.conflict_count : list.length
  const total = Math.max(declared, list.length)
  return { total, shown: list, truncated: total > list.length }
}

export function errorMessage(error: unknown): string {
  if (error && typeof error === 'object' && 'message' in error && typeof (error as { message?: unknown }).message === 'string') {
    return (error as { message: string }).message
  }
  return '请求失败，请稍后重试'
}

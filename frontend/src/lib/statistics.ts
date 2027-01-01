import type {
  AdminDashboardResponse,
  AdminTrendDay,
  HeatmapCell,
  StudentStatisticsResponse,
  StudentStudyDay,
  StudentStudySession,
} from '../api/statistics.ts'

const SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000
export const ADMIN_TIMEZONE = 'Asia/Shanghai' as const
export type AdminTrendMetric = 'reservations' | 'minutes' | 'attendance'

export interface DateRange {
  from: string
  to: string
}

export interface FrozenStatisticsContext {
  role: 'STUDENT' | 'ADMIN'
  accountKey: string
  from: string
  to: string
  room_id: number | null
  timezone: string
}

export interface HeatSelection {
  weekday: number
  hour: number
}

function pad2(value: number): string {
  return String(value).padStart(2, '0')
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isNonNegInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 0
}

function parseDateKey(value: string): { year: number; month: number; day: number } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  if (month < 1 || month > 12 || day < 1) return null
  const maxDay = new Date(Date.UTC(year, month, 0)).getUTCDate()
  if (day > maxDay) return null
  return { year, month, day }
}

function dateKeyFromUtc(date: Date): string {
  return `${date.getUTCFullYear()}-${pad2(date.getUTCMonth() + 1)}-${pad2(date.getUTCDate())}`
}

export function todayInShanghai(now: Date): string {
  const shifted = new Date(now.getTime() + SHANGHAI_OFFSET_MS)
  return dateKeyFromUtc(shifted)
}

export function addDays(dateKey: string, days: number): string {
  const parsed = parseDateKey(dateKey)
  if (!parsed) return dateKey
  const date = new Date(Date.UTC(parsed.year, parsed.month - 1, parsed.day + days))
  return dateKeyFromUtc(date)
}

export function studentDefaultRange(now: Date): DateRange {
  const today = todayInShanghai(now)
  return { from: `${today.slice(0, 7)}-01`, to: today }
}

export function adminDefaultRange(now: Date): DateRange {
  const today = todayInShanghai(now)
  return { from: addDays(today, -6), to: today }
}

export function shiftMonthKey(monthKey: string, delta: number): string {
  const match = /^(\d{4})-(\d{2})$/.exec(monthKey)
  if (!match) return monthKey
  const total = Number(match[1]) * 12 + (Number(match[2]) - 1) + delta
  const year = Math.floor(total / 12)
  const month = ((total % 12) + 12) % 12 + 1
  return `${year}-${pad2(month)}`
}

export function monthRangeFor(monthKey: string, todayKey: string): DateRange | null {
  const match = /^(\d{4})-(\d{2})$/.exec(monthKey)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  if (month < 1 || month > 12) return null
  const first = `${monthKey}-01`
  if (first > todayKey) return null
  const lastDay = new Date(Date.UTC(year, month, 0)).getUTCDate()
  const last = `${monthKey}-${pad2(lastDay)}`
  return { from: first, to: monthKey === todayKey.slice(0, 7) ? todayKey : last }
}

export function validateDateRange(from: string, to: string, todayKey: string): string | null {
  const a = parseDateKey(from)
  const b = parseDateKey(to)
  if (!a || !b) return '日期必须为有效的 YYYY-MM-DD'
  if (from > to) return '起始日期不得晚于结束日期'
  const start = Date.UTC(a.year, a.month - 1, a.day)
  const end = Date.UTC(b.year, b.month - 1, b.day)
  const span = Math.floor((end - start) / 86400000) + 1
  if (span > 31) return '日期跨度不得超过 31 天'
  if (to > todayKey) return '结束日期不得晚于上海今天'
  return null
}

export function buildCalendarGrid(year: number, month: number): Array<{ date: string | null; day: number | null }> {
  if (!Number.isInteger(year) || !Number.isInteger(month) || month < 1 || month > 12) return []
  const firstWeekday = new Date(Date.UTC(year, month - 1, 1)).getUTCDay()
  const leading = (firstWeekday + 6) % 7
  const totalDays = new Date(Date.UTC(year, month, 0)).getUTCDate()
  const cells: Array<{ date: string | null; day: number | null }> = []
  for (let i = 0; i < leading; i += 1) cells.push({ date: null, day: null })
  for (let day = 1; day <= totalDays; day += 1) {
    cells.push({ date: `${year}-${pad2(month)}-${pad2(day)}`, day })
  }
  while (cells.length % 7 !== 0) cells.push({ date: null, day: null })
  return cells
}

export function formatPercent(rate: number | null | undefined): string {
  if (rate === null || rate === undefined || typeof rate !== 'number' || !Number.isFinite(rate)) {
    return '暂无数据'
  }
  const rounded = Math.round(rate * 1000) / 10
  const whole = Math.abs(rounded - Math.round(rounded)) < 1e-9
  return `${whole ? Math.round(rounded) : rounded.toFixed(1)}%`
}

export function formatDurationLabel(minutes: number): string {
  if (typeof minutes !== 'number' || !Number.isFinite(minutes) || minutes <= 0) return '0 分钟'
  const total = Math.floor(minutes)
  const hours = Math.floor(total / 60)
  const rest = total % 60
  if (hours > 0 && rest > 0) return `${hours} 小时 ${rest} 分`
  if (hours > 0) return `${hours} 小时`
  return `${rest} 分钟`
}

export function averageDailyMinutes(minutes: number, studyDays: number): number {
  if (!Number.isFinite(minutes) || !Number.isFinite(studyDays) || minutes <= 0 || studyDays <= 0) return 0
  return Math.floor(minutes / studyDays)
}

export function formatCount(value: number): string {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return Math.trunc(value).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

export function formatDateCn(dateKey: string): string {
  const parsed = parseDateKey(dateKey)
  if (!parsed) return dateKey
  return `${parsed.month} 月 ${parsed.day} 日`
}

export function formatRangeLabel(from: string, to: string): string {
  return `${formatDateCn(from)} — ${formatDateCn(to)}`
}

export function formatDateTimeRange(startIso: string, endIso: string): string {
  const start = new Date(startIso)
  const end = new Date(endIso)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return '—'
  const a = new Date(start.getTime() + SHANGHAI_OFFSET_MS)
  const b = new Date(end.getTime() + SHANGHAI_OFFSET_MS)
  return `${pad2(a.getUTCHours())}:${pad2(a.getUTCMinutes())}–${pad2(b.getUTCHours())}:${pad2(b.getUTCMinutes())}`
}

export function formatAsOfClock(asOf: string): string {
  const date = new Date(asOf)
  if (Number.isNaN(date.getTime())) return '—'
  const shifted = new Date(date.getTime() + SHANGHAI_OFFSET_MS)
  return `${pad2(shifted.getUTCHours())}:${pad2(shifted.getUTCMinutes())}`
}

export function chineseMonth(month: number): string {
  return ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十', '十一', '十二'][month - 1] ?? String(month)
}

export function formatMonthHeroTitle(monthKey: string): string {
  const match = /^(\d{4})-(\d{2})$/.exec(monthKey)
  if (!match) return '自习时光'
  return `${chineseMonth(Number(match[2]))}月的自习时光`
}

export function heatCoordKey(weekday: number, hour: number): string {
  return `${weekday}-${hour}`
}

export function heatLevel(minutes: number, maxMinutes: number): 0 | 1 | 2 | 3 | 4 | 5 {
  if (!Number.isFinite(minutes) || minutes <= 0 || !Number.isFinite(maxMinutes) || maxMinutes <= 0) return 0
  const level = Math.ceil((minutes / maxMinutes) * 5)
  return Math.min(5, Math.max(1, level)) as 1 | 2 | 3 | 4 | 5
}

export function heatmapIndex(cells: HeatmapCell[]): Map<string, HeatmapCell> {
  const map = new Map<string, HeatmapCell>()
  for (const cell of cells) map.set(heatCoordKey(cell.weekday, cell.hour), cell)
  return map
}

export function defaultHeatSelection(cells: HeatmapCell[]): HeatSelection | null {
  let best: HeatmapCell | null = null
  for (const cell of cells) {
    if (cell.seat_minutes <= 0) continue
    if (!best || cell.seat_minutes > best.seat_minutes) best = cell
  }
  return best ? { weekday: best.weekday, hour: best.hour } : null
}

export function resolveHeatSelection(selected: HeatSelection | null, cells: HeatmapCell[]): HeatSelection | null {
  if (selected) {
    const key = heatCoordKey(selected.weekday, selected.hour)
    const cell = cells.find((item) => heatCoordKey(item.weekday, item.hour) === key)
    if (cell && cell.seat_minutes > 0) return { ...selected }
  }
  return defaultHeatSelection(cells)
}

export function moveHeatSelection(selection: HeatSelection, deltaWeekday: number, deltaHour: number): HeatSelection {
  return {
    weekday: (((selection.weekday - 1 + deltaWeekday) % 7) + 7) % 7 + 1,
    hour: (((selection.hour + deltaHour) % 24) + 24) % 24,
  }
}

export function seatIdentityKey(row: { room_id: number; seat_id: number; seat_number: string }): string {
  return `${row.room_id}:${row.seat_id}:${row.seat_number}`
}

export interface FrequentRoom {
  room_id: number
  room_name: string
  study_minutes: number
}

export function aggregateFrequentRooms(sessions: StudentStudySession[]): FrequentRoom[] {
  const byRoom = new Map<number, FrequentRoom>()
  for (const session of sessions) {
    const existing = byRoom.get(session.room_id)
    if (existing) existing.study_minutes += session.study_minutes
    else byRoom.set(session.room_id, {
      room_id: session.room_id,
      room_name: session.room_name,
      study_minutes: session.study_minutes,
    })
  }
  return [...byRoom.values()].sort((a, b) => (
    b.study_minutes - a.study_minutes || a.room_id - b.room_id
  ))
}

export function chooseStudentInitialDay(days: StudentStudyDay[]): string {
  for (let index = days.length - 1; index >= 0; index -= 1) {
    if (days[index].study_minutes > 0) return days[index].day
  }
  return days.at(-1)?.day ?? ''
}

export function chooseAdminInitialDay(days: AdminTrendDay[], preferredTo: string): string {
  if (days.some((row) => row.day === preferredTo)) return preferredTo
  return days.at(-1)?.day ?? preferredTo
}

export function resolveSelectedDay(selected: string | null, dayKeys: string[], preferred: string): string {
  if (selected && dayKeys.includes(selected)) return selected
  if (dayKeys.includes(preferred)) return preferred
  return dayKeys.at(-1) ?? preferred
}

export interface UnusedSeatGroup {
  room_id: number
  room_name: string
  seats: Array<{ seat_id: number; seat_number: string }>
}

export function groupUnusedSeats(seats: Array<{ room_id: number; room_name: string; seat_id: number; seat_number: string }>): UnusedSeatGroup[] {
  const groups = new Map<number, UnusedSeatGroup>()
  for (const seat of seats) {
    const group = groups.get(seat.room_id)
    if (group) group.seats.push({ seat_id: seat.seat_id, seat_number: seat.seat_number })
    else groups.set(seat.room_id, {
      room_id: seat.room_id,
      room_name: seat.room_name,
      seats: [{ seat_id: seat.seat_id, seat_number: seat.seat_number }],
    })
  }
  return [...groups.values()]
}

function expectedDays(from: string, to: string): string[] {
  const a = parseDateKey(from)
  const b = parseDateKey(to)
  if (!a || !b || from > to) return []
  const result: string[] = []
  let current = from
  let guard = 0
  while (current <= to && guard < 40) {
    result.push(current)
    current = addDays(current, 1)
    guard += 1
  }
  return result
}

function metaMatches(meta: unknown, context: FrozenStatisticsContext): string | null {
  if (!isRecord(meta)) return 'meta 缺失'
  if (meta.from !== context.from || meta.to !== context.to) return 'meta 日期与请求不一致'
  if (meta.timezone !== context.timezone || meta.timezone !== ADMIN_TIMEZONE) return 'meta 时区与请求不一致'
  if (meta.room_id !== context.room_id) return 'meta 空间与请求不一致'
  if (typeof meta.as_of !== 'string' || !meta.as_of.includes('T')) return 'meta 采样时间无效'
  return null
}

function ratioMatches(value: unknown, numerator: number, denominator: number): boolean {
  if (denominator === 0) return value === null
  return typeof value === 'number' && Number.isFinite(value) && Math.abs(value - numerator / denominator) < 1e-9
}

function validateHeatmap(heatmap: unknown): string | null {
  if (!isRecord(heatmap) || heatmap.unit !== 'seat_minutes') return 'heatmap 缺失或单位不符'
  if (!Array.isArray(heatmap.cells) || heatmap.cells.length !== 168) return 'heatmap 格数必须为 168'
  const seen = new Set<string>()
  for (const cell of heatmap.cells) {
    if (!isRecord(cell)) return 'heatmap 格结构无效'
    const { weekday, hour, seat_minutes: minutes } = cell
    if (typeof weekday !== 'number' || !Number.isInteger(weekday) || weekday < 1 || weekday > 7) return 'heatmap weekday 无效'
    if (typeof hour !== 'number' || !Number.isInteger(hour) || hour < 0 || hour > 23) return 'heatmap hour 无效'
    if (!isNonNegInt(minutes)) return 'heatmap 分钟无效'
    const key = heatCoordKey(weekday, hour)
    if (seen.has(key)) return 'heatmap 坐标重复'
    seen.add(key)
  }
  return seen.size === 168 ? null : 'heatmap 坐标不全'
}

export function validateAdminDashboardPayload(payload: unknown, context: FrozenStatisticsContext): string | null {
  if (!isRecord(payload)) return '响应结构无效'
  const metaError = metaMatches(payload.meta, context)
  if (metaError) return metaError
  const current = payload.current
  if (!isRecord(current)) return 'current 缺失'
  if (!isNonNegInt(current.occupied) || !isNonNegInt(current.capacity)) return 'current 计数无效'
  if (current.occupied > current.capacity || !ratioMatches(current.occupancy_rate, current.occupied, current.capacity)) {
    return 'current 上座率不一致'
  }
  const expected = expectedDays(context.from, context.to)
  if (!Array.isArray(payload.days) || payload.days.length !== expected.length) return 'days 覆盖不完整'
  const sums = { reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0 }
  for (let index = 0; index < expected.length; index += 1) {
    const row = payload.days[index]
    if (!isRecord(row) || row.day !== expected[index]) return 'days 日期顺序或重复异常'
    for (const key of Object.keys(sums) as Array<keyof typeof sums>) {
      if (!isNonNegInt(row[key])) return 'days 计数无效'
      sums[key] += row[key] as number
    }
    if ((row.signed as number) > (row.eligible as number)
      || !ratioMatches(row.attendance_rate, row.signed as number, row.eligible as number)) {
      return 'days 签到率不一致'
    }
  }
  const summary = payload.summary
  if (!isRecord(summary)) return 'summary 缺失'
  for (const key of Object.keys(sums) as Array<keyof typeof sums>) {
    if (!isNonNegInt(summary[key]) || summary[key] !== sums[key]) return 'summary 与逐日合计不一致'
  }
  if ((summary.signed as number) > (summary.eligible as number)
    || !ratioMatches(summary.attendance_rate, summary.signed as number, summary.eligible as number)) {
    return 'summary 签到率不一致'
  }
  if (!Array.isArray(payload.top_seats) || !Array.isArray(payload.unused_seats)) return '排行或未预约结构无效'
  const heatError = validateHeatmap(payload.heatmap)
  if (heatError) return heatError
  return null
}

export function validateStudentStatisticsPayload(payload: unknown, context: FrozenStatisticsContext): string | null {
  if (!isRecord(payload)) return '响应结构无效'
  const metaError = metaMatches(payload.meta, context)
  if (metaError) return metaError
  const expected = expectedDays(context.from, context.to)
  if (!Array.isArray(payload.days) || payload.days.length !== expected.length) return 'days 覆盖不完整'
  const totals = { study_minutes: 0, study_days: 0, completed_count: 0, no_show_count: 0 }
  const daily = new Map<string, { minutes: number; completed: number }>()
  for (let index = 0; index < expected.length; index += 1) {
    const row = payload.days[index]
    if (!isRecord(row) || row.day !== expected[index]) return 'days 日期顺序或重复异常'
    if (!isNonNegInt(row.study_minutes) || !isNonNegInt(row.completed_count) || !isNonNegInt(row.no_show_count)) {
      return 'days 计数无效'
    }
    totals.study_minutes += row.study_minutes
    totals.study_days += row.study_minutes > 0 ? 1 : 0
    totals.completed_count += row.completed_count
    totals.no_show_count += row.no_show_count
    daily.set(row.day as string, { minutes: row.study_minutes, completed: row.completed_count })
  }
  const summary = payload.summary
  if (!isRecord(summary)) return 'summary 缺失'
  for (const key of Object.keys(totals) as Array<keyof typeof totals>) {
    if (!isNonNegInt(summary[key]) || summary[key] !== totals[key]) return 'summary 与逐日合计不一致'
  }
  if (!Array.isArray(payload.sessions)) return 'sessions 结构无效'
  const sessionCounts = new Map<string, number>()
  const sessionMinutes = new Map<string, number>()
  for (const item of payload.sessions) {
    if (!isRecord(item)) return 'session 结构无效'
    const day = item.day
    if (typeof day !== 'string' || !daily.has(day)) return 'session 日期越界'
    if (!isNonNegInt(item.reservation_id) || item.reservation_id === 0 || !isNonNegInt(item.study_minutes)) {
      return 'session 字段无效'
    }
    sessionCounts.set(day, (sessionCounts.get(day) ?? 0) + 1)
    sessionMinutes.set(day, (sessionMinutes.get(day) ?? 0) + item.study_minutes)
  }
  for (const [day, row] of daily) {
    if ((sessionCounts.get(day) ?? 0) !== row.completed || (sessionMinutes.get(day) ?? 0) !== row.minutes) {
      return 'sessions 与逐日完成明细不一致'
    }
  }
  return null
}

export function buildStudentRangeFromQuery(
  query: Record<string, unknown>,
  now: Date,
): { from: string; to: string; day: string | null; hadInvalid: boolean } {
  const today = todayInShanghai(now)
  const defaultRange = studentDefaultRange(now)
  const rawFrom = typeof query.from === 'string' ? query.from : ''
  const rawTo = typeof query.to === 'string' ? query.to : ''
  const hasRangeInput = query.from !== undefined || query.to !== undefined
  const rangeError = validateDateRange(rawFrom, rawTo, today)
  let range = defaultRange
  let hadInvalid = false
  if (rangeError) {
    hadInvalid = hasRangeInput
  } else {
    const fromMonth = rawFrom.slice(0, 7)
    const toMonth = rawTo.slice(0, 7)
    const anchorMonth = fromMonth === toMonth ? fromMonth : toMonth
    const monthRange = monthRangeFor(anchorMonth, today)
    if (monthRange) {
      range = monthRange
      if (rawFrom !== monthRange.from || rawTo !== monthRange.to) hadInvalid = true
    } else {
      hadInvalid = true
    }
  }
  let day: string | null = null
  const rawDay = query.day
  if (typeof rawDay === 'string' && parseDateKey(rawDay) && rawDay >= range.from && rawDay <= range.to) {
    day = rawDay
  } else if (query.day !== undefined) {
    hadInvalid = true
  }
  return { from: range.from, to: range.to, day, hadInvalid }
}

export function buildAdminRangeFromQuery(
  query: Record<string, unknown>,
  now: Date,
): { from: string; to: string; room_id: number | null; day: string | null; hadInvalid: boolean } {
  const today = todayInShanghai(now)
  const rawFrom = typeof query.from === 'string' ? query.from : ''
  const rawTo = typeof query.to === 'string' ? query.to : ''
  const error = validateDateRange(rawFrom, rawTo, today)
  const range = error ? adminDefaultRange(now) : { from: rawFrom, to: rawTo }
  const rawRoom = query.room_id
  let roomId: number | null = null
  if (typeof rawRoom === 'string' && /^[1-9][0-9]*$/.test(rawRoom) && rawRoom.length <= 19) {
    const value = Number(rawRoom)
    if (Number.isSafeInteger(value) && value > 0) roomId = value
  }
  const day = typeof query.day === 'string' && query.day >= range.from && query.day <= range.to ? query.day : null
  return { ...range, room_id: roomId, day, hadInvalid: Boolean(rawFrom || rawTo) && Boolean(error) }
}

export function buildRangeQuery(params: {
  from: string
  to: string
  day?: string | null
  room_id?: number | null
}): Record<string, string> {
  const query: Record<string, string> = { from: params.from, to: params.to }
  if (params.room_id !== undefined && params.room_id !== null) query.room_id = String(params.room_id)
  if (params.day) query.day = params.day
  return query
}

export function validateDashboardResponse(
  payload: AdminDashboardResponse | unknown,
  context: FrozenStatisticsContext,
): string | null {
  return validateAdminDashboardPayload(payload, context)
}

export function validateStudentResponse(
  payload: StudentStatisticsResponse | unknown,
  context: FrozenStatisticsContext,
): string | null {
  return validateStudentStatisticsPayload(payload, context)
}

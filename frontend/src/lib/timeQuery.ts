export interface DayOption {
  value: string
  label: string
}

export interface TimeSelection {
  date: string
  start: string
  end: string
}

export interface ExploreQueryState extends TimeSelection {
  q: string
  power: boolean
  window: boolean
  quiet: boolean
}

export interface RoomQueryLike {
  name: string
  building: string
  floor: number
  description: string | null
  available_count: number | null
}

const SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000
export const OPEN_MINUTE = 8 * 60
export const CLOSE_MINUTE = 22 * 60
export const MIN_DURATION_MINUTES = 30
export const MAX_DURATION_MINUTES = 240

function pad2(value: number): string {
  return String(value).padStart(2, '0')
}

export interface ShanghaiParts {
  date: string
  year: number
  month: number
  day: number
  weekday: number
  hour: number
  minute: number
  second: number
  minutes: number
}

export function shanghaiParts(now: Date): ShanghaiParts {
  const shifted = new Date(now.getTime() + SHANGHAI_OFFSET_MS)
  const year = shifted.getUTCFullYear()
  const month = shifted.getUTCMonth() + 1
  const day = shifted.getUTCDate()
  const weekday = shifted.getUTCDay() === 0 ? 7 : shifted.getUTCDay()
  return {
    date: `${year}-${pad2(month)}-${pad2(day)}`,
    year,
    month,
    day,
    weekday,
    hour: shifted.getUTCHours(),
    minute: shifted.getUTCMinutes(),
    second: shifted.getUTCSeconds(),
    minutes: shifted.getUTCHours() * 60 + shifted.getUTCMinutes(),
  }
}

export function addDays(dateKey: string, days: number): string {
  const [year, month, day] = dateKey.split('-').map(Number)
  const shifted = new Date(Date.UTC(year, month - 1, day + days))
  return `${shifted.getUTCFullYear()}-${pad2(shifted.getUTCMonth() + 1)}-${pad2(shifted.getUTCDate())}`
}

export function dayOptions(now: Date): DayOption[] {
  const today = shanghaiParts(now).date
  return Array.from({ length: 7 }, (_, index) => {
    const value = addDays(today, index)
    const [, month, day] = value.split('-')
    const label = index === 0 ? `今天 · ${month}/${day}` : index === 1 ? `明天 · ${month}/${day}` : `${month}/${day}`
    return { value, label }
  })
}

export function formatMonthDayCn(dateKey: string): string {
  const [, month, day] = dateKey.split('-')
  return `${Number(month)} 月 ${Number(day)} 日`
}

export function formatTime(minutes: number): string {
  return `${pad2(Math.floor(minutes / 60))}:${pad2(minutes % 60)}`
}

export function parseTime(text: string): number | null {
  if (!/^([01]\d|2[0-3]):(00|30)$/.test(text)) return null
  const [hour, minute] = text.split(':').map(Number)
  return hour * 60 + minute
}

function secondsOfDay(parts: ShanghaiParts): number {
  return parts.hour * 3600 + parts.minute * 60 + parts.second
}

export function earliestStartMinute(now: Date, dateKey: string): number | null {
  const today = shanghaiParts(now)
  if (!dayOptions(now).some((option) => option.value === dateKey)) return null
  let base = OPEN_MINUTE
  if (dateKey === today.date) {
    const nextSlot = Math.ceil(secondsOfDay(today) / 1800) * 30
    base = Math.max(base, nextSlot)
  }
  if (base > CLOSE_MINUTE - MIN_DURATION_MINUTES) return null
  return base
}

export function startSlots(now: Date, dateKey: string): number[] {
  const earliest = earliestStartMinute(now, dateKey)
  if (earliest === null) return []
  const values: number[] = []
  for (let minute = earliest; minute <= CLOSE_MINUTE - MIN_DURATION_MINUTES; minute += 30) {
    values.push(minute)
  }
  return values
}

export function endSlots(startMinute: number): number[] {
  const values: number[] = []
  const upper = Math.min(startMinute + MAX_DURATION_MINUTES, CLOSE_MINUTE)
  for (let minute = startMinute + MIN_DURATION_MINUTES; minute <= upper; minute += 30) {
    values.push(minute)
  }
  return values
}

export function defaultEndMinute(startMinute: number): number {
  return Math.min(startMinute + 120, CLOSE_MINUTE)
}

export function normalizeSelection(now: Date, candidate: Partial<TimeSelection> = {}): TimeSelection {
  const today = shanghaiParts(now).date
  const validDates = dayOptions(now).map((option) => option.value)
  let date = typeof candidate.date === 'string' && validDates.includes(candidate.date)
    ? candidate.date
    : (startSlots(now, today).length ? today : addDays(today, 1))
  let slots = startSlots(now, date)
  if (!slots.length) {
    date = addDays(today, 1)
    slots = startSlots(now, date)
  }
  let start = typeof candidate.start === 'string' ? parseTime(candidate.start) : null
  if (start === null || !slots.includes(start)) start = slots[0]
  const ends = endSlots(start)
  let end = typeof candidate.end === 'string' ? parseTime(candidate.end) : null
  if (end === null || !ends.includes(end)) end = defaultEndMinute(start)
  return { date, start: formatTime(start), end: formatTime(end) }
}

export function defaultSelection(now: Date): TimeSelection {
  return normalizeSelection(now, {})
}

export function toShanghaiISO(dateKey: string, timeText: string): string {
  if (parseTime(timeText) === null) throw new Error('无效时间')
  return `${dateKey}T${timeText}:00+08:00`
}

export function formatTimeRange(start: string, end: string): string {
  return `${start} – ${end}`
}

export function durationMinutes(start: string, end: string): number | null {
  const startMinute = parseTime(start)
  const endMinute = parseTime(end)
  if (startMinute === null || endMinute === null || endMinute <= startMinute) return null
  return endMinute - startMinute
}

export function formatDuration(start: string, end: string): string {
  const minutes = durationMinutes(start, end)
  if (minutes === null) return '—'
  return `${minutes / 60} 小时`
}

export function greetingForShanghai(now: Date): string {
  const hour = shanghaiParts(now).hour
  if (hour < 9) return '早上好'
  if (hour < 12) return '上午好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
}

export function pickString(raw: unknown): string | undefined {
  if (typeof raw === 'string') return raw
  if (Array.isArray(raw) && typeof raw[0] === 'string') return raw[0]
  return undefined
}

function truthyFlag(raw: unknown): boolean {
  const value = pickString(raw)
  return value === '1' || value === 'true'
}

export function parseTimeQuery(raw: Record<string, unknown>, now: Date): TimeSelection {
  return normalizeSelection(now, {
    date: pickString(raw.date),
    start: pickString(raw.start),
    end: pickString(raw.end),
  })
}

export function serializeTimeQuery(selection: TimeSelection): Record<string, string> {
  return { date: selection.date, start: selection.start, end: selection.end }
}

export function parseExploreQuery(raw: Record<string, unknown>, now: Date): ExploreQueryState {
  const time = parseTimeQuery(raw, now)
  return {
    ...time,
    q: (pickString(raw.q) ?? '').trim().slice(0, 60),
    power: truthyFlag(raw.power),
    window: truthyFlag(raw.window),
    quiet: truthyFlag(raw.quiet),
  }
}

export function serializeExploreQuery(state: ExploreQueryState): Record<string, string> {
  const query: Record<string, string> = serializeTimeQuery(state)
  const keyword = state.q.trim()
  if (keyword) query.q = keyword
  if (state.power) query.power = '1'
  if (state.window) query.window = '1'
  if (state.quiet) query.quiet = '1'
  return query
}

export function clearExploreFilters(state: ExploreQueryState): ExploreQueryState {
  return { ...state, q: '', power: false, window: false, quiet: false }
}

export function hasActiveFilters(state: ExploreQueryState): boolean {
  return Boolean(state.q.trim() || state.power || state.window || state.quiet)
}

export function describeAvailableCount(count: number | null | undefined): string {
  if (typeof count !== 'number' || !Number.isFinite(count)) return '余座未查询'
  return `${count} 座可选`
}

export function isRoomVisibleWithFilters(room: Pick<RoomQueryLike, 'available_count'>, facilityActive: boolean): boolean {
  if (!facilityActive) return true
  return typeof room.available_count === 'number' && room.available_count > 0
}

export function filterRooms<T extends RoomQueryLike>(rooms: T[], state: ExploreQueryState): T[] {
  const keyword = state.q.trim().toLowerCase()
  const facilityActive = state.power || state.window || state.quiet
  return rooms.filter((room) => {
    if (!isRoomVisibleWithFilters(room, facilityActive)) return false
    if (!keyword) return true
    const haystack = [
      room.name,
      room.building,
      `${room.floor} 层`,
      `${room.floor}层`,
      room.description ?? '',
    ].join(' ').toLowerCase()
    return haystack.includes(keyword)
  })
}

export type MapOrigin = 'home' | 'explore'

export interface MapQueryState extends ExploreQueryState {
  from: MapOrigin
}

export function parseMapQuery(raw: Record<string, unknown>, now: Date): MapQueryState {
  const base = parseExploreQuery(raw, now)
  return { ...base, from: pickString(raw.from) === 'home' ? 'home' : 'explore' }
}

export function serializeMapQuery(state: MapQueryState): Record<string, string> {
  return { ...serializeExploreQuery(state), from: state.from }
}

export function buildMapReturnRoute(state: MapQueryState): { path: string; query: Record<string, string> } {
  if (state.from === 'home') {
    return { path: '/home', query: serializeTimeQuery(state) }
  }
  return { path: '/explore', query: serializeExploreQuery(state) }
}

export function parseDateKey(dateKey: string): { year: number; month: number; day: number } | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateKey)) return null
  const [year, month, day] = dateKey.split('-').map(Number)
  const check = new Date(Date.UTC(year, month - 1, day))
  if (check.getUTCFullYear() !== year || check.getUTCMonth() !== month - 1 || check.getUTCDate() !== day) return null
  return { year, month, day }
}

export function isoWeekday(dateKey: string): number | null {
  const parts = parseDateKey(dateKey)
  if (!parts) return null
  const weekday = new Date(Date.UTC(parts.year, parts.month - 1, parts.day)).getUTCDay()
  return weekday === 0 ? 7 : weekday
}

export type SelectionInvalidReason = 'outside-window' | 'invalid-duration' | 'past'

export interface SelectionValidity {
  valid: boolean
  reason: 'ok' | SelectionInvalidReason
}

export function selectionValidity(now: Date, selection: TimeSelection): SelectionValidity {
  const current = shanghaiParts(now)
  const validDates = dayOptions(now).map((option) => option.value)
  if (!validDates.includes(selection.date)) return { valid: false, reason: 'outside-window' }
  const startMinute = parseTime(selection.start)
  const endMinute = parseTime(selection.end)
  if (startMinute === null || endMinute === null) return { valid: false, reason: 'invalid-duration' }
  const duration = endMinute - startMinute
  if (duration < MIN_DURATION_MINUTES || duration > MAX_DURATION_MINUTES) {
    return { valid: false, reason: 'invalid-duration' }
  }
  if (selection.date === current.date) {
    const nowSeconds = current.hour * 3600 + current.minute * 60 + current.second
    if (startMinute * 60 < nowSeconds) return { valid: false, reason: 'past' }
  }
  return { valid: true, reason: 'ok' }
}

export function formatCheckInWindow(start: string): { from: string; to: string } | null {
  const startMinute = parseTime(start)
  if (startMinute === null) return null
  const from = (startMinute - 10 + 1440) % 1440
  const to = (startMinute + 15) % 1440
  return { from: formatTime(from), to: formatTime(to) }
}

export function formatCheckInNote(start: string): string {
  const window = formatCheckInWindow(start)
  if (!window) return ''
  return `预约成功后请于 ${window.from} 起、${window.to} 前签到。`
}

export function formatDateLabel(now: Date, dateKey: string): string {
  const option = dayOptions(now).find((item) => item.value === dateKey)
  if (option) return option.label
  return parseDateKey(dateKey) ? formatMonthDayCn(dateKey) : dateKey
}

export interface RoomScheduleLike {
  weekday: number
  open_time: string
  close_time: string
}

function parseClock(text: string): number | null {
  if (!/^([01]\d|2[0-3]):([0-5]\d)$/.test(text)) return null
  const [hour, minute] = text.split(':').map(Number)
  return hour * 60 + minute
}

export function isWithinRoomSchedule(
  schedule: RoomScheduleLike[] | null | undefined,
  dateKey: string,
  start: string,
  end: string,
): boolean | null {
  if (!Array.isArray(schedule) || schedule.length === 0) return null
  const weekday = isoWeekday(dateKey)
  if (weekday === null) return null
  const rule = schedule.find((item) => item.weekday === weekday)
  if (!rule) return false
  const openMinute = parseClock(rule.open_time)
  const closeMinute = parseClock(rule.close_time)
  const startMinute = parseTime(start)
  const endMinute = parseTime(end)
  if (openMinute === null || closeMinute === null || startMinute === null || endMinute === null) return null
  return startMinute >= openMinute && endMinute <= closeMinute && startMinute < endMinute
}

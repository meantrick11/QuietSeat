export type ReservationStatus = 'BOOKED' | 'CHECKED_IN' | 'COMPLETED' | 'CANCELLED' | 'NO_SHOW'

export interface ReservationLike {
  id: number
  seat_id: number
  start_time: string
  end_time: string
  status: string
  check_in_time: string | null
  check_out_time: string | null
  cancelled_at: string | null
  cancel_reason: string | null
  created_at: string
  updated_at: string
}

export type ReservationStage =
  | 'booked-waiting'
  | 'booked-checkin'
  | 'booked-checkin-only'
  | 'booked-overdue'
  | 'checked-in-early'
  | 'studying'
  | 'checked-in-pending'
  | 'completed'
  | 'cancelled'
  | 'no-show'
  | 'invalid'

export type ReservationTone = 'booked' | 'checked' | 'done' | 'cancelled' | 'noshow' | 'invalid'

export interface ReservationView {
  stage: ReservationStage
  statusLabel: string
  tone: ReservationTone
  current: boolean
  canCancel: boolean
  canCheckIn: boolean
  canFinish: boolean
  cancelReason: string
  checkInReason: string
  finishReason: string
}

export type ReservationErrorKind =
  | 'invalid-credentials'
  | 'unauthorized'
  | 'restricted'
  | 'account-disabled'
  | 'not-found'
  | 'validation'
  | 'seat-conflict'
  | 'user-conflict'
  | 'quota-exceeded'
  | 'state-conflict'
  | 'unknown-conflict'
  | 'network'
  | 'server'
  | 'unknown'

const CHECK_IN_EARLY_MS = 10 * 60 * 1000
const CHECK_IN_LATE_MS = 15 * 60 * 1000
const SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000

export function parseInstant(value: string | null | undefined): number | null {
  if (typeof value !== 'string' || !value.trim()) return null
  const ms = Date.parse(value)
  return Number.isFinite(ms) ? ms : null
}

export function reservationRange(reservation: Pick<ReservationLike, 'start_time' | 'end_time'>): { startMs: number; endMs: number } | null {
  const startMs = parseInstant(reservation.start_time)
  const endMs = parseInstant(reservation.end_time)
  if (startMs === null || endMs === null || endMs <= startMs) return null
  return { startMs, endMs }
}

export function classifyReservation(reservation: ReservationLike, nowMs: number): ReservationView {
  const range = reservationRange(reservation)
  const base: ReservationView = {
    stage: 'invalid',
    statusLabel: '状态待核对',
    tone: 'invalid',
    current: reservation.status === 'BOOKED' || reservation.status === 'CHECKED_IN',
    canCancel: false,
    canCheckIn: false,
    canFinish: false,
    cancelReason: '当前状态暂不可取消',
    checkInReason: '当前状态暂不可签到',
    finishReason: '当前状态暂不可提前结束',
  }
  if (reservation.status === 'COMPLETED') {
    return { ...base, stage: 'completed', statusLabel: '已完成', tone: 'done', current: false }
  }
  if (reservation.status === 'CANCELLED') {
    return { ...base, stage: 'cancelled', statusLabel: '已取消', tone: 'cancelled', current: false }
  }
  if (reservation.status === 'NO_SHOW') {
    return { ...base, stage: 'no-show', statusLabel: '已违约', tone: 'noshow', current: false }
  }
  if (!range) return base

  if (reservation.status === 'BOOKED') {
    if (nowMs < range.startMs - CHECK_IN_EARLY_MS) {
      return {
        ...base,
        stage: 'booked-waiting',
        statusLabel: '待签到',
        tone: 'booked',
        canCancel: true,
        checkInReason: '还未到开放签到时间',
      }
    }
    if (nowMs < range.startMs) {
      return {
        ...base,
        stage: 'booked-checkin',
        statusLabel: '待签到',
        tone: 'booked',
        canCancel: true,
        canCheckIn: true,
        finishReason: '预约尚未开始，暂不能提前结束',
      }
    }
    if (nowMs < range.startMs + CHECK_IN_LATE_MS) {
      return {
        ...base,
        stage: 'booked-checkin-only',
        statusLabel: '可签到',
        tone: 'booked',
        canCheckIn: true,
        cancelReason: '预约已开始，不能取消',
        finishReason: '预约尚未签到，暂不能提前结束',
      }
    }
    return {
      ...base,
      stage: 'booked-overdue',
      statusLabel: '状态确认中',
      tone: 'invalid',
      cancelReason: '签到时间已截止，请重新读取最新状态',
      checkInReason: '签到时间已截止，请重新读取最新状态',
    }
  }

  if (reservation.status === 'CHECKED_IN') {
    if (nowMs < range.startMs) {
      return {
        ...base,
        stage: 'checked-in-early',
        statusLabel: '已签到',
        tone: 'checked',
        finishReason: '计划开始后才能结束学习',
        cancelReason: '已签到，不能取消',
      }
    }
    if (nowMs < range.endMs) {
      return {
        ...base,
        stage: 'studying',
        statusLabel: '学习中',
        tone: 'checked',
        canFinish: true,
        cancelReason: '已签到，不能取消',
      }
    }
    return {
      ...base,
      stage: 'checked-in-pending',
      statusLabel: '待结算',
      tone: 'invalid',
      finishReason: '计划时段已结束，等待服务端结算',
      cancelReason: '计划时段已结束，不能取消',
    }
  }

  return { ...base, current: false }
}

export function isTerminalStatus(status: string): boolean {
  return status === 'COMPLETED' || status === 'CANCELLED' || status === 'NO_SHOW'
}

function sortStartValue(reservation: ReservationLike): number {
  return parseInstant(reservation.start_time) ?? Number.NEGATIVE_INFINITY
}

export function sortCurrentReservations<T extends ReservationLike>(items: T[]): T[] {
  return [...items]
    .filter((item) => item.status === 'BOOKED' || item.status === 'CHECKED_IN')
    .sort((a, b) => {
      const diff = sortStartValue(a) - sortStartValue(b)
      return diff !== 0 ? diff : a.id - b.id
    })
}

export function sortHistoryReservations<T extends ReservationLike>(items: T[]): T[] {
  return [...items]
    .filter((item) => isTerminalStatus(item.status))
    .sort((a, b) => {
      const aStart = parseInstant(a.start_time)
      const bStart = parseInstant(b.start_time)
      if (aStart !== null && bStart !== null && aStart !== bStart) return bStart - aStart
      if (aStart === null && bStart !== null) return 1
      if (aStart !== null && bStart === null) return -1
      return b.id - a.id
    })
}

export function studyMinutes(reservation: ReservationLike): number | null {
  if (reservation.status !== 'COMPLETED') return null
  return boundedStudyMinutes(reservation, reservation.check_out_time)
}

export function currentStudyMinutes(reservation: ReservationLike, nowMs: number): number | null {
  if (reservation.status === 'COMPLETED') return studyMinutes(reservation)
  if (reservation.status !== 'CHECKED_IN') return null
  return boundedStudyMinutes(reservation, new Date(nowMs).toISOString())
}

function boundedStudyMinutes(reservation: ReservationLike, finishTime: string | null): number | null {
  const range = reservationRange(reservation)
  const checkInMs = parseInstant(reservation.check_in_time)
  const checkOutMs = parseInstant(finishTime)
  if (!range || checkInMs === null || checkOutMs === null) return null
  const effectiveStart = Math.max(checkInMs, range.startMs)
  const effectiveEnd = Math.min(checkOutMs, range.endMs)
  if (effectiveEnd <= effectiveStart) return 0
  return Math.floor((effectiveEnd - effectiveStart) / 60000)
}

export function formatStudyMinutes(minutes: number | null): string {
  if (minutes === null) return '学习时长待核对'
  if (minutes < 60) return `${minutes} 分钟`
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return rest === 0 ? `${hours} 小时` : `${hours} 小时 ${rest} 分钟`
}

export interface ShanghaiDateTime {
  date: string
  time: string
  monthDay: string
  weekday: string
  display: string
}

export function shanghaiDateTime(instant: string | null | undefined): ShanghaiDateTime | null {
  const ms = parseInstant(instant)
  if (ms === null) return null
  const shifted = new Date(ms + SHANGHAI_OFFSET_MS)
  const year = shifted.getUTCFullYear()
  const month = String(shifted.getUTCMonth() + 1).padStart(2, '0')
  const day = String(shifted.getUTCDate()).padStart(2, '0')
  const hour = String(shifted.getUTCHours()).padStart(2, '0')
  const minute = String(shifted.getUTCMinutes()).padStart(2, '0')
  const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][shifted.getUTCDay()]
  const monthDay = `${month}/${day}`
  return {
    date: `${year}-${month}-${day}`,
    time: `${hour}:${minute}`,
    monthDay,
    weekday,
    display: `${monthDay} ${weekday} ${hour}:${minute}`,
  }
}

export function formatReservationDate(iso: string): string {
  const parts = shanghaiDateTime(iso)
  return parts ? `${parts.monthDay} ${parts.weekday}` : '时间待核对'
}

export function formatReservationTimeRange(start: string, end: string): string {
  const startParts = shanghaiDateTime(start)
  const endParts = shanghaiDateTime(end)
  if (!startParts || !endParts) return '时间待核对'
  return `${startParts.time} – ${endParts.time}`
}

export function formatReservationDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const parts = shanghaiDateTime(iso)
  return parts ? parts.display : '时间待核对'
}

export function extractTimeSelection(reservation: Pick<ReservationLike, 'start_time' | 'end_time'>): {
  date: string
  start: string
  end: string
} | null {
  const startParts = shanghaiDateTime(reservation.start_time)
  const endParts = shanghaiDateTime(reservation.end_time)
  if (!startParts || !endParts || startParts.date !== endParts.date) return null
  return { date: startParts.date, start: startParts.time, end: endParts.time }
}

export function checkInWindow(startISO: string): { from: string; to: string } | null {  const start = shanghaiDateTime(startISO)
  if (!start) return null
  const startMs = parseInstant(startISO)
  if (startMs === null) return null
  const from = shanghaiDateTime(new Date(startMs - CHECK_IN_EARLY_MS).toISOString())
  const to = shanghaiDateTime(new Date(startMs + CHECK_IN_LATE_MS).toISOString())
  if (!from || !to) return null
  return { from: from.time, to: to.time }
}

export function classifyReservationError(status: number, code: string): ReservationErrorKind {
  if (status === 401) {
    return code === 'INVALID_CREDENTIALS' ? 'invalid-credentials' : 'unauthorized'
  }
  if (status === 403) {
    if (code === 'ACCOUNT_RESTRICTED') return 'restricted'
    if (code === 'ACCOUNT_DISABLED') return 'account-disabled'
    return 'restricted'
  }
  if (status === 404) return 'not-found'
  if (status === 422) return 'validation'
  if (status === 409) {
    if (code === 'SEAT_TIME_CONFLICT') return 'seat-conflict'
    if (code === 'USER_TIME_CONFLICT') return 'user-conflict'
    if (code === 'DAILY_QUOTA_EXCEEDED') return 'quota-exceeded'
    if (code === 'RESERVATION_STATE_CONFLICT') return 'state-conflict'
    return 'unknown-conflict'
  }
  if (status === 0) return 'network'
  if (status >= 500) return 'server'
  return 'unknown'
}

export function isDefiniteRejection(status: number): boolean {
  return status >= 400 && status < 500
}

export function errorStatus(error: unknown): number {
  if (typeof error === 'object' && error !== null && 'status' in error) {
    const value = Number((error as { status?: unknown }).status)
    return Number.isFinite(value) ? value : 0
  }
  return 0
}

export function errorCode(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'code' in error) {
    const value = (error as { code?: unknown }).code
    return typeof value === 'string' ? value : ''
  }
  return ''
}

export function isReservationLike(value: unknown): value is ReservationLike {
  if (typeof value !== 'object' || value === null) return false
  const item = value as Record<string, unknown>
  return typeof item.id === 'number' && Number.isInteger(item.id) && item.id > 0
    && typeof item.seat_id === 'number' && Number.isInteger(item.seat_id) && item.seat_id > 0
    && typeof item.start_time === 'string'
    && typeof item.end_time === 'string'
    && typeof item.status === 'string'
    && typeof item.created_at === 'string'
    && typeof item.updated_at === 'string'
}

export interface ReservationTimelineStep {
  label: string
  time: string
  hint: string
  state: 'done' | 'current' | 'upcoming' | 'alert'
}

export function buildReservationTimeline(reservation: ReservationLike, nowMs: number): ReservationTimelineStep[] {
  const view = classifyReservation(reservation, nowMs)
  const startParts = shanghaiDateTime(reservation.start_time)
  const endParts = shanghaiDateTime(reservation.end_time)
  const checkedIn = shanghaiDateTime(reservation.check_in_time)?.time ?? '—'
  const endTime = endParts?.time ?? '—'
  if (view.stage === 'booked-waiting' || view.stage === 'booked-checkin'
    || view.stage === 'booked-checkin-only' || view.stage === 'booked-overdue') {
    const window = checkInWindow(reservation.start_time)
    const openState: ReservationTimelineStep['state'] = view.stage === 'booked-waiting' ? 'upcoming' : 'done'
    const deadlineState: ReservationTimelineStep['state'] = view.stage === 'booked-waiting'
      ? 'upcoming'
      : view.stage === 'booked-overdue'
        ? 'alert'
        : 'current'
    return [
      { label: '开放签到', time: window?.from ?? '—', hint: '提前 10 分钟', state: openState },
      {
        label: view.stage === 'booked-overdue' ? '签到截止已过' : '签到截止',
        time: window?.to ?? '—',
        hint: view.stage === 'booked-overdue' ? '请刷新最新状态' : '须在此前签到',
        state: deadlineState,
      },
      { label: '计划结束', time: endTime, hint: '到期自动结算', state: 'upcoming' },
    ]
  }
  if (view.stage === 'checked-in-early' || view.stage === 'studying' || view.stage === 'checked-in-pending') {
    const startState: ReservationTimelineStep['state'] = view.stage === 'checked-in-early'
      ? 'upcoming'
      : 'current'
    const endState: ReservationTimelineStep['state'] = view.stage === 'checked-in-pending' ? 'alert' : 'upcoming'
    return [
      { label: '已签到', time: checkedIn, hint: '已记录到场', state: 'done' },
      {
        label: '开始计时',
        time: startParts?.time ?? '—',
        hint: view.stage === 'studying' ? '正在计时' : '从计划开始计时',
        state: startState,
      },
      {
        label: view.stage === 'checked-in-pending' ? '计划结束 · 待结算' : '计划结束',
        time: endTime,
        hint: view.stage === 'checked-in-pending' ? '请刷新最新状态' : '到期自动结算',
        state: endState,
      },
    ]
  }
  return []
}

export type SeatStatus = 'ACTIVE' | 'MAINTENANCE' | 'DISABLED'
export type SeatVisualState = 'available' | 'selected' | 'unavailable' | 'maintenance' | 'disabled' | 'mine' | 'filtered' | 'busy'

export interface SeatRecord {
  id: number
  seat_number: string
  status: SeatStatus
  available: boolean
  has_power: boolean
  is_window: boolean
  is_quiet: boolean
}

export interface SeatFacilityFilters {
  power: boolean
  window: boolean
  quiet: boolean
}

export interface OwnReservationLike {
  seat_id: number
  start_time: string
  end_time: string
  status: string
}

export interface SeatClassification {
  state: SeatVisualState
  selectable: boolean
  matchesFilters: boolean
  label: string
}

const STATE_LABELS: Record<SeatVisualState, string> = {
  available: '可选',
  selected: '已选',
  unavailable: '当前不可选',
  maintenance: '维修',
  disabled: '停用',
  mine: '本人预约',
  filtered: '不符筛选',
  busy: '有效预约',
}

export function seatStateLabel(state: SeatVisualState): string {
  return STATE_LABELS[state]
}

export function seatMatchesFilters(seat: Pick<SeatRecord, 'has_power' | 'is_window' | 'is_quiet'>, filters: SeatFacilityFilters): boolean {
  if (filters.power && !seat.has_power) return false
  if (filters.window && !seat.is_window) return false
  if (filters.quiet && !seat.is_quiet) return false
  return true
}

export function seatFacilityLabels(seat: Pick<SeatRecord, 'has_power' | 'is_window' | 'is_quiet'>): string[] {
  const labels: string[] = []
  if (seat.has_power) labels.push('电源')
  if (seat.is_window) labels.push('靠窗')
  if (seat.is_quiet) labels.push('安静')
  return labels
}

export function findOwnReservedSeats(
  reservations: OwnReservationLike[],
  seats: Pick<SeatRecord, 'id'>[],
  startISO: string,
  endISO: string,
): Set<number> {
  const startMs = Date.parse(startISO)
  const endMs = Date.parse(endISO)
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || startMs >= endMs) return new Set()
  const seatIds = new Set(seats.map((seat) => seat.id))
  const reserved = new Set<number>()
  for (const reservation of reservations) {
    if (reservation.status !== 'BOOKED' && reservation.status !== 'CHECKED_IN') continue
    if (!seatIds.has(reservation.seat_id)) continue
    const reservationStart = Date.parse(reservation.start_time)
    const reservationEnd = Date.parse(reservation.end_time)
    if (!Number.isFinite(reservationStart) || !Number.isFinite(reservationEnd)) continue
    if (reservationStart < endMs && reservationEnd > startMs) reserved.add(reservation.seat_id)
  }
  return reserved
}

export function classifySeat(
  seat: SeatRecord,
  filters: SeatFacilityFilters,
  selectedId: number | null,
  ownSeatIds: ReadonlySet<number>,
): SeatClassification {
  if (seat.status === 'MAINTENANCE') {
    return { state: 'maintenance', selectable: false, matchesFilters: seatMatchesFilters(seat, filters), label: STATE_LABELS.maintenance }
  }
  if (seat.status === 'DISABLED') {
    return { state: 'disabled', selectable: false, matchesFilters: seatMatchesFilters(seat, filters), label: STATE_LABELS.disabled }
  }
  if (ownSeatIds.has(seat.id)) {
    return { state: 'mine', selectable: false, matchesFilters: seatMatchesFilters(seat, filters), label: STATE_LABELS.mine }
  }
  const matches = seatMatchesFilters(seat, filters)
  if (!matches) {
    return { state: 'filtered', selectable: false, matchesFilters: false, label: STATE_LABELS.filtered }
  }
  if (seat.available) {
    if (selectedId === seat.id) {
      return { state: 'selected', selectable: true, matchesFilters: true, label: STATE_LABELS.selected }
    }
    return { state: 'available', selectable: true, matchesFilters: true, label: STATE_LABELS.available }
  }
  return { state: 'unavailable', selectable: false, matchesFilters: true, label: STATE_LABELS.unavailable }
}

export function isSeatSelectable(
  seat: SeatRecord,
  filters: SeatFacilityFilters,
  ownSeatIds: ReadonlySet<number>,
): boolean {
  return seat.status === 'ACTIVE' && seat.available && seatMatchesFilters(seat, filters) && !ownSeatIds.has(seat.id)
}

export function countAvailableSeats(
  seats: SeatRecord[],
  filters: SeatFacilityFilters,
  ownSeatIds: ReadonlySet<number> = new Set<number>(),
): number {
  return seats.filter((seat) => isSeatSelectable(seat, filters, ownSeatIds)).length
}

export function resolveSelectionAfterChange(
  currentId: number | null,
  nextSeats: SeatRecord[],
  nextFilters: SeatFacilityFilters,
  ownSeatIds: ReadonlySet<number>,
  timeChanged: boolean,
): number | null {
  if (timeChanged || currentId === null) return null
  const current = nextSeats.find((seat) => seat.id === currentId)
  if (!current || !isSeatSelectable(current, nextFilters, ownSeatIds)) return null
  return currentId
}

export function toggleSeatSelection(
  currentId: number | null,
  seatId: number,
  seats: SeatRecord[],
  filters: SeatFacilityFilters,
  ownSeatIds: ReadonlySet<number>,
): number | null {
  if (currentId === seatId) return null
  const seat = seats.find((item) => item.id === seatId)
  if (!seat || !isSeatSelectable(seat, filters, ownSeatIds)) return currentId
  return seatId
}

export function seatAriaLabel(seat: SeatRecord, classification: SeatClassification): string {
  const facilities = seatFacilityLabels(seat)
  const facilityText = facilities.length ? `，${facilities.join('、')}` : ''
  return `座位 ${seat.seat_number}，${classification.label}${facilityText}`
}

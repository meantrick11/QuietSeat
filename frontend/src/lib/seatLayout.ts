export interface SeatLayoutInput {
  id: number
  seat_number: string
  position_x: number
  position_y: number
  rotation: number
}

export interface SeatLayoutMetrics {
  padX: number
  padY: number
  seatWidth: number
  seatHeight: number
  gapX: number
  gapY: number
  aisleExtra: number
}

export const DESKTOP_LAYOUT_METRICS: SeatLayoutMetrics = {
  padX: 36,
  padY: 34,
  seatWidth: 72,
  seatHeight: 40,
  gapX: 14,
  gapY: 24,
  aisleExtra: 44,
}

export const COMPACT_LAYOUT_METRICS: SeatLayoutMetrics = {
  padX: 12,
  padY: 14,
  seatWidth: 36,
  seatHeight: 30,
  gapX: 4,
  gapY: 11,
  aisleExtra: 8,
}

export type SeatRotation = 0 | 90 | 180 | 270
export type ChairDirection = 'bottom' | 'left' | 'top' | 'right'

export interface SeatGeometry {
  id: number
  seatNumber: string
  col: number
  row: number
  x: number
  y: number
  width: number
  height: number
  centerX: number
  centerY: number
  rotation: SeatRotation
  chairX: number
  chairY: number
  chairWidth: number
  chairHeight: number
  chairDirection: ChairDirection
}

export interface SeatMapLayout {
  columns: number
  rows: number
  minX: number
  maxX: number
  minY: number
  maxY: number
  width: number
  height: number
  metrics: SeatLayoutMetrics
  aisleAfterCol: number | null
  seats: SeatGeometry[]
}

export function normalizeRotation(value: number): SeatRotation {
  return value === 90 || value === 180 || value === 270 ? value : 0
}

export function chairDirection(rotation: number): ChairDirection {
  const normalized = normalizeRotation(rotation)
  if (normalized === 90) return 'left'
  if (normalized === 180) return 'top'
  if (normalized === 270) return 'right'
  return 'bottom'
}

export function rotatePointAround(
  centerX: number,
  centerY: number,
  angle: number,
  offsetX: number,
  offsetY: number,
): { x: number; y: number } {
  const radians = (angle * Math.PI) / 180
  const cos = Math.cos(radians)
  const sin = Math.sin(radians)
  return {
    x: centerX + offsetX * cos - offsetY * sin,
    y: centerY + offsetX * sin + offsetY * cos,
  }
}

export function buildSeatLayout(
  seats: SeatLayoutInput[],
  metrics: SeatLayoutMetrics = DESKTOP_LAYOUT_METRICS,
): SeatMapLayout {
  if (!seats.length) {
    return {
      columns: 0,
      rows: 0,
      minX: 0,
      maxX: 0,
      minY: 0,
      maxY: 0,
      width: 0,
      height: 0,
      metrics,
      aisleAfterCol: null,
      seats: [],
    }
  }
  const xs = seats.map((seat) => seat.position_x)
  const ys = seats.map((seat) => seat.position_y)
  const minX = Math.min(...xs)
  const maxX = Math.max(...xs)
  const minY = Math.min(...ys)
  const maxY = Math.max(...ys)
  const columns = maxX - minX + 1
  const rows = maxY - minY + 1
  const aisleAfterCol = columns >= 6 ? Math.floor(columns / 2) - 1 : null
  const aisleTotal = aisleAfterCol === null ? 0 : metrics.aisleExtra
  const width = metrics.padX * 2 + columns * metrics.seatWidth
    + Math.max(0, columns - 1) * metrics.gapX + aisleTotal
  const height = metrics.padY * 2 + rows * metrics.seatHeight
    + Math.max(0, rows - 1) * metrics.gapY
  const chairWidth = Math.round(metrics.seatWidth * 0.46)
  const chairHeight = metrics.seatWidth >= 60 ? 4 : 3
  const chairGap = metrics.seatWidth >= 60 ? 6 : 4
  const geometry = seats.map((seat) => {
    const col = seat.position_x - minX
    const row = seat.position_y - minY
    const shift = aisleAfterCol !== null && col > aisleAfterCol ? metrics.aisleExtra : 0
    const x = metrics.padX + col * (metrics.seatWidth + metrics.gapX) + shift
    const y = metrics.padY + row * (metrics.seatHeight + metrics.gapY)
    const centerX = x + metrics.seatWidth / 2
    const centerY = y + metrics.seatHeight / 2
    const rotation = normalizeRotation(seat.rotation)
    return {
      id: seat.id,
      seatNumber: seat.seat_number,
      col,
      row,
      x,
      y,
      width: metrics.seatWidth,
      height: metrics.seatHeight,
      centerX,
      centerY,
      rotation,
      chairX: centerX - chairWidth / 2,
      chairY: y + metrics.seatHeight + chairGap,
      chairWidth,
      chairHeight,
      chairDirection: chairDirection(rotation),
    }
  })
  return {
    columns,
    rows,
    minX,
    maxX,
    minY,
    maxY,
    width,
    height,
    metrics,
    aisleAfterCol,
    seats: geometry,
  }
}

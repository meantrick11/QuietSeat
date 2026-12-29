export interface NavSeat {
  id: number
  x: number
  y: number
  row: number
  col: number
  selectable: boolean
}

export type NavDirection = 'left' | 'right' | 'up' | 'down'

export function firstSelectableSeat(seats: NavSeat[]): number | null {
  const ordered = [...seats].sort((a, b) => a.row - b.row || a.col - b.col || a.id - b.id)
  return ordered.find((seat) => seat.selectable)?.id ?? null
}

export function findNextSeat(seats: NavSeat[], currentId: number | null, direction: NavDirection): number | null {
  if (currentId === null) return null
  const current = seats.find((seat) => seat.id === currentId)
  if (!current) return null
  const selectable = seats.filter((seat) => seat.selectable && seat.id !== current.id)
  if (!selectable.length) return null

  if (direction === 'left' || direction === 'right') {
    const delta = direction === 'right' ? 1 : -1
    const sameRow = selectable
      .filter((seat) => seat.row === current.row && delta * (seat.x - current.x) > 0)
      .sort((a, b) => delta * (a.x - b.x))
    if (sameRow.length) return sameRow[0].id
    const otherRows = selectable.filter((seat) => delta * (seat.row - current.row) > 0)
    if (!otherRows.length) return null
    const nearestRow = otherRows.reduce((best, seat) => (
      Math.abs(seat.row - current.row) < Math.abs(best - current.row) ? seat.row : best
    ), otherRows[0].row)
    const targetRow = otherRows.filter((seat) => seat.row === nearestRow)
    if (direction === 'right') {
      targetRow.sort((a, b) => a.x - b.x || a.id - b.id)
      return targetRow[0].id
    }
    targetRow.sort((a, b) => b.x - a.x || a.id - b.id)
    return targetRow[0].id
  }

  const delta = direction === 'down' ? 1 : -1
  const sameColumn = selectable
    .filter((seat) => seat.col === current.col && delta * (seat.row - current.row) > 0)
    .sort((a, b) => delta * (a.row - b.row))
  if (sameColumn.length) return sameColumn[0].id
  const otherRows = selectable.filter((seat) => delta * (seat.row - current.row) > 0)
  if (!otherRows.length) return null
  const nearestRow = otherRows.reduce((best, seat) => (
    Math.abs(seat.row - current.row) < Math.abs(best - current.row) ? seat.row : best
  ), otherRows[0].row)
  const targetRow = otherRows.filter((seat) => seat.row === nearestRow)
  targetRow.sort((a, b) => Math.abs(a.col - current.col) - Math.abs(b.col - current.col) || b.col - a.col)
  return targetRow[0].id
}

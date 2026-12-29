import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  COMPACT_LAYOUT_METRICS,
  DESKTOP_LAYOUT_METRICS,
  buildSeatLayout,
  chairDirection,
  normalizeRotation,
  rotatePointAround,
  type SeatLayoutInput,
} from '../src/lib/seatLayout.ts'

function roomSeats(count: number): SeatLayoutInput[] {
  return Array.from({ length: count }, (_, index) => ({
    id: index + 1,
    seat_number: `A${String(index + 1).padStart(2, '0')}`,
    position_x: index % 8,
    position_y: Math.floor(index / 8),
    rotation: 0,
  }))
}

describe('座位布局计算', () => {
  it('按五间真实规模动态计算行列与边界', () => {
    const specs = [
      [48, 6, 0],
      [44, 6, 4],
      [44, 6, 4],
      [40, 5, 0],
      [40, 5, 0],
    ]
    for (const [count, rows, lastRowCount] of specs) {
      const layout = buildSeatLayout(roomSeats(count))
      assert.equal(layout.columns, 8)
      assert.equal(layout.rows, rows)
      assert.equal(layout.seats.length, count)
      assert.equal(layout.minX, 0)
      assert.equal(layout.maxX, 7)
      assert.equal(layout.minY, 0)
      assert.equal(layout.maxY, rows - 1)
      const expectedWidth = DESKTOP_LAYOUT_METRICS.padX * 2 + 8 * DESKTOP_LAYOUT_METRICS.seatWidth
        + 7 * DESKTOP_LAYOUT_METRICS.gapX + DESKTOP_LAYOUT_METRICS.aisleExtra
      const expectedHeight = DESKTOP_LAYOUT_METRICS.padY * 2 + rows * DESKTOP_LAYOUT_METRICS.seatHeight
        + (rows - 1) * DESKTOP_LAYOUT_METRICS.gapY
      assert.equal(layout.width, expectedWidth)
      assert.equal(layout.height, expectedHeight)
      for (const seat of layout.seats) {
        assert.ok(seat.x >= 0 && seat.x + seat.width <= layout.width)
        assert.ok(seat.y >= 0 && seat.chairY + seat.chairHeight <= layout.height)
      }
      if (lastRowCount > 0) {
        const lastRow = layout.seats.filter((seat) => seat.row === rows - 1)
        assert.equal(lastRow.length, lastRowCount)
      }
    }
  })

  it('中轴过道由列数推导且不改变坐标顺序，筛选前后布局一致', () => {
    const seats = roomSeats(48)
    const layout = buildSeatLayout(seats)
    assert.equal(layout.aisleAfterCol, 3)
    const col3 = layout.seats.find((seat) => seat.col === 3)
    const col4 = layout.seats.find((seat) => seat.col === 4)
    assert.ok(col3 && col4)
    assert.equal(col4.x - (col3.x + col3.width), DESKTOP_LAYOUT_METRICS.gapX + DESKTOP_LAYOUT_METRICS.aisleExtra)
    const small = buildSeatLayout(seats.filter((seat) => seat.position_x < 4))
    assert.equal(small.aisleAfterCol, null)
    const compact = buildSeatLayout(seats, COMPACT_LAYOUT_METRICS)
    assert.deepEqual(compact.seats.map((seat) => seat.seatNumber), layout.seats.map((seat) => seat.seatNumber))
    assert.ok(compact.width < layout.width)
    const filteredInput = seats.filter((seat) => seat.id % 2 === 0)
    const sameGeometry = buildSeatLayout(seats).seats.filter((seat) => filteredInput.some((item) => item.id === seat.id))
    const filteredGeometry = buildSeatLayout(filteredInput)
    assert.notDeepEqual(filteredGeometry.width, layout.width)
    for (const seat of sameGeometry) {
      const match = layout.seats.find((item) => item.id === seat.id)
      assert.deepEqual(match, seat)
    }
  })

  it('支持非零最小坐标与稀疏排布并按完整边界计算', () => {
    const layout = buildSeatLayout([
      { id: 1, seat_number: 'B01', position_x: 5, position_y: 10, rotation: 0 },
      { id: 2, seat_number: 'B02', position_x: 7, position_y: 12, rotation: 0 },
    ])
    assert.equal(layout.columns, 3)
    assert.equal(layout.rows, 3)
    assert.equal(layout.minX, 5)
    assert.equal(layout.maxX, 7)
    assert.equal(layout.minY, 10)
    assert.equal(layout.maxY, 12)
    const first = layout.seats.find((seat) => seat.id === 1)
    const second = layout.seats.find((seat) => seat.id === 2)
    assert.ok(first && second)
    assert.equal(first.col, 0)
    assert.equal(first.row, 0)
    assert.equal(second.col, 2)
    assert.equal(second.row, 2)
  })

  it('旋转归一化与四向桌椅方向明确', () => {
    assert.equal(normalizeRotation(0), 0)
    assert.equal(normalizeRotation(90), 90)
    assert.equal(normalizeRotation(180), 180)
    assert.equal(normalizeRotation(270), 270)
    assert.equal(normalizeRotation(45), 0)
    assert.equal(normalizeRotation(-90), 0)
    assert.equal(chairDirection(0), 'bottom')
    assert.equal(chairDirection(90), 'left')
    assert.equal(chairDirection(180), 'top')
    assert.equal(chairDirection(270), 'right')
    const rotated90 = rotatePointAround(100, 100, 90, 0, 20)
    assert.ok(Math.abs(rotated90.x - 80) < 1e-9)
    assert.ok(Math.abs(rotated90.y - 100) < 1e-9)
    const rotated180 = rotatePointAround(100, 100, 180, 0, 20)
    assert.ok(Math.abs(rotated180.x - 100) < 1e-9)
    assert.ok(Math.abs(rotated180.y - 80) < 1e-9)
    const layout = buildSeatLayout([
      { id: 1, seat_number: 'R01', position_x: 0, position_y: 0, rotation: 90 },
      { id: 2, seat_number: 'R02', position_x: 1, position_y: 0, rotation: 270 },
    ])
    assert.equal(layout.seats[0].rotation, 90)
    assert.equal(layout.seats[0].chairDirection, 'left')
    assert.equal(layout.seats[1].chairDirection, 'right')
  })

  it('空布局返回零边界', () => {
    const layout = buildSeatLayout([])
    assert.equal(layout.seats.length, 0)
    assert.equal(layout.width, 0)
    assert.equal(layout.columns, 0)
  })
})

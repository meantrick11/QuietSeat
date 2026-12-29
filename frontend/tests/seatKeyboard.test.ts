import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { findNextSeat, firstSelectableSeat, type NavSeat } from '../src/lib/keyboardNav.ts'

function grid(): NavSeat[] {
  const seats: NavSeat[] = []
  for (let row = 0; row < 2; row += 1) {
    for (let col = 0; col < 4; col += 1) {
      const id = row * 4 + col + 1
      seats.push({ id, col, row, x: col * 80, y: row * 60, selectable: ![2, 6].includes(id) })
    }
  }
  return seats
}

describe('键盘方向导航', () => {
  it('首个可聚焦座位按行列顺序选取', () => {
    const seats = grid()
    assert.equal(firstSelectableSeat(seats), 1)
    assert.equal(firstSelectableSeat(seats.filter((seat) => seat.id !== 1)), 3)
    assert.equal(firstSelectableSeat(seats.map((seat) => ({ ...seat, selectable: false }))), null)
  })

  it('左右方向跳过不可选并跨行切换，边界停留', () => {
    const seats = grid()
    assert.equal(findNextSeat(seats, 1, 'right'), 3)
    assert.equal(findNextSeat(seats, 3, 'left'), 1)
    assert.equal(findNextSeat(seats, 4, 'right'), 5)
    assert.equal(findNextSeat(seats, 5, 'left'), 4)
    assert.equal(findNextSeat(seats, 8, 'right'), null)
    assert.equal(findNextSeat(seats, 1, 'left'), null)
  })

  it('上下方向优先同列并跳过不可选，缺列时选最近列', () => {
    const seats = grid()
    assert.equal(findNextSeat(seats, 1, 'down'), 5)
    assert.equal(findNextSeat(seats, 3, 'down'), 7)
    assert.equal(findNextSeat(seats, 5, 'up'), 1)
    assert.equal(findNextSeat(seats, 1, 'up'), null)
    const sparse = seats.map((seat) => (seat.id === 5 ? { ...seat, selectable: false } : seat))
    assert.equal(findNextSeat(sparse, 1, 'down'), 7)
    assert.equal(findNextSeat(seats, null, 'right'), null)
    assert.equal(findNextSeat(seats, 999, 'right'), null)
  })
})

import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  buildCatalogFromRooms,
  fallbackSeatLabel,
  loadReservationCatalog,
  resolveReservationDisplay,
  type CatalogDeps,
} from '../src/lib/reservationCatalog.ts'

describe('共享展示索引与降级映射', () => {
  it('按房间去重请求并只缓存展示字段，映射成功返回真实房间座号与设施', async () => {
    const calls = { rooms: 0, detail: [] as number[], seats: [] as number[] }
    const deps: CatalogDeps = {
      fetchRooms: async () => {
        calls.rooms += 1
        return {
          items: [
            { id: 3, name: '静思自习室', building: '明德楼', floor: 2 },
            { id: 3, name: '静思自习室', building: '明德楼', floor: 2 },
            { id: 4, name: '求知自习室', building: '博学楼', floor: 3 },
          ],
          total: 2,
        }
      },
      fetchRoomDetail: async (roomId) => {
        calls.detail.push(roomId)
        return roomId === 3
          ? { id: 3, name: '静思自习室', building: '明德楼', floor: 2 }
          : { id: 4, name: '求知自习室', building: '博学楼', floor: 3 }
      },
      fetchRoomSeats: async (roomId) => {
        calls.seats.push(roomId)
        return roomId === 3
          ? {
            items: [{ id: 18, seat_number: 'A18', has_power: true, is_window: false, is_quiet: true }],
            total: 1,
          }
          : {
            items: [{ id: 48, seat_number: 'B08', has_power: false, is_window: true, is_quiet: false }],
            total: 1,
          }
      },
    }
    const catalog = await loadReservationCatalog(deps)
    assert.equal(calls.rooms, 1)
    assert.deepEqual(calls.detail.sort(), [3, 4])
    assert.deepEqual(calls.seats.sort(), [3, 4])
    const mapped = resolveReservationDisplay(101, 18, catalog)
    assert.equal(mapped.mapped, true)
    assert.equal(mapped.seatNumber, 'A18')
    assert.equal(mapped.roomName, '静思自习室')
    assert.equal(mapped.building, '明德楼')
    assert.equal(mapped.floor, 2)
    assert.deepEqual(mapped.facilities, ['电源', '安静'])
    assert.equal(mapped.fallbackLabel, null)
    assert.equal(mapped.roomId, 3)
  })

  it('冷启动房间或座位读取失败、缺失座位时降级为固定占位不伪造名称', async () => {
    const deps: CatalogDeps = {
      fetchRooms: async () => ({
        items: [
          { id: 3, name: '静思自习室', building: '明德楼', floor: 2 },
          { id: 4, name: '求知自习室', building: '博学楼', floor: 3 },
        ],
        total: 2,
      }),
      fetchRoomDetail: async (roomId) => {
        if (roomId === 4) throw new Error('detail failed')
        return { id: 3, name: '静思自习室', building: '明德楼', floor: 2 }
      },
      fetchRoomSeats: async (roomId) => {
        if (roomId === 3) throw new Error('seats failed')
        return { items: [{ id: 48, seat_number: 'B08', has_power: false, is_window: true, is_quiet: false }], total: 1 }
      },
    }
    const catalog = await loadReservationCatalog(deps)
    assert.equal(catalog.size, 0)
    const missing = resolveReservationDisplay(88, 18, catalog)
    assert.equal(missing.mapped, false)
    assert.equal(missing.seatNumber, null)
    assert.equal(missing.roomName, null)
    assert.equal(missing.fallbackLabel, fallbackSeatLabel(88))
    assert.equal(missing.fallbackLabel, '座位信息暂不可用 · 预约 #88')
    assert.equal(missing.roomId, null)
  })

  it('构建目录时忽略重复座位并保持既有映射优先级', () => {
    const rooms = [{ id: 3, name: '静思自习室', building: '明德楼', floor: 2 }]
    const details = new Map([[3, rooms[0]]])
    const seats = new Map([[3, [
      { id: 18, seat_number: 'A18', has_power: true, is_window: false, is_quiet: false },
      { id: 18, seat_number: 'DUPLICATE', has_power: false, is_window: false, is_quiet: false },
    ]]])
    const catalog = buildCatalogFromRooms(rooms, details, seats)
    assert.equal(catalog.get(18)?.seatNumber, 'A18')
  })
})

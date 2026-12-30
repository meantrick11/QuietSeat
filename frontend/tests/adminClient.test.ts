import { describe, it, afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { ApiError, apiRequest, extractAdminErrorExtra, setUnauthorizedHandler } from '../src/api/client.ts'
import { fetchAllAdminRooms } from '../src/api/admin.ts'
import { IncompleteListError } from '../src/lib/dataFlow.ts'

const originalFetch = globalThis.fetch

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

afterEach(() => {
  globalThis.fetch = originalFetch
  setUnauthorizedHandler(() => {})
})

describe('管理错误响应真实 HTTP 解析', () => {
  it('解析 409 有效预约冲突的 conflict_count 与 conflicts 白名单字段', async () => {
    globalThis.fetch = async () => jsonResponse({
      code: 'ACTIVE_RESERVATION_CONFLICT',
      message: '座位存在有效预约，变更未保存。',
      conflict_count: 12,
      conflicts: [
        {
          reservation_id: 23018, seat_number: 'A18', status: 'BOOKED',
          start_time: '2026-12-30T14:00:00+08:00', end_time: '2026-12-30T16:00:00+08:00',
          extra_secret: 'should-drop',
        },
        { reservation_id: 'bad', seat_number: 'A19', status: 'BOOKED', start_time: 'x', end_time: 'y' },
      ],
      field: 'seats.status',
    }, 409)
    await assert.rejects(
      () => apiRequest('/api/admin/seats/18', { method: 'PATCH', body: '{}' }),
      (error: unknown) => {
        assert.ok(error instanceof ApiError)
        assert.equal(error.status, 409)
        assert.equal(error.code, 'ACTIVE_RESERVATION_CONFLICT')
        assert.equal(error.conflict_count, 12)
        assert.equal(error.conflicts?.length, 1)
        assert.deepEqual(error.conflicts?.[0], {
          reservation_id: 23018, seat_number: 'A18', status: 'BOOKED',
          start_time: '2026-12-30T14:00:00+08:00', end_time: '2026-12-30T16:00:00+08:00',
        })
        assert.equal('extra_secret' in (error.conflicts?.[0] ?? {}), false)
        assert.equal(error.field, 'seats.status')
        return true
      },
    )
  })

  it('解析 STALE_WRITE current 旧值差异并过滤未知字段与非法类型', async () => {
    globalThis.fetch = async () => jsonResponse({
      code: 'STALE_WRITE',
      message: '资源已被其他操作修改，请刷新后重试。',
      current: {
        status: 'MAINTENANCE', has_power: true, floor: 2, description: null,
        secret_token: 'drop-me', nested: { a: 1 }, updated_at: '2026-12-30T13:00:00+08:00',
      },
    }, 409)
    await assert.rejects(
      () => apiRequest('/api/admin/seats/18', { method: 'PATCH', body: '{}' }),
      (error: unknown) => {
        assert.ok(error instanceof ApiError)
        assert.equal(error.code, 'STALE_WRITE')
        assert.deepEqual(error.current, {
          status: 'MAINTENANCE', has_power: true, floor: 2, description: null,
          updated_at: '2026-12-30T13:00:00+08:00',
        })
        return true
      },
    )
  })

  it('解析重复资源 existing_id 与 field 以及 422 校验字段', async () => {
    const responses = [
      jsonResponse({
        code: 'DUPLICATE_RESOURCE', message: '相同楼宇、楼层已有同名空间。',
        existing_id: 7, field: 'building/floor/name',
      }, 409),
      jsonResponse({ code: 'VALIDATION_ERROR', message: '请求参数不符合要求', field: 'floor' }, 422),
    ]
    let index = 0
    globalThis.fetch = async () => responses[index++]
    await assert.rejects(
      () => apiRequest('/api/admin/rooms', { method: 'POST', body: '{}' }),
      (error: unknown) => error instanceof ApiError && error.existing_id === 7 && error.field === 'building/floor/name',
    )
    await assert.rejects(
      () => apiRequest('/api/admin/rooms', { method: 'POST', body: '{}' }),
      (error: unknown) => error instanceof ApiError && error.status === 422 && error.field === 'floor',
    )
  })

  it('非 JSON 错误体回退 HTTP 状态且非法 extra 类型被忽略', async () => {
    globalThis.fetch = async () => new Response('upstream failure', { status: 502 })
    await assert.rejects(
      () => apiRequest('/api/admin/rooms'),
      (error: unknown) => {
        assert.ok(error instanceof ApiError)
        assert.equal(error.code, 'HTTP_502')
        assert.equal(error.message, '请求失败（502）')
        assert.equal(error.conflict_count, undefined)
        return true
      },
    )
    assert.deepEqual(extractAdminErrorExtra({
      conflict_count: -1, conflicts: 'nope', current: [], existing_id: 0, field: '   ',
    }), {})
  })

  it('401 保留全局未授权处理且可抑制', async () => {
    let unauthorized = 0
    setUnauthorizedHandler(() => { unauthorized += 1 })
    globalThis.fetch = async () => jsonResponse({ code: 'UNAUTHENTICATED', message: '请先登录' }, 401)
    await assert.rejects(() => apiRequest('/api/admin/rooms'), ApiError)
    assert.equal(unauthorized, 1)
    await assert.rejects(
      () => apiRequest('/api/admin/rooms', { suppressUnauthorized: true }), ApiError,
    )
    assert.equal(unauthorized, 1)
  })
})

describe('工作台全量分页汇总一致性', () => {
  it('读取全部房间并拒绝重复 id、缺页与 total 漂移，错误带空间列表上下文', async () => {
    globalThis.fetch = async () => jsonResponse({
      items: [{ id: 1, name: 'A', building: 'B', floor: 1, description: null, status: 'ACTIVE', seat_count: 2, maintenance_count: 1 }],
      total: 2, page: 1, page_size: 100,
    }, 200)
    await assert.rejects(
      () => fetchAllAdminRooms(),
      (error: unknown) => error instanceof IncompleteListError && error.message.includes('空间列表读取不完整'),
    )
    const room = (id: number) => ({
      id, name: `R${id}`, building: 'B', floor: 1, description: null,
      status: 'ACTIVE', seat_count: 2, maintenance_count: 2,
    })
    const pageOf = (input: unknown) => Number(new URL(String(input), 'http://localhost').searchParams.get('page'))
    globalThis.fetch = async (input) => {
      const page = pageOf(input)
      return jsonResponse({
        items: page === 1
          ? Array.from({ length: 100 }, (_, i) => room(i + 1))
          : [room(1)],
        total: 101, page, page_size: 100,
      }, 200)
    }
    await assert.rejects(
      () => fetchAllAdminRooms(),
      (error: unknown) => error instanceof IncompleteListError && error.message.includes('重复记录'),
    )
    globalThis.fetch = async (input) => {
      const page = pageOf(input)
      return jsonResponse({
        items: page === 1
          ? Array.from({ length: 100 }, (_, i) => room(i + 1))
          : [room(101)],
        total: page === 1 ? 101 : 102, page, page_size: 100,
      }, 200)
    }
    await assert.rejects(
      () => fetchAllAdminRooms(),
      (error: unknown) => error instanceof IncompleteListError && error.message.includes('分页总数发生变化'),
    )
  })

  it('跨页读取成功并汇总 maintenance_count', async () => {
    let call = 0
    globalThis.fetch = async () => {
      call += 1
      const items = call === 1
        ? Array.from({ length: 100 }, (_, i) => ({
          id: i + 1, name: `R${i + 1}`, building: 'B', floor: 1, description: null,
          status: 'ACTIVE', seat_count: 10, maintenance_count: i === 0 ? 3 : 0,
        }))
        : [{ id: 101, name: 'R101', building: 'B', floor: 1, description: null, status: 'ACTIVE', seat_count: 10, maintenance_count: 2 }]
      return jsonResponse({ items, total: 101, page: call, page_size: 100 }, 200)
    }
    const result = await fetchAllAdminRooms()
    assert.equal(result.items.length, 101)
    assert.equal(result.items.reduce((sum, room) => sum + room.maintenance_count, 0), 5)
  })
})

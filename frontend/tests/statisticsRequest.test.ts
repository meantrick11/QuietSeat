import { describe, it, afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { ApiError, setUnauthorizedHandler } from '../src/api/client.ts'
import { fetchAllAdminRooms } from '../src/api/admin.ts'
import {
  fetchAdminDashboard,
  fetchAdminHeatmap,
  fetchStudentStatistics,
} from '../src/api/statistics.ts'
import {
  StatisticsAuxiliaryRequestController,
  StatisticsRequestController,
  type StatisticsState,
} from '../src/lib/statisticsRequest.ts'
import type { FrozenStatisticsContext } from '../src/lib/statistics.ts'

const originalFetch = globalThis.fetch

function jsonResponse(body: unknown, status: number): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

function context(accountKey: string, from = '2026-12-30', to = '2026-12-30', role: 'STUDENT' | 'ADMIN' = 'STUDENT'): FrozenStatisticsContext {
  return { role, accountKey, from, to, room_id: null, timezone: 'Asia/Shanghai' }
}

afterEach(() => {
  globalThis.fetch = originalFetch
  setUnauthorizedHandler(() => {})
})

describe('统计 API 客户端复用 suppressUnauthorized', () => {
  it('统计请求 401 不触发全局 unauthorizedHandler，仍抛出 ApiError', async () => {
    let unauthorized = 0
    setUnauthorizedHandler(() => { unauthorized += 1 })
    let seenUrl = ''
    let options: RequestInit | undefined
    globalThis.fetch = async (input, init) => {
      seenUrl = String(input)
      options = init
      return jsonResponse({ code: 'UNAUTHENTICATED', message: '请先登录' }, 401)
    }
    await assert.rejects(() => fetchStudentStatistics('2026-12-30', '2026-12-30'), (error: unknown) => {
      assert.ok(error instanceof ApiError)
      assert.equal(error.status, 401)
      assert.equal(error.code, 'UNAUTHENTICATED')
      return true
    })
    assert.equal(unauthorized, 0)
    assert.equal(seenUrl, '/api/me/statistics?from=2026-12-30&to=2026-12-30')
    assert.equal(options?.method, undefined)
    assert.equal(options?.credentials, 'same-origin')
  })

  it('dashboard 固定同请求 include_heatmap=true 且相对路径', async () => {
    let seenUrl = ''
    globalThis.fetch = async (input) => {
      seenUrl = String(input)
      return jsonResponse({}, 500)
    }
    await assert.rejects(() => fetchAdminDashboard({ from: '2026-12-24', to: '2026-12-30', room_id: 3 }), ApiError)
    assert.equal(seenUrl, '/api/admin/dashboard?from=2026-12-24&to=2026-12-30&room_id=3&include_heatmap=true')
    await assert.rejects(() => fetchAdminHeatmap({ from: '2026-12-24', to: '2026-12-30', room_id: null }), ApiError)
    assert.equal(seenUrl, '/api/admin/heatmap?from=2026-12-24&to=2026-12-30')
  })
})

describe('统计请求协调、迟到响应与迟到 401 隔离', () => {
  it('账号切换后迟到成功与迟到 401 均丢弃，当前有效 401 不被吞掉', async () => {
    const queue = [deferred<{ who: string }>(), deferred<{ who: string }>(), deferred<{ who: string }>()]
    let index = 0
    const states: StatisticsState<{ who: string }>[] = []
    let unauthorized = 0
    const controller = new StatisticsRequestController<{ who: string }>({
      fetchData: async () => queue[index++].promise,
      validate: () => null,
      onState: (state) => states.push(state),
      onUnauthorized: () => { unauthorized += 1 },
    })
    controller.setAccount('A:1')
    const loadA = controller.load(context('A:1'))
    controller.setAccount(null)
    controller.setAccount('B:2')
    const loadB = controller.load(context('B:2'))
    assert.equal(states[0].status, 'loading')
    assert.equal(states[0].data, null)
    queue[1].resolve({ who: 'B' })
    await loadB
    assert.equal(states.at(-1)?.status, 'success')
    assert.deepEqual(states.at(-1)?.data, { who: 'B' })
    queue[0].resolve({ who: 'A-late' })
    await loadA
    assert.equal(unauthorized, 0)
    assert.deepEqual(states.at(-1)?.data, { who: 'B' })

    // 旧账号迟到 401 不清除当前会话
    const old401 = deferred<{ who: string }>()
    const currentOk = deferred<{ who: string }>()
    let idx2 = 0
    const q2 = [old401, currentOk]
    let unauthorized2 = 0
    const c2 = new StatisticsRequestController<{ who: string }>({
      fetchData: async () => q2[idx2++].promise,
      validate: () => null,
      onState: (state) => states.push(state),
      onUnauthorized: () => { unauthorized2 += 1 },
    })
    c2.setAccount('A:1')
    const oldLoad = c2.load(context('A:1'))
    c2.setAccount(null)
    c2.setAccount('B:2')
    const newLoad = c2.load(context('B:2'))
    currentOk.resolve({ who: 'B' })
    await newLoad
    old401.reject(new ApiError(401, 'UNAUTHENTICATED', '请先登录'))
    await oldLoad
    assert.equal(unauthorized2, 0)
    assert.deepEqual(states.at(-1)?.data, { who: 'B' })

    // 当前请求真实 401 必须调用一次会话失效回调
    let unauthorized3 = 0
    let currentState: StatisticsState<unknown> = { status: 'idle', data: null, error: '', errorCode: '' }
    const c3 = new StatisticsRequestController<unknown>({
      fetchData: async () => { throw new ApiError(401, 'UNAUTHENTICATED', '请先登录') },
      validate: () => null,
      onState: (state) => { currentState = state },
      onUnauthorized: () => { unauthorized3 += 1 },
    })
    c3.setAccount('B:2')
    await c3.load(context('B:2'))
    assert.equal(unauthorized3, 1)
    assert.equal(currentState.errorCode, 'UNAUTHENTICATED')
    assert.equal(currentState.status, 'error')
  })

  it('同账号筛选切换后旧普通错误/401 丢弃，新请求仍可成功', async () => {
    const old = deferred<{ filter: string }>()
    const next = deferred<{ filter: string }>()
    const queue = [old, next]
    let index = 0
    let unauthorized = 0
    const states: StatisticsState<{ filter: string }>[] = []
    const controller = new StatisticsRequestController<{ filter: string }>({
      fetchData: async () => queue[index++].promise,
      validate: () => null,
      onState: (state) => states.push(state),
      onUnauthorized: () => { unauthorized += 1 },
    })
    controller.setAccount('A:1')
    const oldLoad = controller.load(context('A:1', '2026-12-29', '2026-12-29'))
    const nextLoad = controller.load(context('A:1', '2026-12-30', '2026-12-30'))
    old.reject(new ApiError(500, 'STATISTICS_ERROR', '旧错误'))
    await oldLoad
    next.resolve({ filter: 'new' })
    await nextLoad
    assert.equal(unauthorized, 0)
    assert.equal(states.at(-1)?.status, 'success')
    assert.deepEqual(states.at(-1)?.data, { filter: 'new' })

    const old401 = deferred<{ filter: string }>()
    const next2 = deferred<{ filter: string }>()
    const queue2 = [old401, next2]
    let index2 = 0
    const states2: StatisticsState<{ filter: string }>[] = []
    const c2 = new StatisticsRequestController<{ filter: string }>({
      fetchData: async () => queue2[index2++].promise,
      validate: () => null,
      onState: (state) => states2.push(state),
      onUnauthorized: () => { unauthorized += 1 },
    })
    c2.setAccount('A:1')
    const a = c2.load(context('A:1', '2026-12-28', '2026-12-28'))
    const b = c2.load(context('A:1', '2026-12-30', '2026-12-30'))
    old401.reject(new ApiError(401, 'UNAUTHENTICATED', '旧 401'))
    await a
    next2.resolve({ filter: 'new2' })
    await b
    assert.equal(unauthorized, 0)
    assert.deepEqual(states2.at(-1)?.data, { filter: 'new2' })
  })

  it('403/404/网络错误不自动重读，页面卸载后迟到响应不更新状态', async () => {
    let unauthorized = 0
    let state: StatisticsState<unknown> = { status: 'idle', data: null, error: '', errorCode: '' }
    for (const [error, status] of [
      [new ApiError(403, 'FORBIDDEN', '无权'), 'forbidden'],
      [new ApiError(404, 'NOT_FOUND', '不存在'), 'not-found'],
      [new ApiError(0, 'TIMEOUT', '超时'), 'error'],
    ] as const) {
      let attempts = 0
      const ctrl = new StatisticsRequestController<unknown>({
        fetchData: async () => { attempts += 1; throw error },
        validate: () => null,
        onState: (next) => { state = next },
        onUnauthorized: () => { unauthorized += 1 },
      })
      ctrl.setAccount('A:1')
      await ctrl.load(context('A:1'))
      assert.equal(attempts, 1)
      assert.equal(state.status, status)
    }
    assert.equal(unauthorized, 0)

    const pending = deferred<{ ok: string }>()
    const states: StatisticsState<{ ok: string }>[] = []
    const ctrl = new StatisticsRequestController<{ ok: string }>({
      fetchData: async () => pending.promise,
      validate: () => null,
      onState: (next) => states.push(next),
      onUnauthorized: () => { unauthorized += 1 },
    })
    ctrl.setAccount('A:1')
    const loading = ctrl.load(context('A:1'))
    ctrl.dispose()
    const count = states.length
    pending.resolve({ ok: 'late' })
    await loading
    assert.equal(states.length, count)
    assert.equal(unauthorized, 0)
  })

  it('响应一致性失败最多完整重读一次，第二次合法则成功、仍非法则脱敏错误', async () => {
    const attempts = [false, true]
    let calls = 0
    let state: StatisticsState<{ ok: boolean }> = { status: 'idle', data: null, error: '', errorCode: '' }
    const ctrl = new StatisticsRequestController<{ ok: boolean }>({
      fetchData: async () => ({ ok: attempts[calls++] }),
      validate: (data) => data.ok ? null : 'meta mismatch',
      onState: (next) => { state = next },
      onUnauthorized: () => {},
    })
    ctrl.setAccount('A:1')
    await ctrl.load(context('A:1'))
    assert.equal(calls, 2)
    assert.equal(state.status, 'success')
    assert.deepEqual(state.data, { ok: true })

    let badCalls = 0
    let badState: StatisticsState<unknown> = { status: 'idle', data: null, error: '', errorCode: '' }
    let unauthorized = 0
    const bad = new StatisticsRequestController<unknown>({
      fetchData: async () => { badCalls += 1; return { missing: 'heatmap' } },
      validate: () => '缺少 heatmap',
      onState: (next) => { badState = next },
      onUnauthorized: () => { unauthorized += 1 },
    })
    bad.setAccount('A:1')
    await bad.load(context('A:1'))
    assert.equal(badCalls, 2)
    assert.equal(badState.status, 'error')
    assert.equal(badState.errorCode, 'STATISTICS_INCONSISTENT')
    assert.equal(badState.data, null)
    assert.equal(unauthorized, 0)
  })
})

describe('统计错误码分流', () => {
  it('422 与 500 STATISTICS_INCONSISTENT 直接进入明确错误状态且不自动重读', async () => {
    for (const error of [
      new ApiError(422, 'VALIDATION_ERROR', '请求参数不符合要求'),
      new ApiError(500, 'STATISTICS_INCONSISTENT', '统计数据不一致，请稍后重试'),
    ]) {
      let calls = 0
      let unauthorized = 0
      const states: StatisticsState<unknown>[] = []
      const controller = new StatisticsRequestController<unknown>({
        fetchData: async () => { calls += 1; throw error },
        validate: () => null,
        onState: (state) => states.push(state),
        onUnauthorized: () => { unauthorized += 1 },
      })
      controller.setAccount('A:1')
      await controller.load(context('A:1'))
      assert.equal(calls, 1)
      assert.equal(unauthorized, 0)
      const last = states.at(-1)
      assert.equal(last?.status, 'error')
      assert.equal(last?.data, null)
      assert.equal(last?.errorCode, error.code)
      assert.equal(last?.error, error.message)
      controller.dispose()
    }
  })
})

describe('管理端房间列表请求身份与生命周期隔离', () => {
  it('全部分页请求：迟到 401 在卸载/切号后解析不得触发全局 unauthorizedHandler', async () => {
    let unauthorized = 0
    setUnauthorizedHandler(() => { unauthorized += 1 })
    const body = deferred<unknown>()
    let markJsonStarted!: () => void
    const jsonStarted = new Promise<void>((resolve) => { markJsonStarted = resolve })
    const pageItems = Array.from({ length: 100 }, (_, index) => ({
      id: index + 1,
      name: `空间${index + 1}`,
      building: '明德楼',
      floor: 1,
      description: null,
      status: 'ACTIVE',
      seat_count: 1,
      maintenance_count: 0,
    }))
    let calls = 0
    globalThis.fetch = async () => {
      calls += 1
      if (calls === 1) {
        return jsonResponse({ items: pageItems, total: 101, page: 1, page_size: 100 }, 200)
      }
      return {
        ok: false,
        status: 401,
        json: () => {
          markJsonStarted()
          return body.promise
        },
      } as unknown as Response
    }
    const abort = new AbortController()
    const promise = fetchAllAdminRooms(abort.signal, { suppressUnauthorized: true })
    await jsonStarted
    abort.abort()
    body.resolve({ code: 'UNAUTHENTICATED', message: '请先登录' })
    await assert.rejects(promise, (error: unknown) => error instanceof ApiError && error.status === 401)
    assert.equal(calls, 2)
    assert.equal(unauthorized, 0)
  })
})


describe('统计辅助请求控制器：房间列表迟到成功、普通错误与当前有效 401', () => {
  const roomItem = (id: number) => ({
    id,
    name: `空间${id}`,
    building: '明德楼',
    floor: 1,
    description: null,
    status: 'ACTIVE',
    seat_count: 1,
    maintenance_count: 0,
  })

  it('默认 M6 房间列表调用方仍触发全局 unauthorizedHandler（兼容不变）', async () => {
    let globalUnauthorized = 0
    setUnauthorizedHandler(() => { globalUnauthorized += 1 })
    globalThis.fetch = async () => jsonResponse({ code: 'UNAUTHENTICATED', message: '请先登录' }, 401)
    await assert.rejects(() => fetchAllAdminRooms(), (error: unknown) => error instanceof ApiError && error.status === 401)
    assert.equal(globalUnauthorized, 1)
  })

  it('当前有效 401 由辅助控制器处理一次且不经过全局 unauthorizedHandler', async () => {
    let globalUnauthorized = 0
    let localUnauthorized = 0
    setUnauthorizedHandler(() => { globalUnauthorized += 1 })
    globalThis.fetch = async () => jsonResponse({ code: 'UNAUTHENTICATED', message: '请先登录' }, 401)
    const gate = new StatisticsAuxiliaryRequestController(() => { localUnauthorized += 1 })
    gate.setAccount('A:ADMIN')
    const result = await gate.load('A:ADMIN', (signal) => (
      fetchAllAdminRooms(signal, { suppressUnauthorized: true })
    ))
    assert.equal(result.status, 'unauthorized')
    assert.equal(localUnauthorized, 1)
    assert.equal(globalUnauthorized, 0)
    gate.dispose()
  })

  it('迟到成功、普通错误与分页迟到 401 在卸载/切号后均丢弃且不污染新账号', async () => {
    let globalUnauthorized = 0
    let localUnauthorized = 0
    setUnauthorizedHandler(() => { globalUnauthorized += 1 })

    // 迟到成功
    const successBody = deferred<unknown>()
    let successJsonStarted!: () => void
    const successStarted = new Promise<void>((resolve) => { successJsonStarted = resolve })
    globalThis.fetch = async () => ({
      ok: true,
      status: 200,
      json: () => {
        successJsonStarted()
        return successBody.promise
      },
    }) as unknown as Response
    const successGate = new StatisticsAuxiliaryRequestController(() => { localUnauthorized += 1 })
    successGate.setAccount('A:ADMIN')
    const successPromise = successGate.load('A:ADMIN', (signal) => (
      fetchAllAdminRooms(signal, { suppressUnauthorized: true })
    ))
    await successStarted
    successGate.setAccount('B:ADMIN')
    successBody.resolve({ items: [roomItem(1)], total: 1, page: 1, page_size: 100 })
    assert.deepEqual(await successPromise, { status: 'stale' })
    successGate.dispose()

    // 迟到普通错误
    const errorBody = deferred<unknown>()
    let errorJsonStarted!: () => void
    const errorStarted = new Promise<void>((resolve) => { errorJsonStarted = resolve })
    globalThis.fetch = async () => ({
      ok: false,
      status: 500,
      json: () => {
        errorJsonStarted()
        return errorBody.promise
      },
    }) as unknown as Response
    const errorGate = new StatisticsAuxiliaryRequestController(() => { localUnauthorized += 1 })
    errorGate.setAccount('A:ADMIN')
    const errorPromise = errorGate.load('A:ADMIN', (signal) => (
      fetchAllAdminRooms(signal, { suppressUnauthorized: true })
    ))
    await errorStarted
    errorGate.dispose()
    errorBody.resolve({ code: 'HTTP_500', message: '服务异常' })
    assert.deepEqual(await errorPromise, { status: 'stale' })
    errorGate.dispose()

    // 全部分页：第 1 页成功、第 2 页 401 解析迟到，切号后丢弃
    const pageItems = Array.from({ length: 100 }, (_, index) => roomItem(index + 1))
    const page2Body = deferred<unknown>()
    let page2JsonStarted!: () => void
    const page2Started = new Promise<void>((resolve) => { page2JsonStarted = resolve })
    let calls = 0
    globalThis.fetch = async () => {
      calls += 1
      if (calls === 1) {
        return jsonResponse({ items: pageItems, total: 101, page: 1, page_size: 100 }, 200)
      }
      return {
        ok: false,
        status: 401,
        json: () => {
          page2JsonStarted()
          return page2Body.promise
        },
      } as unknown as Response
    }
    const pageGate = new StatisticsAuxiliaryRequestController(() => { localUnauthorized += 1 })
    pageGate.setAccount('A:ADMIN')
    const pagePromise = pageGate.load('A:ADMIN', (signal) => (
      fetchAllAdminRooms(signal, { suppressUnauthorized: true })
    ))
    await page2Started
    pageGate.setAccount('B:ADMIN')
    page2Body.resolve({ code: 'UNAUTHENTICATED', message: '请先登录' })
    assert.deepEqual(await pagePromise, { status: 'stale' })
    assert.equal(calls, 2)
    assert.equal(localUnauthorized, 0)
    assert.equal(globalUnauthorized, 0)

    // 新账号仍能正常加载房间列表
    let newCalls = 0
    globalThis.fetch = async () => {
      newCalls += 1
      return jsonResponse({ items: [roomItem(7)], total: 1, page: 1, page_size: 100 }, 200)
    }
    const fresh = await pageGate.load('B:ADMIN', (signal) => (
      fetchAllAdminRooms(signal, { suppressUnauthorized: true })
    ))
    assert.equal(fresh.status, 'success')
    if (fresh.status === 'success') {
      assert.deepEqual(fresh.data.items.map((item) => item.id), [7])
    }
    assert.equal(newCalls, 1)
    assert.equal(globalUnauthorized, 0)
    assert.equal(localUnauthorized, 0)
    pageGate.dispose()
  })
})

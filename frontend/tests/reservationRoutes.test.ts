import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { sanitizeRedirect } from '../src/lib/sessionGuard.ts'

describe('预约与详情深链登录返回白名单', () => {
  it('允许我的预约、预约详情与带来源参数的地图地址', () => {
    assert.equal(sanitizeRedirect('/reservations'), '/reservations')
    assert.equal(sanitizeRedirect('/reservations?tab=history'), '/reservations?tab=history')
    assert.equal(sanitizeRedirect('/reservations?tab=current&highlight=12'), '/reservations?tab=current&highlight=12')
    assert.equal(sanitizeRedirect('/reservations/42'), '/reservations/42')
    assert.equal(
      sanitizeRedirect('/rooms/3?date=2026-12-30&start=14:00&end=16:00&from=explore&power=1'),
      '/rooms/3?date=2026-12-30&start=14:00&end=16:00&from=explore&power=1',
    )
    assert.equal(sanitizeRedirect('/rooms/3?reselect=expired'), '/rooms/3?reselect=expired')
  })

  it('拒绝非法预约 id、外部地址与越界路径', () => {
    assert.equal(sanitizeRedirect('/reservations/0'), '/home')
    assert.equal(sanitizeRedirect('/reservations/abc'), '/home')
    assert.equal(sanitizeRedirect('/reservations/1/extra'), '/home')
    assert.equal(sanitizeRedirect('/rooms/03'), '/home')
    assert.equal(sanitizeRedirect('https://evil.example/reservations'), '/home')
    assert.equal(sanitizeRedirect('/reservations?redirect=//evil.example'), '/home')
  })
})

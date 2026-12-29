import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { createLatestGate } from '../src/lib/dataFlow.ts'

describe('旧请求响应丢弃', () => {
  it('后发请求使前一个请求过期并中止其信号', () => {
    const gate = createLatestGate()
    const first = gate.begin()
    const second = gate.begin()
    assert.equal(first.signal.aborted, true)
    assert.equal(first.isLatest(), false)
    assert.equal(second.signal.aborted, false)
    assert.equal(second.isLatest(), true)
  })

  it('乱序返回时只有最新请求可以更新状态', () => {
    const gate = createLatestGate()
    const first = gate.begin()
    const second = gate.begin()
    const applied: string[] = []
    if (second.isLatest()) applied.push('second')
    if (first.isLatest()) applied.push('first')
    assert.deepEqual(applied, ['second'])
  })

  it('invalidate 后所有在途请求均失效', () => {
    const gate = createLatestGate()
    const ticket = gate.begin()
    gate.invalidate()
    assert.equal(ticket.isLatest(), false)
    assert.equal(ticket.signal.aborted, true)
  })
})

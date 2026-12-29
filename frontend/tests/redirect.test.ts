import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { resolvePostLoginTarget, sanitizeRedirect } from '../src/lib/sessionGuard.ts'

describe('登录返回地址白名单', () => {
  it('允许站内首页与探索页及其合法查询参数', () => {
    assert.equal(sanitizeRedirect('/home'), '/home')
    assert.equal(sanitizeRedirect('/explore?date=2026-12-28&start=14:00&end=16:00&power=1'), '/explore?date=2026-12-28&start=14:00&end=16:00&power=1')
  })

  it('拒绝外部地址、协议相对地址、反斜杠变形与登录页自身', () => {
    assert.equal(sanitizeRedirect('https://evil.example/home'), '/home')
    assert.equal(sanitizeRedirect('//evil.example/explore'), '/home')
    assert.equal(sanitizeRedirect('/\\evil.example'), '/home')
    assert.equal(sanitizeRedirect('/%5cevil.example'), '/home')
    assert.equal(sanitizeRedirect('/login'), '/home')
    assert.equal(sanitizeRedirect('/pending'), '/home')
    assert.equal(sanitizeRedirect('/unknown?x=1'), '/home')
  })

  it('拒绝未知查询键、哈希与超长值', () => {
    assert.equal(sanitizeRedirect('/explore?redirect=//evil.example'), '/home')
    assert.equal(sanitizeRedirect('/explore?q=' + 'a'.repeat(100)), '/home')
    assert.equal(sanitizeRedirect('/explore#frag'), '/home')
    assert.equal(sanitizeRedirect(null), '/home')
  })

  it('管理员固定进入管理端占位页，忽略学生端返回地址', () => {
    assert.equal(resolvePostLoginTarget('ADMIN', '/explore?date=2026-12-28'), '/pending')
    assert.equal(resolvePostLoginTarget('STUDENT', '/explore?date=2026-12-28'), '/explore?date=2026-12-28')
    assert.equal(resolvePostLoginTarget('STUDENT', 'https://evil.example'), '/home')
  })
})

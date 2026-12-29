import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  INITIAL_AUTH_SNAPSHOT,
  bootstrapNetworkError,
  bootstrapSuccess,
  bootstrapUnauthorized,
  loginSuccess,
  logoutSuccess,
  noticeMessage,
  runtimeUnauthorized,
} from '../src/lib/sessionGuard.ts'

const STUDENT = { id: 1, username: 'student001', real_name: '演示学生001', role: 'STUDENT' as const }

describe('匿名首次访问与真实会话过期区分', () => {
  it('首次匿名访问 /auth/me 返回 401 不显示会话过期', () => {
    const result = bootstrapUnauthorized(false)
    assert.equal(result.showExpired, false)
    assert.equal(result.snapshot.status, 'anonymous')
    assert.equal(result.snapshot.notice, 'none')
    assert.equal(noticeMessage(result.snapshot.notice), '')
    assert.equal(result.clearHint, false)
  })

  it('曾登录标记存在时刷新恢复失败才提示会话过期并清除标记', () => {
    const result = bootstrapUnauthorized(true)
    assert.equal(result.showExpired, true)
    assert.equal(result.snapshot.notice, 'expired')
    assert.equal(noticeMessage(result.snapshot.notice), '会话已过期，请重新登录。')
    assert.equal(result.clearHint, true)
  })

  it('已认证状态收到运行时 401 提示过期，已登出后 401 不误报', () => {
    const authenticated = loginSuccess(STUDENT)
    const expired = runtimeUnauthorized(authenticated)
    assert.equal(expired.showExpired, true)
    assert.equal(expired.snapshot.user, null)
    assert.equal(expired.clearHint, true)

    const anonymous = logoutSuccess()
    const late = runtimeUnauthorized(anonymous)
    assert.equal(late.showExpired, false)
    assert.equal(late.snapshot.notice, 'none')
    assert.equal(late.clearHint, false)
  })

  it('启动成功保持已认证，网络失败不伪装成过期', () => {
    const restored = bootstrapSuccess(STUDENT)
    assert.equal(restored.status, 'authenticated')
    assert.equal(restored.notice, 'none')
    const network = bootstrapNetworkError()
    assert.equal(network.showExpired, false)
    assert.equal(network.snapshot.notice, 'network')
    assert.notEqual(noticeMessage(network.snapshot.notice), noticeMessage('expired'))
    assert.equal(INITIAL_AUTH_SNAPSHOT.status, 'unknown')
  })

  it('登录成功清除旧过期提示并记录用户', () => {
    const signedIn = loginSuccess(STUDENT)
    assert.equal(signedIn.status, 'authenticated')
    assert.equal(signedIn.user?.id, 1)
    assert.equal(signedIn.notice, 'none')
  })
})

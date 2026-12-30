import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import { ApiError } from '../src/api/client.ts'
import {
  buildAuditDiff, buildSeatPreset, defaultSchedules, formatRecordKey, LAYOUT_PRESETS,
  shanghaiDateToISO, summarizeConflicts,
} from '../src/lib/adminFormat.ts'
import {
  clearAdminIntent, describeAdminIntent, readAdminIntent, saveAdminIntent, validateIntent,
  type IntentStorage,
} from '../src/lib/adminIntent.ts'
import {
  WriteGate, classifyApiFailure, evaluateRecoveryEvidence,
} from '../src/lib/adminConsistency.ts'
import type { AdminAuditLog } from '../src/api/admin.ts'

class MemoryStorage implements IntentStorage {
  data = new Map<string, string>()
  failWrite = false
  corruptRead = false

  getItem(key: string): string | null {
    if (this.corruptRead) return 'corrupted'
    return this.data.get(key) ?? null
  }

  setItem(key: string, value: string): void {
    if (this.failWrite) throw new Error('quota')
    this.data.set(key, value)
  }

  removeItem(key: string): void {
    this.data.delete(key)
  }
}

describe('冲突摘要与审计差异格式化', () => {
  it('冲突超过 10 条明确总数、截断与最多 10 条展示', () => {
    const conflicts = Array.from({ length: 12 }, (_, i) => ({
      reservation_id: 100 + i, seat_number: 'A18', status: 'BOOKED',
      start_time: '2026-12-30T14:00:00+08:00', end_time: '2026-12-30T16:00:00+08:00',
    }))
    const summary = summarizeConflicts({ conflict_count: 15, conflicts, message: '冲突' })
    assert.equal(summary.total, 15)
    assert.equal(summary.shown.length, 10)
    assert.equal(summary.truncated, true)
    const less = summarizeConflicts({ conflict_count: 1, conflicts: conflicts.slice(0, 1), message: '冲突' })
    assert.equal(less.truncated, false)
  })

  it('审计差异展示变更字段、空值与缺失、复合键、长中文与日期，不输出整段 JSON 为主界面', () => {
    const base: AdminAuditLog = {
      id: 9, operator_id: 3, operator_role: 'ADMIN', operation: 'UPDATE',
      table_name: 'room_schedules', record_id: '12:3',
      old_data: { open_time: '08:00:00', close_time: '22:00:00' },
      new_data: { open_time: '08:00:00', close_time: '15:00:00' },
      reason: '周三下午临时调整为教研活动，保留晚上时段并已通知全部学生，这是一段较长的中文原因说明', created_at: '2026-12-30T05:30:00Z',
    }
    const diff = buildAuditDiff(base)
    assert.equal(diff.objectLabel, '开放计划 房间 #12 · 周三')
    assert.equal(diff.operatorLabel, '管理员 #3')
    assert.equal(diff.timeLabel, '2026-12-30 13:30')
    assert.equal(diff.rows.length, 1)
    assert.equal(diff.rows[0].field, 'close_time')
    assert.equal(diff.rows[0].after, '15:00:00')
    assert.ok(diff.reasonLabel.includes('中文原因'))
    const insert = buildAuditDiff({
      ...base, operation: 'INSERT', table_name: 'reservations', record_id: '88',
      old_data: null, new_data: { user_id: 5, cancel_reason: null, status: 'BOOKED' },
    })
    assert.equal(insert.rows.find((row) => row.field === 'cancel_reason')?.after, '空')
    assert.equal(insert.rows.every((row) => row.change === 'added'), true)
    const remove = buildAuditDiff({
      ...base, operation: 'DELETE', table_name: 'seats', record_id: '44',
      old_data: { status: 'ACTIVE', seat_number: 'A18' }, new_data: null, operator_id: null, operator_role: 'SYSTEM',
    })
    assert.equal(remove.operatorLabel, '系统任务')
    assert.equal(remove.rows.every((row) => row.change === 'removed'), true)
    assert.equal(formatRecordKey('room_schedules', '12:3'), '房间 #12 · 周三')
    assert.equal(formatRecordKey('seats', '44'), '#44')
  })

  it('布局预设与时间输入生成真实座位坐标、计划与上海偏移', () => {
    assert.deepEqual(LAYOUT_PRESETS.map((item) => item.seats.length), [16, 24])
    const seats = buildSeatPreset(2, 8)
    assert.equal(seats[0].seat_number, 'A01')
    assert.equal(seats[15].position_x, 7)
    assert.equal(seats[15].position_y, 1)
    assert.equal(new Set(seats.map((seat) => `${seat.position_x},${seat.position_y}`)).size, 16)
    assert.equal(defaultSchedules().length, 7)
    assert.equal(shanghaiDateToISO('2027-01-05', '10:30'), '2027-01-05T10:30:00+08:00')
    assert.equal(shanghaiDateToISO('2027-02-30', '10:30'), null)
    assert.equal(shanghaiDateToISO('2027-01-05', '25:00'), null)
  })
})

describe('写请求闸门与错误分类', () => {
  it('写入进行中拒绝重复触发，结束后释放', () => {
    const gate = new WriteGate()
    assert.equal(gate.tryBegin('seat-1'), true)
    assert.equal(gate.tryBegin('seat-1'), false)
    assert.equal(gate.tryBegin('seat-2'), false)
    gate.end('seat-2')
    assert.equal(gate.isActive('seat-1'), true)
    gate.end('seat-1')
    assert.equal(gate.isActive(), false)
    assert.equal(gate.tryBegin('seat-1'), true)
  })

  it('超时、5xx 与未知异常为回执未知；4xx 按 code 分类，不自动重试', () => {
    assert.equal(classifyApiFailure(new ApiError(0, 'TIMEOUT', '超时')).phase, 'unknown')
    assert.equal(classifyApiFailure(new ApiError(503, 'HTTP_503', 'down')).phase, 'unknown')
    assert.equal(classifyApiFailure(new Error('network reset')).phase, 'unknown')
    assert.equal(classifyApiFailure(new ApiError(409, 'ACTIVE_RESERVATION_CONFLICT', '冲突')).kind, 'conflict')
    assert.equal(classifyApiFailure(new ApiError(409, 'STALE_WRITE', '旧值')).kind, 'stale')
    assert.equal(classifyApiFailure(new ApiError(409, 'DUPLICATE_RESOURCE', '重复')).kind, 'duplicate')
    assert.equal(classifyApiFailure(new ApiError(409, 'RESERVATION_STATE_CONFLICT', '状态')).kind, 'state-conflict')
    assert.equal(classifyApiFailure(new ApiError(422, 'VALIDATION_ERROR', '参数')).kind, 'validation')
    assert.equal(classifyApiFailure(new ApiError(401, 'UNAUTHENTICATED', '登录')).phase, 'rejected')
  })
})

describe('回执未知意图持久化与只读核对', () => {
  const baseline = { latestAuditId: 0, latestAuditCreatedAt: null }
  const now = new Date('2026-12-30T05:30:00Z')

  it('仅保存最小非敏感意图并按账号隔离，拒绝敏感字段与损坏数据', () => {
    const storage = new MemoryStorage()
    const saved = saveAdminIntent(storage, 7, 'seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, baseline, now, 'intent-logic-0001')
    assert.equal(saved, 'saved')
    const raw = storage.data.get('quietseat.admin.intent.7') ?? ''
    assert.equal(raw.includes('reason'), false)
    assert.equal(raw.includes('password'), false)
    assert.equal(readAdminIntent(storage, 8), null)
    const intent = readAdminIntent(storage, 7)
    assert.ok(intent)
    assert.equal(intent.id, 'intent-logic-0001')
    assert.equal(describeAdminIntent(intent), '座位 #18 状态变更为维修')
    assert.equal(validateIntent({ ...intent, target: { ...intent.target, reason: 'secret' } }, 7), null)
    assert.equal(clearAdminIntent(storage, 7, 'intent-logic-9999'), false)
    assert.equal(saveAdminIntent(storage, 7, 'user-restriction', {
      userId: 3, expectedUpdatedAt: 'x', targetRestrictedUntil: 'y', real_name: '张三',
    }, baseline, now, 'intent-logic-0002'), 'pending-exists')
    assert.equal(clearAdminIntent(storage, 7, 'intent-logic-0001'), true)
    assert.equal(readAdminIntent(storage, 7), null)
    assert.equal(saveAdminIntent(storage, 7, 'user-restriction', {
      userId: 3, expectedUpdatedAt: 'x', expectedRestrictedUntil: null, targetRestrictedUntil: 'y', real_name: '张三',
    }, baseline, now, 'intent-logic-0003'), 'invalid')
  })

  it('存储写入失败或回读不一致时返回失败，调用方不得发送写请求', () => {
    const storage = new MemoryStorage()
    storage.failWrite = true
    assert.equal(saveAdminIntent(storage, 7, 'cancel-reservation', {
      reservationId: 9, expectedStatus: 'BOOKED', roomId: 2,
    }, baseline, now, 'intent-logic-0004'), 'storage-failed')
    const corrupt = new MemoryStorage()
    corrupt.corruptRead = true
    assert.equal(saveAdminIntent(corrupt, 7, 'cancel-reservation', {
      reservationId: 9, expectedStatus: 'BOOKED', roomId: 2,
    }, baseline, now, 'intent-logic-0005'), 'storage-failed')
    assert.equal(readAdminIntent(corrupt, 7), null)
  })

  it('只读核对区分已证明成功、目标已满足未证明、资源或审计多匹配与查询失败', () => {
    const storage = new MemoryStorage()
    saveAdminIntent(storage, 7, 'seat-status', {
      roomId: 2, seatId: 18, expectedStatus: 'ACTIVE', targetStatus: 'MAINTENANCE',
    }, { latestAuditId: 100, latestAuditCreatedAt: '2026-12-30T05:00:00Z' }, now, 'intent-logic-0006')
    const intent = readAdminIntent(storage, 7)
    assert.ok(intent)
    const audit = {
      id: 101, created_at: '2026-12-30T05:31:00Z', operator_id: 7, operator_role: 'ADMIN',
      operation: 'UPDATE', table_name: 'seats', record_id: '18',
      old_data: { status: 'ACTIVE' }, new_data: { status: 'MAINTENANCE' },
    }
    const confirmed = evaluateRecoveryEvidence(intent, {
      queryFailed: false, targetState: 'satisfied', resourceMatches: 1, candidateAudits: [audit],
    })
    assert.equal(confirmed.status, 'confirmed')
    const satisfiedNoAudit = evaluateRecoveryEvidence(intent, {
      queryFailed: false, targetState: 'satisfied', resourceMatches: 1, candidateAudits: [],
    })
    assert.equal(satisfiedNoAudit.status, 'satisfied-unproven')
    const multipleAudits = evaluateRecoveryEvidence(intent, {
      queryFailed: false, targetState: 'satisfied', resourceMatches: 1,
      candidateAudits: [audit, { ...audit, id: 102 }],
    })
    assert.equal(multipleAudits.status, 'pending')
    const multipleResources = evaluateRecoveryEvidence(intent, {
      queryFailed: false, targetState: 'satisfied', resourceMatches: 2, candidateAudits: [audit],
    })
    assert.equal(multipleResources.status, 'pending')
    const failed = evaluateRecoveryEvidence(intent, {
      queryFailed: true, targetState: 'unknown', resourceMatches: 0, candidateAudits: [],
    })
    assert.equal(failed.status, 'pending')
    const notApplied = evaluateRecoveryEvidence(intent, {
      queryFailed: false, targetState: 'not-satisfied', resourceMatches: 1, candidateAudits: [],
    })
    assert.equal(notApplied.status, 'pending')
  })
})

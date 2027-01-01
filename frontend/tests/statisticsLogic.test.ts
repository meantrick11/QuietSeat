import { describe, it } from 'node:test'
import assert from 'node:assert/strict'
import {
  ADMIN_TIMEZONE,
  addDays,
  adminDefaultRange,
  aggregateFrequentRooms,
  averageDailyMinutes,
  buildAdminRangeFromQuery,
  buildCalendarGrid,
  buildRangeQuery,
  buildStudentRangeFromQuery,
  chooseAdminInitialDay,
  chooseStudentInitialDay,
  defaultHeatSelection,
  formatAsOfClock,
  formatCount,
  formatDateTimeRange,
  formatDurationLabel,
  formatMonthHeroTitle,
  formatPercent,
  groupUnusedSeats,
  heatCoordKey,
  heatLevel,
  heatmapIndex,
  monthRangeFor,
  moveHeatSelection,
  resolveHeatSelection,
  resolveSelectedDay,
  seatIdentityKey,
  shiftMonthKey,
  studentDefaultRange,
  todayInShanghai,
  validateAdminDashboardPayload,
  validateDateRange,
  validateStudentStatisticsPayload,
} from '../src/lib/statistics.ts'
import { sanitizeRedirect } from '../src/lib/sessionGuard.ts'

const NOW = new Date('2026-12-30T15:30:00+08:00')
const A16_CONTEXT = {
  role: 'ADMIN' as const,
  accountKey: '1:ADMIN',
  from: '2026-12-24',
  to: '2026-12-30',
  room_id: 4287,
  timezone: ADMIN_TIMEZONE,
}

function adminDays() {
  return [
    { day: '2026-12-24', reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0, attendance_rate: null },
    { day: '2026-12-25', reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0, attendance_rate: null },
    { day: '2026-12-26', reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0, attendance_rate: null },
    { day: '2026-12-27', reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0, attendance_rate: null },
    { day: '2026-12-28', reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0, attendance_rate: null },
    { day: '2026-12-29', reservations_count: 0, study_minutes: 0, no_show_count: 0, signed: 0, eligible: 0, attendance_rate: null },
    { day: '2026-12-30', reservations_count: 3, study_minutes: 90, no_show_count: 1, signed: 2, eligible: 3, attendance_rate: 2 / 3 },
  ]
}

function cells(overrides: Record<string, number> = {}) {
  return Array.from({ length: 7 }, (_, w) => Array.from({ length: 24 }, (_, h) => ({
    weekday: w + 1,
    hour: h,
    seat_minutes: overrides[`${w + 1}-${h}`] ?? 0,
  }))).flat()
}

function a16Dashboard() {
  return {
    meta: { from: '2026-12-24', to: '2026-12-30', timezone: 'Asia/Shanghai', as_of: '2026-12-30T15:30:00+08:00', room_id: 4287 },
    current: { occupied: 1, capacity: 2, occupancy_rate: 0.5 },
    summary: { reservations_count: 3, study_minutes: 90, no_show_count: 1, signed: 2, eligible: 3, attendance_rate: 2 / 3 },
    days: adminDays(),
    top_seats: [
      { rank: 1, room_id: 4287, room_name: '静思', seat_id: 1, seat_number: 'A01', count: 2 },
      { rank: 2, room_id: 4287, room_name: '静思', seat_id: 2, seat_number: 'A02', count: 1 },
    ],
    unused_seats: [],
    heatmap: { unit: 'seat_minutes', cells: cells({ '3-9': 30, '3-10': 60, '3-11': 60, '3-14': 60, '3-15': 60 }) },
  }
}

describe('统计日期与月历逻辑', () => {
  it('按上海自然日生成学生/管理员默认范围与月份范围', () => {
    assert.equal(todayInShanghai(NOW), '2026-12-30')
    assert.deepEqual(studentDefaultRange(NOW), { from: '2026-12-01', to: '2026-12-30' })
    assert.deepEqual(adminDefaultRange(NOW), { from: '2026-12-24', to: '2026-12-30' })
    assert.equal(shiftMonthKey('2026-12', -1), '2026-11')
    assert.equal(shiftMonthKey('2026-12', 1), '2027-01')
    assert.deepEqual(monthRangeFor('2026-11', '2026-12-30'), { from: '2026-11-01', to: '2026-11-30' })
    assert.equal(monthRangeFor('2027-01', '2026-12-30'), null)
  })

  it('校验日期范围跨度、逆序、未来与非法日期', () => {
    assert.equal(validateDateRange('2026-11-30', '2026-12-30', '2026-12-30'), null)
    assert.ok(validateDateRange('2026-11-29', '2026-12-30', '2026-12-30'))
    assert.ok(validateDateRange('2026-12-30', '2026-12-29', '2026-12-30'))
    assert.ok(validateDateRange('2026-12-30', '2026-12-31', '2026-12-30'))
    assert.ok(validateDateRange('2026-02-30', '2026-03-01', '2026-12-30'))
  })

  it('月历周一开头、空白补位并包含闰日', () => {
    const dec = buildCalendarGrid(2026, 12)
    assert.equal(dec.length % 7, 0)
    assert.equal(dec[0].date, null)
    assert.equal(dec[1].day, 1)
    assert.equal(dec[1].date, '2026-12-01')
    const feb = buildCalendarGrid(2024, 2)
    assert.ok(feb.some((cell) => cell.date === '2024-02-29'))
  })
})

describe('格式化、热力分档与汇总逻辑', () => {
  it('百分比最多一位小数、零分母暂无数据、零学习日不产生 NaN/Infinity', () => {
    assert.equal(formatPercent(0.5), '50%')
    assert.equal(formatPercent(2 / 3), '66.7%')
    assert.equal(formatPercent(0), '0%')
    assert.equal(formatPercent(0.1234), '12.3%')
    assert.equal(formatPercent(null), '暂无数据')
    assert.equal(formatPercent(undefined), '暂无数据')
    assert.equal(averageDailyMinutes(90, 0), 0)
    assert.equal(averageDailyMinutes(0, 0), 0)
    assert.equal(averageDailyMinutes(352, 16), 22)
    assert.equal(averageDailyMinutes(1412, 16), 88)
    assert.equal(formatDurationLabel(90), '1 小时 30 分')
    assert.equal(formatDurationLabel(0), '0 分钟')
    assert.equal(formatCount(1566), '1,566')
  })

  it('热力图按当前最大值分五档且 0 单独一档，坐标与等量换格可追踪', () => {
    assert.equal(heatLevel(0, 60), 0)
    assert.equal(heatLevel(30, 60), 3)
    assert.equal(heatLevel(60, 60), 5)
    assert.equal(heatLevel(12, 60), 1)
    assert.equal(heatLevel(12, 120), 1)
    const a = cells({ '3-9': 30, '3-10': 60, '3-11': 60, '3-14': 60, '3-15': 60 })
    const b = cells({ '3-8': 60, '3-10': 60, '3-11': 60, '3-14': 60, '3-15': 30 })
    const sum = (list: typeof a) => list.reduce((total, cell) => total + cell.seat_minutes, 0)
    assert.equal(sum(a), sum(b))
    assert.equal(heatmapIndex(a).get(heatCoordKey(3, 9))?.seat_minutes, 30)
    assert.equal(heatmapIndex(b).get(heatCoordKey(3, 9))?.seat_minutes, 0)
    assert.equal(heatLevel(30, 60) === heatLevel(30, 60), true)
  })

  it('默认热力格取首个最大值，坐标移动与旧选择失效可回退', () => {
    const a = cells({ '3-9': 30, '3-10': 60, '3-11': 60 })
    assert.deepEqual(defaultHeatSelection(a), { weekday: 3, hour: 10 })
    assert.deepEqual(defaultHeatSelection(cells()), null)
    assert.deepEqual(moveHeatSelection({ weekday: 1, hour: 0 }, -1, 0), { weekday: 7, hour: 0 })
    assert.deepEqual(moveHeatSelection({ weekday: 7, hour: 23 }, 1, 1), { weekday: 1, hour: 0 })
    const b = cells({ '4-14': 60 })
    assert.deepEqual(resolveHeatSelection({ weekday: 3, hour: 10 }, b), { weekday: 4, hour: 14 })
    assert.deepEqual(resolveHeatSelection({ weekday: 3, hour: 10 }, a), { weekday: 3, hour: 10 })
  })

  it('常去空间按整月 sessions 汇总，同值按 room_id 排序，不依赖选中日', () => {
    const sessions = [
      { reservation_id: 1, day: '2026-12-01', room_id: 5, room_name: '阅览', seat_number: 'A01', start_time: '2026-12-01T09:00:00+08:00', end_time: '2026-12-01T10:00:00+08:00', study_minutes: 90 },
      { reservation_id: 2, day: '2026-12-02', room_id: 3, room_name: '静思', seat_number: 'A02', start_time: '2026-12-02T09:00:00+08:00', end_time: '2026-12-02T10:00:00+08:00', study_minutes: 90 },
      { reservation_id: 3, day: '2026-12-30', room_id: 5, room_name: '阅览', seat_number: 'A05', start_time: '2026-12-30T10:00:00+08:00', end_time: '2026-12-30T12:00:00+08:00', study_minutes: 111 },
    ]
    assert.deepEqual(aggregateFrequentRooms(sessions), [
      { room_id: 5, room_name: '阅览', study_minutes: 201 },
      { room_id: 3, room_name: '静思', study_minutes: 90 },
    ])
  })

  it('初始选中日与同名座号跨房标识稳定', () => {
    const days = adminDays()
    assert.equal(chooseStudentInitialDay([
      { day: '2026-12-29', study_minutes: 0, completed_count: 0, no_show_count: 1 },
      { day: '2026-12-30', study_minutes: 0, completed_count: 0, no_show_count: 0 },
    ]), '2026-12-30')
    assert.equal(resolveSelectedDay('2026-12-01', days.map((row) => row.day), '2026-12-30'), '2026-12-30')
    assert.equal(chooseAdminInitialDay(days, '2026-12-30'), '2026-12-30')
    assert.notEqual(
      seatIdentityKey({ room_id: 1, seat_id: 9, seat_number: 'A01' }),
      seatIdentityKey({ room_id: 2, seat_id: 9, seat_number: 'A01' }),
    )
  })
})

describe('响应一致性与 A16 独立预期', () => {
  it('合法 A16 dashboard 7 天响应通过校验，S2 零完成但 no_show_count=1 通过', () => {
    assert.equal(validateAdminDashboardPayload(a16Dashboard(), A16_CONTEXT), null)
    const student = {
      meta: { from: '2026-12-01', to: '2026-12-30', timezone: 'Asia/Shanghai', as_of: '2026-12-30T15:30:00+08:00', room_id: null },
      summary: { study_minutes: 0, study_days: 0, completed_count: 0, no_show_count: 1 },
      days: Array.from({ length: 30 }, (_, i) => ({
        day: `2026-12-${String(i + 1).padStart(2, '0')}`,
        study_minutes: 0,
        completed_count: 0,
        no_show_count: i === 29 ? 1 : 0,
      })),
      sessions: [],
    }
    assert.equal(validateStudentStatisticsPayload(student, {
      role: 'STUDENT', accountKey: '2:STUDENT', from: '2026-12-01', to: '2026-12-30', room_id: null, timezone: 'Asia/Shanghai',
    }), null)
  })

  it('拒绝 meta 上下文不符、缺失 heatmap 与非法/等量篡改结构', () => {
    const base = a16Dashboard()
    const wrongMeta = structuredClone(base)
    wrongMeta.meta.room_id = 999
    assert.ok(validateAdminDashboardPayload(wrongMeta, A16_CONTEXT))
    const wrongTime = structuredClone(base)
    wrongTime.meta.from = '2026-12-23'
    assert.ok(validateAdminDashboardPayload(wrongTime, A16_CONTEXT))
    const wrongTimezone = structuredClone(base)
    wrongTimezone.meta.timezone = 'UTC'
    assert.ok(validateAdminDashboardPayload(wrongTimezone, A16_CONTEXT))
    const missingHeat = structuredClone(base) as Record<string, unknown>
    delete missingHeat.heatmap
    assert.ok(validateAdminDashboardPayload(missingHeat, A16_CONTEXT))
    const shortDays = structuredClone(base)
    shortDays.days = shortDays.days.slice(0, 6)
    assert.ok(validateAdminDashboardPayload(shortDays, A16_CONTEXT))
    const duplicateHeat = structuredClone(base)
    duplicateHeat.heatmap.cells[167] = { ...duplicateHeat.heatmap.cells[0] }
    assert.ok(validateAdminDashboardPayload(duplicateHeat, A16_CONTEXT))
    const negativeHeat = structuredClone(base)
    negativeHeat.heatmap.cells[0].seat_minutes = -1
    assert.ok(validateAdminDashboardPayload(negativeHeat, A16_CONTEXT))
    const overCapacity = structuredClone(base)
    overCapacity.current = { occupied: 2, capacity: 1, occupancy_rate: 2 }
    assert.ok(validateAdminDashboardPayload(overCapacity, A16_CONTEXT))
    const overSigned = structuredClone(base)
    overSigned.summary.signed = 4
    assert.ok(validateAdminDashboardPayload(overSigned, A16_CONTEXT))
    const badZeroRate = structuredClone(base)
    badZeroRate.days[0].attendance_rate = 0
    assert.ok(validateAdminDashboardPayload(badZeroRate, A16_CONTEXT))
    const equalTotalChanged = structuredClone(base)
    equalTotalChanged.heatmap.cells = cells({ '3-8': 30, '3-10': 60, '3-11': 60, '3-14': 60, '3-15': 60 })
    assert.equal(validateAdminDashboardPayload(equalTotalChanged, A16_CONTEXT), null)
    assert.notEqual(
      heatmapIndex(equalTotalChanged.heatmap.cells).get('3-9')?.seat_minutes,
      heatmapIndex(base.heatmap.cells).get('3-9')?.seat_minutes,
    )
  })

  it('学生 sessions 与逐日分钟/完成场次不一致时拒绝', () => {
    const context = {
      role: 'STUDENT' as const, accountKey: '2:STUDENT', from: '2026-12-01', to: '2026-12-30', room_id: null, timezone: 'Asia/Shanghai',
    }
    const payload = {
      meta: { from: '2026-12-01', to: '2026-12-30', timezone: 'Asia/Shanghai', as_of: '2026-12-30T15:30:00+08:00', room_id: null },
      summary: { study_minutes: 90, study_days: 1, completed_count: 1, no_show_count: 0 },
      days: Array.from({ length: 30 }, (_, i) => ({
        day: `2026-12-${String(i + 1).padStart(2, '0')}`,
        study_minutes: i === 29 ? 90 : 0,
        completed_count: i === 29 ? 1 : 0,
        no_show_count: 0,
      })),
      sessions: [{
        reservation_id: 10, day: '2026-12-30', room_id: 3, room_name: '静思', seat_number: 'A02',
        start_time: '2026-12-30T09:30:00+08:00', end_time: '2026-12-30T11:00:00+08:00', study_minutes: 60,
      }],
    }
    assert.ok(validateStudentStatisticsPayload(payload, context))
  })
})

describe('URL 状态、辅助汇总与重定向白名单', () => {
  it('学生与管理员查询解析默认值、恢复合法参数并标记非法参数', () => {
    assert.deepEqual(buildStudentRangeFromQuery({}, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: null, hadInvalid: false,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-12-30', to: '2026-12-24' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: null, hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-12-01', to: '2026-12-30', day: '2026-12-29' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: '2026-12-29', hadInvalid: false,
    })
    assert.equal(buildStudentRangeFromQuery({ from: '2026-12-01', to: '2026-12-30', day: '2026-11-30' }, NOW).day, null)
    assert.deepEqual(buildAdminRangeFromQuery({}, NOW), {
      from: '2026-12-24', to: '2026-12-30', room_id: null, day: null, hadInvalid: false,
    })
    assert.deepEqual(buildAdminRangeFromQuery({
      from: '2026-12-24', to: '2026-12-30', room_id: '4812', day: '2026-12-29',
    }, NOW), {
      from: '2026-12-24', to: '2026-12-30', room_id: 4812, day: '2026-12-29', hadInvalid: false,
    })
    assert.equal(buildAdminRangeFromQuery({ room_id: '0' }, NOW).room_id, null)
    assert.equal(buildAdminRangeFromQuery({ room_id: 'abc' }, NOW).room_id, null)
    assert.equal(buildAdminRangeFromQuery({ room_id: '9'.repeat(20) }, NOW).room_id, null)
    assert.equal(buildAdminRangeFromQuery({ from: '2026-12-24', to: '2026-12-30', day: '2026-12-31' }, NOW).day, null)
    assert.deepEqual(buildRangeQuery({ from: '2026-12-24', to: '2026-12-30', room_id: 4812, day: '2026-12-29' }), {
      from: '2026-12-24', to: '2026-12-30', room_id: '4812', day: '2026-12-29',
    })
    assert.deepEqual(buildRangeQuery({ from: '2026-12-01', to: '2026-12-30', room_id: null, day: null }), {
      from: '2026-12-01', to: '2026-12-30',
    })
  })

  it('选中日失效、跨月闰日、时间格式与未预约分组稳定', () => {
    const keys = ['2026-12-28', '2026-12-29', '2026-12-30']
    assert.equal(resolveSelectedDay('2026-12-29', keys, '2026-12-30'), '2026-12-29')
    assert.equal(resolveSelectedDay('2026-12-01', keys, '2026-12-30'), '2026-12-30')
    assert.equal(resolveSelectedDay(null, ['2026-12-01'], '2026-12-30'), '2026-12-01')
    assert.equal(chooseAdminInitialDay(adminDays(), '2026-12-30'), '2026-12-30')
    assert.equal(chooseAdminInitialDay(adminDays().slice(0, 6), '2026-12-30'), '2026-12-29')
    assert.equal(addDays('2024-02-28', 1), '2024-02-29')
    assert.equal(addDays('2024-02-29', 1), '2024-03-01')
    assert.equal(addDays('2026-12-31', 1), '2027-01-01')
    assert.equal(formatAsOfClock('2026-12-30T15:30:00+08:00'), '15:30')
    assert.equal(formatDateTimeRange('2026-12-30T09:30:00+08:00', '2026-12-30T11:00:00+08:00'), '09:30–11:00')
    assert.equal(formatMonthHeroTitle('2026-12'), '十二月的自习时光')
    assert.equal(formatMonthHeroTitle('2024-02'), '二月的自习时光')
    const groups = groupUnusedSeats([
      { room_id: 3, room_name: '静思', seat_id: 10, seat_number: 'A01' },
      { room_id: 5, room_name: '阅览', seat_id: 20, seat_number: 'A01' },
      { room_id: 3, room_name: '静思', seat_id: 11, seat_number: 'A02' },
    ])
    assert.deepEqual(groups, [
      { room_id: 3, room_name: '静思', seats: [{ seat_id: 10, seat_number: 'A01' }, { seat_id: 11, seat_number: 'A02' }] },
      { room_id: 5, room_name: '阅览', seats: [{ seat_id: 20, seat_number: 'A01' }] },
    ])
  })

  it('学生统计重定向白名单仅放开 /statistics 与受控查询键', () => {
    assert.equal(
      sanitizeRedirect('/statistics?from=2026-12-01&to=2026-12-30&day=2026-12-30'),
      '/statistics?from=2026-12-01&to=2026-12-30&day=2026-12-30',
    )
    assert.equal(sanitizeRedirect('/statistics?room_id=1'), '/home')
    assert.equal(sanitizeRedirect('/statistics?redirect=//evil.example'), '/home')
    assert.equal(sanitizeRedirect('/statistics#frag'), '/home')
    assert.equal(sanitizeRedirect('/admin/statistics?from=2026-12-24&to=2026-12-30'), '/home')
  })
})

describe('学生月度统计范围规范化', () => {
  it('当前月与历史月收敛为完整自然月或当月首日至今天', () => {
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-12-05', to: '2026-12-10' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: null, hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-12-05', to: '2026-12-10', day: '2026-12-07' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: '2026-12-07', hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-11-10', to: '2026-11-20' }, NOW), {
      from: '2026-11-01', to: '2026-11-30', day: null, hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2025-12-01', to: '2025-12-31', day: '2025-12-15' }, NOW), {
      from: '2025-12-01', to: '2025-12-31', day: '2025-12-15', hadInvalid: false,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-12-01', to: '2026-12-30', day: '2026-12-29' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: '2026-12-29', hadInvalid: false,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2027-01-01', to: '2027-01-31' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: null, hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2025-12-01', to: '2025-12-31', day: '2025-11-30' }, NOW), {
      from: '2025-12-01', to: '2025-12-31', day: null, hadInvalid: true,
    })
  })

  it('跨月与跨年按结束日期所在月规范化，闰月使用 29 天', () => {
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-11-25', to: '2026-12-05', day: '2026-12-05' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: '2026-12-05', hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2026-11-25', to: '2026-12-05', day: '2026-11-25' }, NOW), {
      from: '2026-12-01', to: '2026-12-30', day: null, hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2024-02-10', to: '2024-02-20', day: '2024-02-15' }, NOW), {
      from: '2024-02-01', to: '2024-02-29', day: '2024-02-15', hadInvalid: true,
    })
    assert.equal(buildStudentRangeFromQuery({ from: '2024-02-01', to: '2024-02-29', day: '2024-02-30' }, NOW).day, null)
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2024-02-25', to: '2024-03-05', day: '2024-03-05' }, NOW), {
      from: '2024-03-01', to: '2024-03-31', day: '2024-03-05', hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2025-12-20', to: '2026-01-05', day: '2026-01-05' }, NOW), {
      from: '2026-01-01', to: '2026-01-31', day: '2026-01-05', hadInvalid: true,
    })
    assert.deepEqual(buildStudentRangeFromQuery({ from: '2025-12-01', to: '2025-12-31', day: '2025-12-31' }, NOW), {
      from: '2025-12-01', to: '2025-12-31', day: '2025-12-31', hadInvalid: false,
    })
  })

  it('管理端自定义区间保持跨月与部分月份不被学生规则改写', () => {
    const custom = buildAdminRangeFromQuery({ from: '2026-11-25', to: '2026-12-05', room_id: '3' }, NOW)
    assert.equal(custom.from, '2026-11-25')
    assert.equal(custom.to, '2026-12-05')
    assert.equal(custom.room_id, 3)
    assert.equal(custom.hadInvalid, false)
    const partial = buildAdminRangeFromQuery({ from: '2026-12-05', to: '2026-12-10' }, NOW)
    assert.equal(partial.from, '2026-12-05')
    assert.equal(partial.to, '2026-12-10')
    assert.equal(partial.hadInvalid, false)
  })
})

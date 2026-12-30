<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import AdminConflictList from '../../components/AdminConflictList.vue'
import AdminPagination from '../../components/AdminPagination.vue'
import MapZoomControls from '../../components/MapZoomControls.vue'
import RoomScene from '../../components/RoomScene.vue'
import SeatMap, { type MapDoor } from '../../components/SeatMap.vue'
import {
  cancelAdminReservation, createAdminClosure, fetchAdminClosures, fetchAdminRoomDetail,
  patchAdminRoom, patchAdminSeat, putAdminSchedule,
  type AdminClosure, type AdminReservation, type AdminRoomDetail, type AdminSeatStatus,
  type AdminScheduleDay, type AdminRoomStatus,
} from '../../api/admin'
import { ApiError, type AdminConflict } from '../../api/client'
import { useAuth } from '../../stores/auth'
import { bumpAdminDataVersion, getAdminStorage, refreshPendingIntent } from '../../stores/admin'
import {
  WEEKDAY_LABELS, errorMessage, formatShanghaiDateTime, formatShanghaiTime, formatStaleFields,
  scheduleInputFromDays, shanghaiDateTimeToISO, statusLabel, summarizeConflicts, todayShanghaiDate,
  weekdayLabel, type ConflictSummary,
} from '../../lib/adminFormat'
import { COMPACT_LAYOUT_METRICS, DESKTOP_LAYOUT_METRICS, buildSeatLayout } from '../../lib/seatLayout'
import { zoomIn, zoomOut } from '../../lib/viewport'
import { clearAdminIntent, prepareFailureMessage } from '../../lib/adminIntent'
import { WriteGate, classifyApiFailure } from '../../lib/adminConsistency'
import { fetchAdminRoomActiveReservations, prepareAdminIntent } from '../../lib/adminRecovery'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const roomId = computed(() => Number(route.params.id))
const detail = ref<AdminRoomDetail | null>(null)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const tab = ref<'seats' | 'schedule' | 'closures'>('seats')
const selectedSeatId = ref<number | null>(null)
const zoom = ref(1)
const compact = ref(false)
let mediaQuery: MediaQueryList | null = null
const activeReservations = ref<AdminReservation[]>([])
const activeLoading = ref(false)
const activeError = ref('')

const gates = {
  seat: new WriteGate(),
  room: new WriteGate(),
  schedule: new WriteGate(),
  closure: new WriteGate(),
  cancel: new WriteGate(),
}

const seatDraft = reactive({
  open: false, seatId: 0, target: 'MAINTENANCE' as AdminSeatStatus,
  reason: '', error: '', busy: false, stale: null as Record<string, unknown> | null,
})
const roomDraft = reactive({
  open: false, target: 'DISABLED' as AdminRoomStatus, reason: '', error: '', busy: false,
  stale: null as Record<string, unknown> | null,
})
const scheduleDraft = reactive({
  open: false, weekday: 1, closed: false, openTime: '08:00', closeTime: '22:00',
  expected: null as { open_time: string; close_time: string } | null,
  reason: '', error: '', busy: false, stale: null as Record<string, unknown> | null,
})
const closureDraft = reactive({
  open: false, startDate: todayShanghaiDate(), startTime: '14:00', endDate: todayShanghaiDate(),
  endTime: '16:00', reason: '', error: '', busy: false,
})
const cancelDraft = reactive({
  open: false, reservationId: 0, seatNumber: '', status: 'BOOKED', startTime: '', endTime: '',
  reason: '', error: '', busy: false,
})

type ConflictSource = 'seat' | 'room' | 'schedule' | 'closure'
interface ConflictContext {
  summary: ConflictSummary
  source: ConflictSource
  seatId?: number
  targetStatus?: AdminSeatStatus
  roomTarget?: AdminRoomStatus
  weekday?: number
  closed?: boolean
  openTime?: string
  closeTime?: string
  expected?: { open_time: string; close_time: string } | null
  startDate?: string
  startTime?: string
  endDate?: string
  endTime?: string
  reason: string
}
const conflict = ref<ConflictContext | null>(null)
const conflictOpen = ref(false)

const closureFilters = reactive({ from: '', to: '' })
const closurePage = ref(1)
const closures = ref<AdminClosure[]>([])
const closuresTotal = ref(0)
const closuresLoading = ref(false)
const closuresError = ref('')

const schedules = computed(() => scheduleInputFromDays(detail.value?.schedules ?? []))
const selectedSeat = computed(() => detail.value?.seats.find((seat) => seat.id === selectedSeatId.value) ?? null)
const selectedReservations = computed(() => activeReservations.value.filter((item) => item.seat_id === selectedSeatId.value))
const busySeatIds = computed(() => new Set(activeReservations.value.map((item) => item.seat_id)))
const mapSeats = computed(() => (detail.value?.seats ?? []).map((seat) => ({ ...seat, available: false })))
const layout = computed(() => buildSeatLayout(
  detail.value?.seats ?? [], compact.value ? COMPACT_LAYOUT_METRICS : DESKTOP_LAYOUT_METRICS,
))
const emptyFilters = { power: false, window: false, quiet: false }
const emptyOwn = new Set<number>()
const door = computed<MapDoor | null>(() => {
  const raw = detail.value?.layout_config?.door
  return raw === 'top' || raw === 'bottom' || raw === 'left' || raw === 'right' ? raw : null
})
const selectedFacilities = computed(() => {
  const seat = selectedSeat.value
  if (!seat) return []
  const tags: string[] = []
  if (seat.has_power) tags.push('电源')
  if (seat.is_window) tags.push('靠窗')
  if (seat.is_quiet) tags.push('安静')
  return tags
})

async function loadActive() {
  activeLoading.value = true
  activeError.value = ''
  try {
    activeReservations.value = await fetchAdminRoomActiveReservations(roomId.value)
  } catch (err) {
    activeError.value = errorMessage(err)
  } finally {
    activeLoading.value = false
  }
}

async function loadRoom(preserveSelection = true) {
  loading.value = true
  error.value = ''
  try {
    const result = await fetchAdminRoomDetail(roomId.value)
    detail.value = result
    if (!preserveSelection || selectedSeatId.value === null || !result.seats.some((seat) => seat.id === selectedSeatId.value)) {
      selectedSeatId.value = result.seats[0]?.id ?? null
    }
    const rawTab = String(route.query.tab ?? '')
    if (rawTab === 'schedule' || rawTab === 'closures' || rawTab === 'seats') tab.value = rawTab
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

async function refreshAll() {
  await Promise.all([loadRoom(true), loadActive()])
  if (tab.value === 'closures') await loadClosures()
}

function switchTab(next: 'seats' | 'schedule' | 'closures') {
  tab.value = next
  void router.replace({ query: { ...route.query, tab: next } })
  if (next === 'closures') void loadClosures()
}

function selectSeat(seatId: number) {
  selectedSeatId.value = seatId
}

function openSeatDialog(target: AdminSeatStatus, preserve = false) {
  const seat = selectedSeat.value
  if (!seat) return
  if (!preserve) {
    seatDraft.seatId = seat.id
    seatDraft.target = target
    seatDraft.reason = ''
  } else {
    seatDraft.seatId = seat.id
    seatDraft.target = target
  }
  seatDraft.error = ''
  seatDraft.stale = null
  seatDraft.open = true
  conflictOpen.value = false
}

async function submitSeat() {
  if (seatDraft.busy) return
  const seat = detail.value?.seats.find((item) => item.id === seatDraft.seatId)
  if (!seat) { seatDraft.error = '座位不存在，请刷新后重试'; return }
  const snapshot = {
    roomId: roomId.value,
    seatId: seat.id,
    seatNumber: seat.seat_number,
    expectedStatus: seat.status,
    targetStatus: seatDraft.target,
    reason: seatDraft.reason.trim(),
  }
  if (!snapshot.reason) { seatDraft.error = '请填写操作原因'; return }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { seatDraft.error = '当前账号无权执行该操作'; return }
  const key = `seat-${snapshot.seatId}`
  if (!gates.seat.tryBegin(key)) return
  seatDraft.busy = true
  seatDraft.error = ''
  seatDraft.stale = null
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'seat-status', {
    roomId: snapshot.roomId, seatId: snapshot.seatId,
    expectedStatus: snapshot.expectedStatus, targetStatus: snapshot.targetStatus,
  })
  if (!prepared.ok) {
    gates.seat.end(key)
    seatDraft.busy = false
    seatDraft.error = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await patchAdminSeat(snapshot.seatId, {
      changes: { status: snapshot.targetStatus },
      expected: { status: snapshot.expectedStatus },
      reason: snapshot.reason,
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    seatDraft.open = false
    notice.value = `座位 ${snapshot.seatNumber} 已更新为${statusLabel(snapshot.targetStatus)}。`
    bumpAdminDataVersion()
    await refreshAll()
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.kind === 'conflict' || failure.kind === 'stale' || failure.phase !== 'unknown') {
      clearAdminIntent(storage, intent.userId, intent.id)
    }
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    if (failure.kind === 'conflict' && err instanceof ApiError) {
      conflict.value = {
        summary: summarizeConflicts(err), source: 'seat', seatId: snapshot.seatId,
        targetStatus: snapshot.targetStatus, reason: snapshot.reason,
      }
      seatDraft.open = false
      conflictOpen.value = true
    } else if (failure.kind === 'stale' && err instanceof ApiError) {
      seatDraft.stale = err.current ?? {}
      seatDraft.error = '资源已被其他操作修改，草稿已保留，请核对最新值后重新确认。'
      await Promise.all([loadRoom(true), loadActive()])
    } else {
      seatDraft.error = failure.phase === 'unknown'
        ? '写入结果未知，已保留待核对意图；系统不会自动重发写入，请稍后通过只读查询核对。'
        : failure.message
      refreshPendingIntent()
    }
  } finally {
    gates.seat.end(key)
    seatDraft.busy = false
  }
}

function openRoomDialog() {
  if (!detail.value) return
  roomDraft.target = detail.value.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE'
  roomDraft.reason = ''
  roomDraft.error = ''
  roomDraft.stale = null
  roomDraft.open = true
  conflictOpen.value = false
}

async function submitRoom() {
  if (roomDraft.busy || !detail.value) return
  const snapshot = {
    roomId: roomId.value,
    expectedStatus: detail.value.status,
    targetStatus: roomDraft.target,
    reason: roomDraft.reason.trim(),
  }
  if (!snapshot.reason) { roomDraft.error = '请填写操作原因'; return }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { roomDraft.error = '当前账号无权执行该操作'; return }
  const key = `room-${snapshot.roomId}`
  if (!gates.room.tryBegin(key)) return
  roomDraft.busy = true
  roomDraft.error = ''
  roomDraft.stale = null
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'room-status', {
    roomId: snapshot.roomId, expectedStatus: snapshot.expectedStatus, targetStatus: snapshot.targetStatus,
  })
  if (!prepared.ok) {
    gates.room.end(key)
    roomDraft.busy = false
    roomDraft.error = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await patchAdminRoom(snapshot.roomId, {
      changes: { status: snapshot.targetStatus },
      expected: { status: snapshot.expectedStatus },
      reason: snapshot.reason,
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    roomDraft.open = false
    notice.value = `空间已${snapshot.targetStatus === 'DISABLED' ? '停用' : '启用'}，已重新读取空间状态。`
    bumpAdminDataVersion()
    await refreshAll()
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.kind === 'conflict' || failure.kind === 'stale' || failure.phase !== 'unknown') {
      clearAdminIntent(storage, intent.userId, intent.id)
    }
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    if (failure.kind === 'conflict' && err instanceof ApiError) {
      conflict.value = {
        summary: summarizeConflicts(err), source: 'room', roomTarget: snapshot.targetStatus, reason: snapshot.reason,
      }
      roomDraft.open = false
      conflictOpen.value = true
    } else if (failure.kind === 'stale' && err instanceof ApiError) {
      roomDraft.stale = err.current ?? {}
      roomDraft.error = '空间状态已被其他操作修改，草稿已保留，请核对最新值后重新确认。'
      await refreshAll()
    } else {
      roomDraft.error = failure.phase === 'unknown'
        ? '写入结果未知，已保留待核对意图；系统不会自动重发写入。'
        : failure.message
      refreshPendingIntent()
    }
  } finally {
    gates.room.end(key)
    roomDraft.busy = false
  }
}

function openScheduleDialog(weekday: number, preserve = false) {
  const current = schedules.value[weekday]
  if (!preserve) {
    scheduleDraft.weekday = weekday
    scheduleDraft.closed = current === null
    scheduleDraft.openTime = current?.open ?? '08:00'
    scheduleDraft.closeTime = current?.close ?? '22:00'
    scheduleDraft.reason = ''
    scheduleDraft.expected = current ? { open_time: current.open, close_time: current.close } : null
  }
  scheduleDraft.error = ''
  scheduleDraft.stale = null
  scheduleDraft.open = true
  conflictOpen.value = false
}

async function submitSchedule() {
  if (scheduleDraft.busy) return
  const snapshot = {
    roomId: roomId.value,
    weekday: scheduleDraft.weekday,
    expected: scheduleDraft.expected ? { ...scheduleDraft.expected } : null,
    closed: scheduleDraft.closed,
    openTime: scheduleDraft.openTime,
    closeTime: scheduleDraft.closeTime,
    reason: scheduleDraft.reason.trim(),
    schedule: scheduleDraft.closed ? null : { open_time: scheduleDraft.openTime, close_time: scheduleDraft.closeTime },
  }
  if (!snapshot.reason) { scheduleDraft.error = '请填写操作原因'; return }
  if (!snapshot.closed && snapshot.openTime >= snapshot.closeTime) {
    scheduleDraft.error = '关闭时间必须晚于开放时间'
    return
  }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { scheduleDraft.error = '当前账号无权执行该操作'; return }
  const key = `schedule-${snapshot.roomId}-${snapshot.weekday}`
  if (!gates.schedule.tryBegin(key)) return
  scheduleDraft.busy = true
  scheduleDraft.error = ''
  scheduleDraft.stale = null
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'schedule', {
    roomId: snapshot.roomId, weekday: snapshot.weekday,
    expectedOpen: snapshot.expected?.open_time ?? '',
    expectedClose: snapshot.expected?.close_time ?? '',
    targetOpen: snapshot.schedule?.open_time ?? '',
    targetClose: snapshot.schedule?.close_time ?? '',
  })
  if (!prepared.ok) {
    gates.schedule.end(key)
    scheduleDraft.busy = false
    scheduleDraft.error = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await putAdminSchedule(snapshot.roomId, snapshot.weekday, {
      expected: snapshot.expected, schedule: snapshot.schedule, reason: snapshot.reason,
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    scheduleDraft.open = false
    notice.value = `${weekdayLabel(snapshot.weekday)}开放计划已更新，已重新读取七日计划。`
    bumpAdminDataVersion()
    await refreshAll()
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.kind === 'conflict' || failure.kind === 'stale' || failure.phase !== 'unknown') {
      clearAdminIntent(storage, intent.userId, intent.id)
    }
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    if (failure.kind === 'conflict' && err instanceof ApiError) {
      conflict.value = {
        summary: summarizeConflicts(err), source: 'schedule', weekday: snapshot.weekday,
        closed: snapshot.closed, openTime: snapshot.openTime, closeTime: snapshot.closeTime,
        expected: snapshot.expected, reason: snapshot.reason,
      }
      scheduleDraft.open = false
      conflictOpen.value = true
    } else if (failure.kind === 'stale' && err instanceof ApiError) {
      scheduleDraft.stale = err.current ?? {}
      scheduleDraft.error = '开放计划已被其他操作修改，草稿已保留，请核对最新值后重新确认。'
      await refreshAll()
      const fresh = schedules.value[snapshot.weekday]
      scheduleDraft.expected = fresh ? { open_time: fresh.open, close_time: fresh.close } : null
    } else {
      scheduleDraft.error = failure.phase === 'unknown'
        ? '写入结果未知，已保留待核对意图；系统不会自动重发写入。'
        : failure.message
      refreshPendingIntent()
    }
  } finally {
    gates.schedule.end(key)
    scheduleDraft.busy = false
  }
}

async function loadClosures() {
  if (!detail.value) return
  closuresLoading.value = true
  closuresError.value = ''
  if ((closureFilters.from && !closureFilters.to) || (!closureFilters.from && closureFilters.to)) {
    closuresError.value = '开始日期与结束日期必须同时填写。'
    closuresLoading.value = false
    return
  }
  try {
    const result = await fetchAdminClosures(roomId.value, {
      from: closureFilters.from || undefined,
      to: closureFilters.to || undefined,
      page: closurePage.value,
      page_size: 10,
    })
    closures.value = result.items
    closuresTotal.value = result.total
  } catch (err) {
    closuresError.value = errorMessage(err)
    closures.value = []
    closuresTotal.value = 0
  } finally {
    closuresLoading.value = false
  }
}

function openClosureDialog(preserve = false) {
  if (!preserve) {
    closureDraft.startDate = todayShanghaiDate()
    closureDraft.startTime = '14:00'
    closureDraft.endDate = todayShanghaiDate()
    closureDraft.endTime = '16:00'
    closureDraft.reason = ''
  }
  closureDraft.error = ''
  closureDraft.open = true
  conflictOpen.value = false
}

async function submitClosure() {
  if (closureDraft.busy) return
  const snapshot = {
    roomId: roomId.value,
    startDate: closureDraft.startDate,
    startTime: closureDraft.startTime,
    endDate: closureDraft.endDate,
    endTime: closureDraft.endTime,
    reason: closureDraft.reason.trim(),
  }
  const startIso = shanghaiDateTimeToISO(snapshot.startDate, snapshot.startTime)
  const endIso = shanghaiDateTimeToISO(snapshot.endDate, snapshot.endTime)
  if (!startIso || !endIso) { closureDraft.error = '请填写有效的开始与结束日期时间'; return }
  if (startIso >= endIso) { closureDraft.error = '结束时间必须晚于开始时间'; return }
  if (!snapshot.reason) { closureDraft.error = '请填写操作原因'; return }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { closureDraft.error = '当前账号无权执行该操作'; return }
  const key = `closure-${snapshot.roomId}`
  if (!gates.closure.tryBegin(key)) return
  closureDraft.busy = true
  closureDraft.error = ''
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'create-closure', {
    roomId: snapshot.roomId, startTime: startIso, endTime: endIso,
  })
  if (!prepared.ok) {
    gates.closure.end(key)
    closureDraft.busy = false
    closureDraft.error = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await createAdminClosure(snapshot.roomId, {
      start_time: startIso, end_time: endIso, reason: snapshot.reason,
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    closureDraft.open = false
    notice.value = '临时闭馆已登记，已重新读取闭馆列表。'
    bumpAdminDataVersion()
    await refreshAll()
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.kind === 'conflict' || failure.kind === 'duplicate' || failure.phase !== 'unknown') {
      clearAdminIntent(storage, intent.userId, intent.id)
    }
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    if (failure.kind === 'conflict' && err instanceof ApiError) {
      conflict.value = {
        summary: summarizeConflicts(err), source: 'closure',
        startDate: snapshot.startDate, startTime: snapshot.startTime,
        endDate: snapshot.endDate, endTime: snapshot.endTime, reason: snapshot.reason,
      }
      closureDraft.open = false
      conflictOpen.value = true
    } else if (failure.kind === 'duplicate' && err instanceof ApiError) {
      closureDraft.error = err.existing_id
        ? `${failure.message} 已存在闭馆 #${err.existing_id}，请核对区间列表。`
        : failure.message
    } else {
      closureDraft.error = failure.phase === 'unknown'
        ? '写入结果未知，已保留待核对意图；系统不会自动重发写入。'
        : failure.message
      refreshPendingIntent()
    }
  } finally {
    gates.closure.end(key)
    closureDraft.busy = false
  }
}

function openCancelDialog(reservation: {
  reservation_id: number; seat_number: string; status: string; start_time: string; end_time: string
}) {
  cancelDraft.reservationId = reservation.reservation_id
  cancelDraft.seatNumber = reservation.seat_number
  cancelDraft.status = reservation.status
  cancelDraft.startTime = reservation.start_time
  cancelDraft.endTime = reservation.end_time
  cancelDraft.reason = ''
  cancelDraft.error = ''
  cancelDraft.open = true
  conflictOpen.value = false
}

function openCancelFromSeatReservation(item: AdminReservation) {
  openCancelDialog({
    reservation_id: item.id, seat_number: item.seat_number, status: item.status,
    start_time: item.start_time, end_time: item.end_time,
  })
}

function openCancelFromConflict(item: AdminConflict) {
  openCancelDialog(item)
}

function reopenSourceDialog() {
  const current = conflict.value
  if (!current) return
  if (current.source === 'seat') {
    selectedSeatId.value = current.seatId ?? selectedSeatId.value
    seatDraft.seatId = current.seatId ?? 0
    seatDraft.target = current.targetStatus ?? 'MAINTENANCE'
    seatDraft.reason = current.reason
    seatDraft.open = true
    seatDraft.error = ''
  } else if (current.source === 'room') {
    roomDraft.target = current.roomTarget ?? 'DISABLED'
    roomDraft.reason = current.reason
    roomDraft.open = true
    roomDraft.error = ''
  } else if (current.source === 'schedule') {
    scheduleDraft.weekday = current.weekday ?? 1
    scheduleDraft.closed = Boolean(current.closed)
    scheduleDraft.openTime = current.openTime ?? '08:00'
    scheduleDraft.closeTime = current.closeTime ?? '22:00'
    scheduleDraft.expected = current.expected ?? null
    scheduleDraft.reason = current.reason
    scheduleDraft.open = true
    scheduleDraft.error = ''
  } else {
    closureDraft.startDate = current.startDate ?? todayShanghaiDate()
    closureDraft.startTime = current.startTime ?? '14:00'
    closureDraft.endDate = current.endDate ?? todayShanghaiDate()
    closureDraft.endTime = current.endTime ?? '16:00'
    closureDraft.reason = current.reason
    closureDraft.open = true
    closureDraft.error = ''
  }
}

function returnFromConflict() {
  conflictOpen.value = false
  reopenSourceDialog()
}

function closeConflict() {
  conflictOpen.value = false
}

async function submitCancel() {
  if (cancelDraft.busy) return
  const snapshot = {
    roomId: roomId.value,
    reservationId: cancelDraft.reservationId,
    reason: cancelDraft.reason.trim(),
  }
  if (!snapshot.reason) { cancelDraft.error = '请填写操作原因'; return }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { cancelDraft.error = '当前账号无权执行该操作'; return }
  const key = `cancel-${snapshot.reservationId}`
  if (!gates.cancel.tryBegin(key)) return
  cancelDraft.busy = true
  cancelDraft.error = ''
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'cancel-reservation', {
    reservationId: snapshot.reservationId, expectedStatus: 'BOOKED', roomId: snapshot.roomId,
  })
  if (!prepared.ok) {
    gates.cancel.end(key)
    cancelDraft.busy = false
    cancelDraft.error = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await cancelAdminReservation(snapshot.reservationId, {
      reason: snapshot.reason, expected_status: 'BOOKED',
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    cancelDraft.open = false
    bumpAdminDataVersion()
    await refreshAll()
    if (conflict.value) {
      notice.value = `预约 #${snapshot.reservationId} 已管理取消；原维护操作尚未保存，请重新确认。`
      reopenSourceDialog()
      conflict.value = null
    } else {
      notice.value = `预约 #${snapshot.reservationId} 已管理取消，已重新读取预约与空间状态。`
    }
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.kind === 'state-conflict' || failure.phase !== 'unknown') {
      clearAdminIntent(storage, intent.userId, intent.id)
    }
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    cancelDraft.error = failure.phase === 'unknown'
      ? '写入结果未知，已保留待核对意图；请通过只读查询核对，系统不会自动重发。'
      : failure.message
    refreshPendingIntent()
    if (failure.kind === 'state-conflict') await refreshAll()
  } finally {
    gates.cancel.end(key)
    cancelDraft.busy = false
  }
}

function closeCancelDialog() {
  cancelDraft.open = false
  if (conflict.value) conflictOpen.value = true
}

function viewRelatedReservations() {
  void router.push({ path: '/admin/reservations', query: { room_id: String(roomId.value) } })
}

watch(() => route.params.id, () => {
  selectedSeatId.value = null
  conflict.value = null
  conflictOpen.value = false
  void refreshAll()
})

function syncCompact() {
  compact.value = typeof window !== 'undefined' && window.matchMedia('(max-width: 820px)').matches
}

onMounted(() => {
  syncCompact()
  if (typeof window !== 'undefined') {
    mediaQuery = window.matchMedia('(max-width: 820px)')
    mediaQuery.addEventListener('change', syncCompact)
  }
  void refreshAll()
})
onBeforeUnmount(() => {
  mediaQuery?.removeEventListener('change', syncCompact)
})
</script>

<template>
  <div>
    <p v-if="loading && !detail" class="admin-empty" role="status">正在加载房间详情…</p>
    <div v-else-if="error && !detail" class="admin-notice admin-notice--danger" role="alert">
      {{ error }}
      <button type="button" class="admin-btn admin-btn--link" @click="loadRoom(false)">重新加载</button>
    </div>
    <template v-else-if="detail">
      <button type="button" class="admin-btn admin-btn--link admin-back-link" style="background:none" @click="router.push('/admin/rooms')">← 返回空间列表</button>
      <div class="admin-page-title">
        <div>
          <h1>{{ detail.name }}</h1>
          <p>{{ detail.building }} · {{ detail.floor }} 层　/　{{ detail.seat_count }} 个座位　/　{{ detail.maintenance_count }} 座维修</p>
        </div>
        <div class="admin-inline-actions">
          <span class="admin-pill" :class="detail.status === 'ACTIVE' ? '' : 'admin-pill--gray'">{{ statusLabel(detail.status) }}</span>
          <button type="button" class="admin-btn" @click="openRoomDialog">{{ detail.status === 'ACTIVE' ? '停用空间' : '启用空间' }}</button>
        </div>
      </div>
      <p v-if="notice" class="admin-notice admin-notice--calm" role="status">{{ notice }}</p>
      <p v-if="error" class="admin-notice admin-notice--danger" role="alert">{{ error }}</p>

      <div class="admin-tabs" role="tablist" aria-label="房间配置">
        <button type="button" role="tab" class="admin-tab" :aria-selected="tab === 'seats'" :class="{ 'is-active': tab === 'seats' }" @click="switchTab('seats')">座位维护</button>
        <button type="button" role="tab" class="admin-tab" :aria-selected="tab === 'schedule'" :class="{ 'is-active': tab === 'schedule' }" @click="switchTab('schedule')">开放计划</button>
        <button type="button" role="tab" class="admin-tab" :aria-selected="tab === 'closures'" :class="{ 'is-active': tab === 'closures' }" @click="switchTab('closures')">临时闭馆</button>
      </div>

      <div v-if="tab === 'seats'" class="admin-room-layout">
        <section class="admin-box admin-map-panel">
          <div class="admin-section-head">
            <h2>座位平面图</h2>
            <span class="admin-pill" :class="detail.status === 'ACTIVE' ? '' : 'admin-pill--gray'">{{ statusLabel(detail.status) }}</span>
          </div>
          <p v-if="mapSeats.length === 0" class="admin-empty">该空间暂无座位</p>
          <template v-else>
            <SeatMap
              :seats="mapSeats"
              :layout="layout"
              :selected-id="selectedSeatId"
              :filters="emptyFilters"
              :own-seat-ids="emptyOwn"
              :zoom="zoom"
              :room-name="detail.name"
              :door="door"
              variant="admin"
              :busy-seat-ids="busySeatIds"
              @toggle="selectSeat"
            />
            <MapZoomControls :zoom="zoom" @zoom-in="zoom = zoomIn(zoom)" @zoom-out="zoom = zoomOut(zoom)" @reset="zoom = 1" />
            <div class="admin-legend" aria-label="座位图例">
              <span class="is-active"><i></i>正常可选维护</span>
              <span class="is-busy"><i></i>存在有效预约</span>
              <span class="is-maint"><i></i>维修</span>
              <span class="is-off"><i></i>停用</span>
              <span>高亮双框为当前选中</span>
            </div>
          </template>
          <p v-if="activeError" class="admin-error-text" role="alert">有效预约读取失败：{{ activeError }} <button type="button" class="admin-btn admin-btn--link" @click="loadActive">重试</button></p>
        </section>

        <section class="admin-box admin-seat-panel">
          <template v-if="selectedSeat">
            <div class="room-art"><RoomScene :name="detail.name" /></div>
            <div class="admin-seat-title">
              <span class="big">{{ selectedSeat.seat_number }}</span>
              <span class="admin-pill" :class="selectedSeat.status === 'ACTIVE' ? '' : selectedSeat.status === 'DISABLED' ? 'admin-pill--gray' : 'admin-pill--amber'">{{ statusLabel(selectedSeat.status) }}</span>
            </div>
            <p class="admin-sub">座位维护 / {{ detail.name }} · {{ selectedFacilities.length ? selectedFacilities.join(' · ') : '基础设施' }}</p>
            <dl class="admin-kv">
              <dt>朝向</dt><dd>{{ selectedSeat.rotation }}°</dd>
              <dt>坐标</dt><dd>({{ selectedSeat.position_x }}, {{ selectedSeat.position_y }})</dd>
              <dt>有效预约</dt><dd>{{ activeLoading ? '读取中…' : `${selectedReservations.length} 条` }}</dd>
            </dl>
            <p v-if="selectedReservations.length" class="admin-notice">存在有效预约时变更会被拒绝；已签到记录不可强制取消，请等待学习结束或调整时段。</p>
            <div v-if="selectedReservations.length" class="admin-conflicts">
              <div v-for="item in selectedReservations" :key="item.id" class="admin-conflict-row">
                <div>
                  <b>{{ formatShanghaiTime(item.start_time) }} – {{ formatShanghaiTime(item.end_time) }}</b>
                  <small class="admin-sub">预约 #{{ item.id }} · {{ statusLabel(item.status) }} · {{ item.real_name }}</small>
                </div>
                <button v-if="item.status === 'BOOKED'" type="button" class="admin-btn" @click="openCancelFromSeatReservation(item)">管理取消</button>
                <span v-else class="admin-sub">已签到，不可强制取消</span>
              </div>
            </div>
            <div class="admin-actions-stack">
              <button v-if="selectedSeat.status !== 'ACTIVE'" type="button" class="admin-btn admin-btn--primary" @click="openSeatDialog('ACTIVE')">恢复正常</button>
              <button v-if="selectedSeat.status !== 'MAINTENANCE'" type="button" class="admin-btn" :class="{ 'admin-btn--primary': selectedSeat.status === 'ACTIVE' }" @click="openSeatDialog('MAINTENANCE')">设为维修</button>
              <button v-if="selectedSeat.status !== 'DISABLED'" type="button" class="admin-btn" :class="{ 'admin-btn--danger': selectedSeat.status === 'MAINTENANCE' }" @click="openSeatDialog('DISABLED')">停用座位</button>
            </div>
          </template>
          <p v-else class="admin-empty">请在座位平面图中选择一个座位</p>
        </section>
      </div>

      <section v-else-if="tab === 'schedule'" class="admin-box">
        <div class="admin-section-head">
          <h2>每周开放时间</h2>
          <span class="admin-sub">未设置的日期表示当天不开放；保存时会重新检查受影响日期的有效预约。</span>
        </div>
        <div v-for="weekday in 7" :key="weekday" class="admin-schedule-row">
          <b>{{ weekdayLabel(weekday) }}</b>
          <span v-if="schedules[weekday]" class="num">{{ schedules[weekday]?.open }} – {{ schedules[weekday]?.close }}</span>
          <span v-else class="admin-sub">未开放</span>
          <button type="button" class="admin-btn" @click="openScheduleDialog(weekday)">编辑时段</button>
        </div>
      </section>

      <section v-else class="admin-box">
        <div class="admin-section-head">
          <h2>临时闭馆</h2>
          <button type="button" class="admin-btn admin-btn--primary" @click="openClosureDialog()">＋ 新增临时闭馆</button>
        </div>
        <form class="admin-tools" @submit.prevent="closurePage = 1; loadClosures()">
          <label class="admin-sub">开始日期 <input v-model="closureFilters.from" type="date" aria-label="闭馆筛选开始日期" /></label>
          <label class="admin-sub">结束日期 <input v-model="closureFilters.to" type="date" aria-label="闭馆筛选结束日期" /></label>
          <button type="submit" class="admin-btn">筛选</button>
          <button type="button" class="admin-btn" @click="closureFilters.from = ''; closureFilters.to = ''; closurePage = 1; loadClosures()">重置</button>
        </form>
        <p v-if="closuresLoading" class="admin-empty" role="status">正在加载闭馆安排…</p>
        <div v-else-if="closuresError" class="admin-notice admin-notice--danger" role="alert">{{ closuresError }}</div>
        <p v-else-if="closures.length === 0" class="admin-empty">尚无闭馆安排。临时闭馆不会覆盖每周开放计划。</p>
        <div v-else class="admin-table-wrap">
          <table class="admin-table">
            <thead><tr><th>开始</th><th>结束</th><th>原因</th><th>编号</th></tr></thead>
            <tbody>
              <tr v-for="item in closures" :key="item.id">
                <td data-key="开始">{{ formatShanghaiDateTime(item.start_time) }}</td>
                <td data-key="结束">{{ formatShanghaiDateTime(item.end_time) }}</td>
                <td data-key="原因" class="admin-long-text">{{ item.reason }}</td>
                <td data-key="编号">#{{ item.id }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <AdminPagination :page="closurePage" :page-size="10" :total="closuresTotal" :busy="closuresLoading" @update:page="closurePage = $event; loadClosures()" />
        <p class="admin-review-note">闭馆仅支持查询与新增；修改或撤销需由其他授权流程处理。</p>
      </section>
    </template>

    <AppDialog :open="seatDraft.open" :title="`${seatDraft.target === 'ACTIVE' ? '恢复座位' : seatDraft.target === 'MAINTENANCE' ? '设为维修' : '停用座位'}`" eyebrow="座位维护" :busy="seatDraft.busy" :danger="seatDraft.target === 'DISABLED'" confirm-label="确认提交" @close="seatDraft.open = false" @confirm="submitSeat">
      <form class="admin-form" @submit.prevent="submitSeat">
        <fieldset :disabled="seatDraft.busy" style="border:0;padding:0;margin:0;min-width:0">
        <p class="admin-sub">目标：{{ detail?.seats.find((s) => s.id === seatDraft.seatId)?.seat_number }} · {{ detail?.name }}</p>
        <p class="admin-notice">保存时重新检查有效预约；如有冲突整次变更被拒绝，草稿会保留并要求再次确认。</p>
        <div v-if="seatDraft.stale" class="admin-notice admin-notice--danger" role="alert">
          最新值：{{ formatStaleFields(seatDraft.stale) }}。当前草稿已保留，请核对后重新确认。
          <button type="button" class="admin-btn admin-btn--link" :disabled="seatDraft.busy" @click="refreshAll">重新读取最新值</button>
        </div>
        <label>操作原因<textarea v-model="seatDraft.reason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="seatDraft.busy" /></label>
        </fieldset>
        <p v-if="seatDraft.error" class="admin-error-text" role="alert">{{ seatDraft.error }}</p>
      </form>
    </AppDialog>

    <AppDialog :open="roomDraft.open" :title="roomDraft.target === 'DISABLED' ? '停用空间' : '启用空间'" eyebrow="空间状态" :busy="roomDraft.busy" :danger="roomDraft.target === 'DISABLED'" confirm-label="确认提交" @close="roomDraft.open = false" @confirm="submitRoom">
      <form class="admin-form" @submit.prevent="submitRoom">
        <fieldset :disabled="roomDraft.busy" style="border:0;padding:0;margin:0;min-width:0">
        <p class="admin-sub">{{ detail?.name }} · {{ roomDraft.target === 'DISABLED' ? '停用后学生不可预约，存在有效预约时整间停用会被拒绝。' : '启用后可预约还需满足周计划、闭馆与座位状态。' }}</p>
        <div v-if="roomDraft.stale" class="admin-notice admin-notice--danger" role="alert">
          最新值：{{ formatStaleFields(roomDraft.stale) }}。
          <button type="button" class="admin-btn admin-btn--link" :disabled="roomDraft.busy" @click="refreshAll">重新读取最新值</button>
        </div>
        <label>操作原因<textarea v-model="roomDraft.reason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="roomDraft.busy" /></label>
        </fieldset>
        <p v-if="roomDraft.error" class="admin-error-text" role="alert">{{ roomDraft.error }}</p>
      </form>
    </AppDialog>

    <AppDialog :open="scheduleDraft.open" :title="`编辑${weekdayLabel(scheduleDraft.weekday)}开放计划`" eyebrow="七日计划" :busy="scheduleDraft.busy" confirm-label="确认保存" @close="scheduleDraft.open = false" @confirm="submitSchedule">
      <form class="admin-form" @submit.prevent="submitSchedule">
        <fieldset :disabled="scheduleDraft.busy" style="border:0;padding:0;margin:0;min-width:0">
        <label class="admin-inline-actions" style="font-weight:500"><input v-model="scheduleDraft.closed" type="checkbox" style="min-height:0;width:auto" :disabled="scheduleDraft.busy" /> 当天不开放</label>
        <div v-if="!scheduleDraft.closed" class="admin-form-row">
          <label>开放时间<input v-model="scheduleDraft.openTime" type="time" name="open_time" required :disabled="scheduleDraft.busy" /></label>
          <label>关闭时间<input v-model="scheduleDraft.closeTime" type="time" name="close_time" required :disabled="scheduleDraft.busy" /></label>
        </div>
        <div v-if="scheduleDraft.stale" class="admin-notice admin-notice--danger" role="alert">
          最新值：{{ formatStaleFields(scheduleDraft.stale) }}。
          <button type="button" class="admin-btn admin-btn--link" :disabled="scheduleDraft.busy" @click="refreshAll">重新读取最新值</button>
        </div>
        <label>操作原因<textarea v-model="scheduleDraft.reason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="scheduleDraft.busy" /></label>
        </fieldset>
        <p v-if="scheduleDraft.error" class="admin-error-text" role="alert">{{ scheduleDraft.error }}</p>
      </form>
    </AppDialog>

    <AppDialog :open="closureDraft.open" title="新增临时闭馆" eyebrow="临时闭馆" :busy="closureDraft.busy" confirm-label="确认登记" @close="closureDraft.open = false" @confirm="submitClosure">
      <form class="admin-form" @submit.prevent="submitClosure">
        <fieldset :disabled="closureDraft.busy" style="border:0;padding:0;margin:0;min-width:0">
        <div class="admin-form-row">
          <label>开始日期<input v-model="closureDraft.startDate" type="date" name="start_date" required :disabled="closureDraft.busy" /></label>
          <label>开始时间<input v-model="closureDraft.startTime" type="time" name="start_time" required :disabled="closureDraft.busy" /></label>
        </div>
        <div class="admin-form-row">
          <label>结束日期<input v-model="closureDraft.endDate" type="date" name="end_date" required :disabled="closureDraft.busy" /></label>
          <label>结束时间<input v-model="closureDraft.endTime" type="time" name="end_time" required :disabled="closureDraft.busy" /></label>
        </div>
        <p class="admin-notice">时间按上海时间填写；与有效预约冲突时会被拒绝，闭馆不会覆盖每周开放计划。</p>
        <label>操作原因<textarea v-model="closureDraft.reason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="closureDraft.busy" /></label>
        </fieldset>
        <p v-if="closureDraft.error" class="admin-error-text" role="alert">{{ closureDraft.error }}</p>
      </form>
    </AppDialog>

    <AppDialog :open="conflictOpen && Boolean(conflict)" title="变更未保存" eyebrow="有效预约冲突" cancel-label="返回维护页面" confirm-label="重新读取最新状态" initial-focus="first" :busy="seatDraft.busy || roomDraft.busy || scheduleDraft.busy || closureDraft.busy || cancelDraft.busy" @close="returnFromConflict" @confirm="refreshAll">
      <template v-if="conflict">
        <AdminConflictList
          :summary="conflict.summary"
          :disabled="cancelDraft.busy"
          @cancel="openCancelFromConflict"
          @view-all="viewRelatedReservations"
        />
        <p class="admin-sub" style="margin:12px 0 0">原操作草稿已保留。处理预约或调整时段后返回维护页面重新读取并再次确认；不会自动取消其他预约或自动提交维护。</p>
        <p class="admin-sub" style="margin:10px 0 0">使用“重新读取最新状态”或“返回维护页面”保留原操作草稿，再次确认前不会自动提交维护。</p>
      </template>
    </AppDialog>

    <AppDialog :open="cancelDraft.open" title="管理取消预约" eyebrow="预约处理" :busy="cancelDraft.busy" danger confirm-label="确认管理取消" @close="closeCancelDialog" @confirm="submitCancel">
      <form class="admin-form" @submit.prevent="submitCancel">
        <fieldset :disabled="cancelDraft.busy" style="border:0;padding:0;margin:0;min-width:0">
        <p><b>预约 #{{ cancelDraft.reservationId }} · {{ cancelDraft.seatNumber }}</b></p>
        <p class="admin-sub">{{ formatShanghaiTime(cancelDraft.startTime) }} – {{ formatShanghaiTime(cancelDraft.endTime) }} · {{ statusLabel(cancelDraft.status) }}</p>
        <p class="admin-notice admin-notice--danger">管理取消仅在“待签到”且当前时间早于开始后 15 分钟时允许；已签到与已完成记录不可强制取消，取消后座位释放不可撤销。</p>
        <label>操作原因<textarea v-model="cancelDraft.reason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="cancelDraft.busy" /></label>
        </fieldset>
        <p v-if="cancelDraft.error" class="admin-error-text" role="alert">{{ cancelDraft.error }}</p>
      </form>
    </AppDialog>
  </div>
</template>

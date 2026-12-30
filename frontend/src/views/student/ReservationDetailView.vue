<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { ApiError } from '../../api/client'
import { fetchReservation } from '../../api/reservations'
import type { ReservationSummary } from '../../api/types'
import AppDialog from '../../components/AppDialog.vue'
import ReservationTicket from '../../components/ReservationTicket.vue'
import StatePanel from '../../components/StatePanel.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import { canApplyRead, readStampOf, type ReservationActionKind } from '../../lib/reservationCoordinator'
import {
  currentStudyMinutes,
  extractTimeSelection,
  formatReservationDate,
  formatReservationDateTime,
  formatReservationTimeRange,
  formatStudyMinutes,
  isTerminalStatus,
  shanghaiDateTime,
  studyMinutes,
} from '../../lib/reservationState'
import type { ReservationDisplay } from '../../lib/reservationCatalog'
import { defaultSelection, selectionValidity, serializeTimeQuery } from '../../lib/timeQuery'
import { lastExploreQuery } from '../../stores/lastExplore'
import { useReservationStore } from '../../stores/reservations'

const route = useRoute()
const router = useRouter()
const {
  store,
  coordinator,
  createSubmitting,
  actionSubmitting,
  writeLocked,
  displayFor,
  loadOwnReservations,
  ensureCatalog,
} = useReservationStore()

const now = ref(new Date())
const nowMs = computed(() => now.value.getTime())
const reservation = ref<ReservationSummary | null>(null)
const loading = ref(true)
const errorMessage = ref('')
const notFound = ref(false)
let fetchSeq = 0
let clockTimer: number | undefined
let noticeTimer: number | undefined

const reservationId = computed(() => {
  const value = Number(route.params.id)
  return Number.isInteger(value) && value > 0 ? value : 0
})

const display = computed<ReservationDisplay | null>(() => (
  reservation.value ? displayFor(reservation.value) : null
))
const terminal = computed(() => (reservation.value ? isTerminalStatus(reservation.value.status) : false))

interface PageNotice {
  kind: 'success' | 'error' | 'info'
  message: string
}
const pageNotice = ref<PageNotice | null>(null)

function showNotice(kind: PageNotice['kind'], message: string): void {
  pageNotice.value = { kind, message }
  if (noticeTimer !== undefined) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    if (pageNotice.value?.message === message) pageNotice.value = null
  }, 6000)
}

const backTarget = computed(() => ({
  name: 'reservations',
  query: { tab: terminal.value ? 'history' : 'current' },
}))

async function loadDetail(): Promise<void> {
  if (reservationId.value <= 0) {
    notFound.value = true
    loading.value = false
    return
  }
  const stamp = readStampOf(coordinator.getState())
  const token = ++fetchSeq
  if (!reservation.value) loading.value = true
  errorMessage.value = ''
  notFound.value = false
  try {
    const result = await fetchReservation(reservationId.value)
    if (token !== fetchSeq || !canApplyRead(stamp, coordinator.getState())) return
    reservation.value = result
  } catch (error) {
    if (token !== fetchSeq || !canApplyRead(stamp, coordinator.getState())) return
    if (error instanceof ApiError && error.status === 401) return
    if (error instanceof ApiError && error.status === 404) {
      reservation.value = null
      notFound.value = true
      errorMessage.value = ''
    } else {
      errorMessage.value = '暂时无法加载预约详情，请稍后重试。'
    }
  } finally {
    if (token === fetchSeq) loading.value = false
  }
}

const actionPending = computed(() => (
  store.coordinator.actionPhase === 'pending' || store.coordinator.actionPhase === 'reconciling'
))

async function reconcileAction(): Promise<void> {
  if (actionSubmitting.value) return
  const result = await coordinator.reconcileAction()
  if (result.actionPhase === 'done' && result.actionReservation) {
    showNotice('success', '已只读核对并更新为最新预约状态。')
    await loadDetail()
    await loadOwnReservations()
  } else if (result.actionPhase === 'failed') {
    showNotice('error', result.actionMessage || '核对最新预约状态失败。')
    await loadDetail()
    await loadOwnReservations()
  } else if (result.actionPhase === 'pending') {
    showNotice('info', result.actionMessage || '仍待核对，请稍后重试。')
  }
}

const actionTarget = ref<{ kind: ReservationActionKind; reservation: ReservationSummary } | null>(null)
const actionDialogOpen = computed(() => actionTarget.value !== null)
const actionDialogTitle = computed(() => {
  if (!actionTarget.value) return ''
  if (actionTarget.value.kind === 'cancel') return '取消这次预约？'
  if (actionTarget.value.kind === 'check-in') return '确认签到？'
  return '结束这次学习？'
})
const actionDialogConfirmLabel = computed(() => {
  if (!actionTarget.value) return '确认'
  if (actionTarget.value.kind === 'cancel') return '确认取消'
  if (actionTarget.value.kind === 'check-in') return '确认签到'
  return '确认结束'
})
const actionDialogDanger = computed(() => actionTarget.value?.kind === 'cancel')
const actionDialogMessage = computed(() => {
  const target = actionTarget.value
  if (!target) return ''
  const seat = display.value?.seatNumber ?? `预约 #${target.reservation.id}`
  const date = formatReservationDate(target.reservation.start_time)
  const range = formatReservationTimeRange(target.reservation.start_time, target.reservation.end_time)
  if (target.kind === 'cancel') return `取消 ${seat}（${date} ${range}）后，座位将重新开放，记录会进入历史。`
  if (target.kind === 'check-in') {
    const startTime = shanghaiDateTime(target.reservation.start_time)?.time ?? '计划开始时间'
    return `签到时将记录模拟到场时间，不进行真实位置核验。若早于计划开始签到，学习计时仍从 ${startTime} 开始。`
  }
  const minutes = currentStudyMinutes(target.reservation, nowMs.value)
  return `本次已学习 ${formatStudyMinutes(minutes)}。结束后余下时段将释放，记录会进入历史。`
})

function requestAction(kind: ReservationActionKind, target: ReservationSummary): void {
  if (writeLocked.value) return
  actionTarget.value = { kind, reservation: target }
}

function closeActionDialog(): void {
  if (actionSubmitting.value) return
  actionTarget.value = null
}

async function confirmAction(): Promise<void> {
  const target = actionTarget.value
  if (!target || actionSubmitting.value) return
  const kind = target.kind
  const result = await coordinator.performAction(kind, target.reservation.id)
  actionTarget.value = null
  if (result.actionPhase === 'done' && result.actionReservation) {
    reservation.value = result.actionReservation as ReservationSummary
    if (kind === 'cancel') showNotice('success', '预约已取消，可在历史中查看。')
    else if (kind === 'check-in') showNotice('success', '签到成功。')
    else showNotice('success', '已结束学习，余下时段已释放。')
    await loadDetail()
    await loadOwnReservations()
    return
  }
  if (result.actionPhase === 'pending') {
    showNotice('info', result.actionMessage || '操作结果待核对，正在只读核对最新状态。')
    await reconcileAction()
    return
  }
  if (result.actionPhase === 'failed') {
    showNotice('error', result.actionMessage || '操作未能完成，请刷新最新状态后重试。')
    await loadDetail()
    await loadOwnReservations()
  }
}

function reselect(): void {
  const current = reservation.value
  if (!current) return
  const info = displayFor(current)
  const saved = lastExploreQuery.value ?? {}
  const facilityQuery: Record<string, string> = {}
  for (const key of ['power', 'window', 'quiet']) {
    if (saved[key] === '1') facilityQuery[key] = '1'
  }
  if (!info.roomId) {
    void router.push({ path: '/explore', query: { ...serializeTimeQuery(defaultSelection(now.value)), ...facilityQuery } })
    return
  }
  const extracted = extractTimeSelection(current)
  if (extracted && selectionValidity(now.value, extracted).valid) {
    void router.push({
      path: `/rooms/${info.roomId}`,
      query: { ...extracted, from: 'explore', ...facilityQuery },
    })
    return
  }
  const next = defaultSelection(now.value)
  void router.push({
    path: `/rooms/${info.roomId}`,
    query: { ...serializeTimeQuery(next), from: 'explore', ...facilityQuery, reselect: 'expired' },
  })
}

const detailMeta = computed(() => {
  const current = reservation.value
  if (!current) return []
  const items: Array<{ label: string; value: string }> = [
    { label: '预约编号', value: `#${current.id}` },
    { label: '预约时段', value: `${formatReservationDate(current.start_time)} ${formatReservationTimeRange(current.start_time, current.end_time)}` },
    { label: '创建时间', value: formatReservationDateTime(current.created_at) },
  ]
  if (current.check_in_time) {
    items.push({ label: '签到时间', value: formatReservationDateTime(current.check_in_time) })
  }
  if (current.check_out_time) {
    items.push({ label: '结束时间', value: formatReservationDateTime(current.check_out_time) })
  }
  if (current.status === 'COMPLETED') {
    items.push({ label: '实际学习', value: formatStudyMinutes(studyMinutes(current)) })
  }
  if (current.cancelled_at) {
    items.push({ label: '取消时间', value: formatReservationDateTime(current.cancelled_at) })
  }
  return items
})

function refreshNow(): void {
  now.value = new Date()
}

async function refresh(): Promise<void> {
  refreshNow()
  await Promise.all([loadDetail(), loadOwnReservations(), ensureCatalog()])
}

function handleVisibilityChange(): void {
  if (document.visibilityState === 'visible') refreshNow()
}

watch(
  () => store.coordinator.accountId,
  (accountId) => {
    if (accountId) {
      void loadDetail()
      void ensureCatalog()
      void loadOwnReservations()
    }
  },
  { immediate: true },
)

watch(() => store.coordinator.dataVersion, () => {
  if (store.coordinator.accountId) void loadDetail()
})

watch(reservationId, () => {
  reservation.value = null
  void loadDetail()
})

onMounted(() => {
  refreshNow()
  window.addEventListener('focus', refreshNow)
  document.addEventListener('visibilitychange', handleVisibilityChange)
  clockTimer = window.setInterval(refreshNow, 30000)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', refreshNow)
  document.removeEventListener('visibilitychange', handleVisibilityChange)
  if (clockTimer !== undefined) window.clearInterval(clockTimer)
  if (noticeTimer !== undefined) window.clearTimeout(noticeTimer)
  fetchSeq += 1
})
</script>

<template>
  <StudentLayout>
    <div class="reservations-page reservation-detail-page">
      <div class="reservations-head">
        <div>
          <div class="eyebrow">
            <RouterLink class="link map-back" :to="backTarget">← 返回我的预约</RouterLink>
            <span v-if="reservation"> / 预约 #{{ reservation.id }}</span>
          </div>
          <h1 class="lead">{{ display?.seatNumber ?? '预约详情' }}</h1>
          <p class="muted">预约状态、时间戳与可执行操作均来自服务端记录。</p>
        </div>
        <button type="button" class="link reservations-refresh" :disabled="loading" @click="refresh">
          {{ loading ? '刷新中…' : '刷新详情' }}
        </button>
      </div>

      <div v-if="pageNotice" class="page-notice" :class="`is-${pageNotice.kind}`" :role="pageNotice.kind === 'error' ? 'alert' : 'status'">
        <span>{{ pageNotice.message }}</span>
        <button type="button" class="page-notice__close" aria-label="关闭提示" @click="pageNotice = null">×</button>
      </div>

      <section v-if="actionPending" class="reconcile-banner is-action" role="status" aria-live="polite">
        <div>
          <h2>操作结果待核对</h2>
          <p>{{ store.coordinator.actionMessage || '操作结果待核对，请只读刷新查看最新预约状态。' }}</p>
        </div>
        <div class="reconcile-banner__actions">
          <button type="button" class="primary" :disabled="actionSubmitting" @click="reconcileAction">
            {{ actionSubmitting ? '核对中…' : '核对最新状态' }}
          </button>
        </div>
      </section>

      <div v-if="store.catalogStatus === 'error' && reservation" class="catalog-warning" role="status">
        <span>座位名称与房间信息暂时无法加载，仅显示预约基本信息。</span>
        <button type="button" class="link" @click="ensureCatalog">重试加载</button>
      </div>

      <StatePanel v-if="loading && !reservation" kind="loading" busy-label="正在加载预约详情…" />
      <StatePanel
        v-else-if="notFound"
        kind="empty"
        title="预约不存在或无法查看"
        message="该预约可能已被删除，或不属于当前账号。"
      >
        <template #action>
          <RouterLink class="primary button-link state-primary" :to="backTarget">返回我的预约</RouterLink>
        </template>
      </StatePanel>
      <StatePanel
        v-else-if="errorMessage && !reservation"
        kind="error"
        title="暂时无法加载预约详情"
        :message="errorMessage"
        @retry="loadDetail"
      />
      <div v-else-if="reservation && display" class="reservation-detail-grid">
        <ReservationTicket
          :reservation="reservation"
          :display="display"
          :now-ms="nowMs"
          variant="detail"
          :show-detail="false"
          :busy="writeLocked"
          @cancel="requestAction('cancel', reservation)"
          @check-in="requestAction('check-in', reservation)"
          @check-out="requestAction('check-out', reservation)"
          @reselect="reselect"
          @refresh="refresh"
        />
        <aside class="reservation-detail-meta" aria-label="预约详细时间记录">
          <h2>详细记录</h2>
          <dl>
            <div v-for="item in detailMeta" :key="item.label">
              <dt>{{ item.label }}</dt>
              <dd>{{ item.value }}</dd>
            </div>
            <div v-if="reservation.cancel_reason">
              <dt>取消原因</dt>
              <dd>{{ reservation.cancel_reason }}</dd>
            </div>
          </dl>
          <p class="muted">详情页只读展示服务端记录；可执行操作按当前上海时间与预约状态实时计算。</p>
        </aside>
      </div>
    </div>

    <AppDialog
      :open="actionDialogOpen"
      :title="actionDialogTitle"
      eyebrow="操作确认"
      :busy="actionSubmitting || createSubmitting"
      :confirm-label="actionDialogConfirmLabel"
      cancel-label="返回"
      :danger="actionDialogDanger"
      @close="closeActionDialog"
      @confirm="confirmAction"
    >
      <p class="action-dialog__text">{{ actionDialogMessage }}</p>
      <p v-if="actionSubmitting" class="confirm-summary__busy" role="status" aria-live="polite">
        <span class="spinner" aria-hidden="true"></span>正在核对预约状态…
      </p>
    </AppDialog>
  </StudentLayout>
</template>

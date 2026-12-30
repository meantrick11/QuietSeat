<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import ReservationListCard from '../../components/ReservationListCard.vue'
import StatePanel from '../../components/StatePanel.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import type { ReservationSummary } from '../../api/types'
import type { ReservationActionKind } from '../../lib/reservationCoordinator'
import {
  currentStudyMinutes,
  extractTimeSelection,
  formatReservationDate,
  formatReservationTimeRange,
  formatStudyMinutes,
  shanghaiDateTime,
} from '../../lib/reservationState'
import type { ReservationDisplay } from '../../lib/reservationCatalog'
import {
  defaultSelection,
  selectionValidity,
  serializeTimeQuery,
  shanghaiParts,
} from '../../lib/timeQuery'
import { lastExploreQuery } from '../../stores/lastExplore'
import { useReservationStore } from '../../stores/reservations'

const route = useRoute()
const router = useRouter()
const {
  store,
  coordinator,
  currentReservations,
  historyReservations,
  createSubmitting,
  actionSubmitting,
  writeLocked,
  displayFor,
  loadOwnReservations,
  ensureCatalog,
} = useReservationStore()

const now = ref(new Date())
const nowMs = computed(() => now.value.getTime())
const listWrap = ref<HTMLElement | null>(null)
let clockTimer: number | undefined
let noticeTimer: number | undefined

type Tab = 'current' | 'history'
const tab = computed<Tab>(() => (route.query.tab === 'history' ? 'history' : 'current'))
const routeHighlight = computed(() => {
  const value = Number(route.query.highlight)
  return Number.isInteger(value) && value > 0 ? value : null
})
const dismissedFoundId = ref<number | null>(null)
const effectiveHighlight = computed(() => routeHighlight.value ?? (
  store.coordinator.createPhase === 'accepted' && store.reconciledFoundId ? store.reconciledFoundId : null
))

const activeList = computed<ReservationSummary[]>(() => (
  tab.value === 'current' ? currentReservations.value : historyReservations.value
))
const currentCount = computed(() => currentReservations.value.length)
const historyCount = computed(() => historyReservations.value.length)
const dateEyebrow = computed(() => {
  const parts = shanghaiParts(now.value)
  return `${String(parts.month).padStart(2, '0')}/${String(parts.day).padStart(2, '0')}`
})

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

const exploreTarget = computed(() => ({
  path: '/explore',
  query: serializeTimeQuery(defaultSelection(now.value)),
}))

const intent = computed(() => store.coordinator.intent)
const intentSeatText = computed(() => {
  const current = intent.value
  if (!current) return ''
  const entry = store.catalog.get(current.seatId)
  if (entry) return `${entry.seatNumber} · ${entry.roomName}`
  return `座位 #${current.seatId}`
})
const intentTimeText = computed(() => {
  const current = intent.value
  if (!current) return ''
  return `${formatReservationDate(current.startISO)} ${formatReservationTimeRange(current.startISO, current.endISO)}`
})
const createReconciling = computed(() => store.coordinator.createPhase === 'reconciling')
const createPending = computed(() => (
  (store.coordinator.createPhase === 'pending' || store.coordinator.createPhase === 'reconciling') && Boolean(intent.value)
))
const foundReservation = computed(() => {
  if (store.coordinator.createPhase !== 'accepted') return null
  const id = store.reconciledFoundId
  if (!id || dismissedFoundId.value === id) return null
  return (store.coordinator.acceptedReservation as ReservationSummary | null)
    ?? store.reservations.find((item) => item.id === id)
    ?? null
})

const actionPending = computed(() => (
  store.coordinator.actionPhase === 'pending' || store.coordinator.actionPhase === 'reconciling'
))

function setTab(next: Tab): void {
  if (tab.value === next) return
  const query: Record<string, string> = { tab: next }
  void router.replace({ path: route.path, query })
}

function refreshNow(): void {
  now.value = new Date()
}

async function refreshAll(): Promise<void> {
  refreshNow()
  await Promise.all([loadOwnReservations(), ensureCatalog()])
}

async function reconcileCreate(): Promise<void> {
  if (createReconciling.value) return
  const result = await coordinator.reconcileCreate()
  if (result.createPhase === 'accepted' && result.acceptedReservation) {
    dismissedFoundId.value = null
    showNotice('success', '已找到匹配预约，未重复创建。')
    await loadOwnReservations()
    await focusHighlight(result.acceptedReservation.id)
  } else if (result.createPhase === 'pending') {
    showNotice('info', result.createMessage || '暂未找到匹配预约，仍待核对。')
  }
}

const abandonOpen = ref(false)
function openAbandonDialog(): void {
  if (store.coordinator.createPhase !== 'pending') return
  abandonOpen.value = true
}
function closeAbandonDialog(): void {
  abandonOpen.value = false
}
function confirmAbandon(): void {
  coordinator.abandonCreate()
  abandonOpen.value = false
  showNotice('info', '已放弃本地待核对意图，不会自动重新提交。')
}

async function reconcileAction(): Promise<void> {
  if (actionSubmitting.value) return
  const result = await coordinator.reconcileAction()
  if (result.actionPhase === 'done' && result.actionReservation) {
    showNotice('success', '已只读核对并更新为最新预约状态。')
    await loadOwnReservations()
  } else if (result.actionPhase === 'failed') {
    showNotice('error', result.actionMessage || '核对最新预约状态失败，请稍后重试。')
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
const actionTargetDisplay = computed<ReservationDisplay | null>(() => (
  actionTarget.value ? displayFor(actionTarget.value.reservation) : null
))
const actionDialogMessage = computed(() => {
  const target = actionTarget.value
  if (!target) return ''
  const seat = actionTargetDisplay.value?.seatNumber ?? `预约 #${target.reservation.id}`
  const date = formatReservationDate(target.reservation.start_time)
  const range = formatReservationTimeRange(target.reservation.start_time, target.reservation.end_time)
  if (target.kind === 'cancel') {
    return `取消 ${seat}（${date} ${range}）后，座位将重新开放，记录会进入历史。`
  }
  if (target.kind === 'check-in') {
    const startTime = shanghaiDateTime(target.reservation.start_time)?.time ?? '计划开始时间'
    return `签到时将记录模拟到场时间，不进行真实位置核验。若早于计划开始签到，学习计时仍从 ${startTime} 开始。`
  }
  const minutes = currentStudyMinutes(target.reservation, nowMs.value)
  return `本次已学习 ${formatStudyMinutes(minutes)}。结束后余下时段将释放，记录会进入历史。`
})

function requestAction(kind: ReservationActionKind, reservation: ReservationSummary): void {
  if (writeLocked.value) return
  actionTarget.value = { kind, reservation }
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
  if (result.actionPhase === 'done') {
    if (kind === 'cancel') {
      showNotice('success', '预约已取消，可在历史中查看。')
      await loadOwnReservations()
      if (tab.value !== 'history') {
        void router.replace({ path: route.path, query: { tab: 'history' } })
      }
    } else if (kind === 'check-in') {
      showNotice('success', '签到成功。')
      await loadOwnReservations()
    } else {
      showNotice('success', '已结束学习，余下时段已释放。')
      await loadOwnReservations()
      if (tab.value !== 'history') {
        void router.replace({ path: route.path, query: { tab: 'history' } })
      }
    }
    return
  }
  if (result.actionPhase === 'pending') {
    showNotice('info', result.actionMessage || '操作结果待核对，正在只读核对最新状态。')
    await reconcileAction()
    return
  }
  if (result.actionPhase === 'failed') {
    showNotice('error', result.actionMessage || '操作未能完成，请刷新最新状态后重试。')
    await loadOwnReservations()
  }
}

async function focusHighlight(id: number | null): Promise<void> {
  if (!id) return
  await nextTick()
  const container = listWrap.value
  if (!container) return
  const row = container.querySelector<HTMLElement>(`[data-reservation-id="${id}"]`)
  if (row) row.scrollIntoView({ block: 'center' })
}

function goDetail(reservation: ReservationSummary): void {
  void router.push({ name: 'reservation-detail', params: { id: String(reservation.id) } })
}

function reselect(reservation: ReservationSummary): void {
  const display = displayFor(reservation)
  const saved = lastExploreQuery.value ?? {}
  const facilityQuery: Record<string, string> = {}
  for (const key of ['power', 'window', 'quiet']) {
    if (saved[key] === '1') facilityQuery[key] = '1'
  }
  if (!display.roomId) {
    void router.push({ path: '/explore', query: { ...serializeTimeQuery(defaultSelection(now.value)), ...facilityQuery } })
    return
  }
  const extracted = extractTimeSelection(reservation)
  if (extracted && selectionValidity(now.value, extracted).valid) {
    void router.push({
      path: `/rooms/${display.roomId}`,
      query: { ...extracted, from: 'explore', ...facilityQuery },
    })
    return
  }
  const next = defaultSelection(now.value)
  void router.push({
    path: `/rooms/${display.roomId}`,
    query: { ...serializeTimeQuery(next), from: 'explore', ...facilityQuery, reselect: 'expired' },
  })
}

function handleVisibilityChange(): void {
  if (document.visibilityState === 'visible') refreshNow()
}

function onKeyTab(event: KeyboardEvent, target: Tab): void {
  if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault()
    setTab(target)
  }
}

watch(
  () => store.coordinator.accountId,
  (accountId) => {
    if (accountId) {
      void loadOwnReservations()
      void ensureCatalog()
    }
  },
  { immediate: true },
)

watch(() => store.coordinator.dataVersion, () => {
  if (store.coordinator.accountId) void loadOwnReservations()
})

watch(
  [effectiveHighlight, () => store.reservationsLoaded, () => activeList.value.length, tab],
  () => {
    if (effectiveHighlight.value) void focusHighlight(effectiveHighlight.value)
  },
)

watch(foundReservation, (found) => {
  if (found) {
    dismissedFoundId.value = null
    if (tab.value !== 'current') setTab('current')
    void focusHighlight(found.id)
  }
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
})
</script>

<template>
  <StudentLayout>
    <div class="reservations-page">
      <div class="reservations-head">
        <div>
          <span class="eyebrow">学习日程　/　{{ dateEyebrow }}</span>
          <h1 class="lead">我的预约</h1>
        </div>
        <div class="reservations-head__actions">
          <button type="button" class="link reservations-refresh" :disabled="store.reservationsLoading" @click="refreshAll">
            {{ store.reservationsLoading ? '刷新中…' : '刷新记录' }}
          </button>
          <RouterLink class="new-reservation" :to="exploreTarget">＋ 新预约</RouterLink>
        </div>
      </div>

      <div v-if="pageNotice" class="page-notice" :class="`is-${pageNotice.kind}`" :role="pageNotice.kind === 'error' ? 'alert' : 'status'">
        <span>{{ pageNotice.message }}</span>
        <button type="button" class="page-notice__close" aria-label="关闭提示" @click="pageNotice = null">×</button>
      </div>

      <section v-if="createPending && intent" class="reconcile-banner" role="status" aria-live="polite">
        <div>
          <h2>待核对预约提交</h2>
          <p>{{ store.coordinator.createMessage || '暂未收到提交结果，请核对我的预约，避免重复提交。' }}</p>
          <p class="reconcile-banner__meta">{{ intentSeatText }}　{{ intentTimeText }}</p>
        </div>
        <div class="reconcile-banner__actions">
          <button type="button" class="primary" :disabled="createReconciling || createSubmitting" @click="reconcileCreate">
            {{ createReconciling ? '核对中…' : '核对预约' }}
          </button>
          <button type="button" class="reservation-action--ghost" :disabled="createReconciling || createSubmitting" @click="openAbandonDialog">
            放弃核对
          </button>
        </div>
      </section>

      <section v-if="foundReservation" class="reconcile-banner is-found" role="status">
        <div>
          <h2>已找到匹配预约</h2>
          <p>仅只读定位已有记录，未再次提交或重复创建。</p>
          <p class="reconcile-banner__meta">
            {{ displayFor(foundReservation).seatNumber ?? displayFor(foundReservation).fallbackLabel }}
            · {{ formatReservationDate(foundReservation.start_time) }}
            {{ formatReservationTimeRange(foundReservation.start_time, foundReservation.end_time) }}
          </p>
        </div>
        <div class="reconcile-banner__actions">
          <button type="button" class="primary" @click="goDetail(foundReservation)">查看详情</button>
          <button type="button" class="reservation-action--ghost" @click="dismissedFoundId = foundReservation.id">知道了</button>
        </div>
      </section>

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

      <div class="reservations-tabs" role="tablist" aria-label="预约记录分类">
        <button
          type="button"
          role="tab"
          class="reservations-tab"
          :class="{ 'is-active': tab === 'current' }"
          :aria-selected="tab === 'current'"
          :tabindex="tab === 'current' ? 0 : -1"
          @click="setTab('current')"
          @keydown="onKeyTab($event, 'current')"
        >
          当前预约 <span>{{ currentCount }}</span>
        </button>
        <button
          type="button"
          role="tab"
          class="reservations-tab"
          :class="{ 'is-active': tab === 'history' }"
          :aria-selected="tab === 'history'"
          :tabindex="tab === 'history' ? 0 : -1"
          @click="setTab('history')"
          @keydown="onKeyTab($event, 'history')"
        >
          历史记录 <span>{{ historyCount }}</span>
        </button>
      </div>

      <div v-if="store.catalogStatus === 'error'" class="catalog-warning" role="status">
        <span>座位名称与房间信息暂时无法加载，列表仅显示预约基本信息。</span>
        <button type="button" class="link" @click="ensureCatalog">重试加载</button>
      </div>

      <div v-if="store.reservationsError && store.reservations.length > 0" class="catalog-warning is-error" role="alert">
        <span>{{ store.reservationsError }}</span>
        <button type="button" class="link" @click="loadOwnReservations">重新加载</button>
      </div>

      <div ref="listWrap" role="tabpanel" :aria-label="tab === 'current' ? '当前预约' : '历史记录'">
        <StatePanel v-if="store.reservationsLoading && !store.reservationsLoaded" kind="loading" busy-label="正在加载本人预约…" />
        <StatePanel
          v-else-if="store.reservationsError && store.reservations.length === 0"
          kind="error"
          title="暂时无法加载本人预约"
          :message="store.reservationsError"
          @retry="loadOwnReservations"
        />
        <StatePanel
          v-else-if="store.reservationsLoaded && activeList.length === 0"
          kind="empty"
          :title="tab === 'current' ? '暂无当前预约' : '暂无历史记录'"
          :message="tab === 'current' ? '选一个安静的座位，开始今天的学习。' : '完成、取消或违约的预约会保留在这里。'"
        >
          <template #action>
            <RouterLink class="primary button-link state-primary" :to="exploreTarget">去找座位　→</RouterLink>
          </template>
        </StatePanel>
        <div v-else class="reservation-list">
          <div
            v-for="reservation in activeList"
            :key="reservation.id"
            class="reservation-row"
            :class="{ 'is-highlighted': reservation.id === effectiveHighlight }"
          >
            <ReservationListCard
              :reservation="reservation"
              :display="displayFor(reservation)"
              :now-ms="nowMs"
              :variant="tab === 'history' ? 'history' : 'current'"
              :busy="writeLocked"
              @detail="goDetail(reservation)"
              @reselect="reselect(reservation)"
              @cancel="requestAction('cancel', reservation)"
              @check-in="requestAction('check-in', reservation)"
              @check-out="requestAction('check-out', reservation)"
              @refresh="refreshAll"
            />
          </div>
        </div>
      </div>
    </div>

    <AppDialog
      :open="actionDialogOpen"
      :title="actionDialogTitle"
      eyebrow="操作确认"
      :busy="actionSubmitting"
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

    <AppDialog
      :open="abandonOpen"
      title="放弃核对这次预约？"
      eyebrow="待核对预约"
      confirm-label="确认放弃"
      cancel-label="返回"
      :danger="true"
      @close="closeAbandonDialog"
      @confirm="confirmAbandon"
    >
      <p class="action-dialog__text">放弃后不会自动重新提交；若服务端可能已经写入，仍需要在当前或历史记录中核查，避免重复预约。</p>
    </AppDialog>
  </StudentLayout>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import FacilityFilters, { type FacilitySelection } from '../../components/FacilityFilters.vue'
import MapLegend from '../../components/MapLegend.vue'
import MapTicket from '../../components/MapTicket.vue'
import MapZoomControls from '../../components/MapZoomControls.vue'
import RoomScene from '../../components/RoomScene.vue'
import SeatMap, { type MapDoor } from '../../components/SeatMap.vue'
import StatePanel from '../../components/StatePanel.vue'
import TimeQueryBar from '../../components/TimeQueryBar.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import { useRoomMapQuery } from '../../composables/useRoomMapQuery'
import {
  COMPACT_LAYOUT_METRICS,
  DESKTOP_LAYOUT_METRICS,
  buildSeatLayout,
} from '../../lib/seatLayout'
import {
  seatFacilityLabels,
  type SeatFacilityFilters,
} from '../../lib/seatState'
import {
  buildMapReturnRoute,
  defaultSelection,
  describeAvailableCount,
  formatCheckInNote,
  formatDateLabel,
  isWithinRoomSchedule,
  parseMapQuery,
  selectionValidity,
  serializeExploreQuery,
  serializeMapQuery,
  toShanghaiISO,
  type MapQueryState,
  type TimeSelection,
} from '../../lib/timeQuery'
import { zoomIn, zoomOut } from '../../lib/viewport'
import { lastExploreQuery } from '../../stores/lastExplore'
import { displayForReservation, useReservationStore } from '../../stores/reservations'

const route = useRoute()
const router = useRouter()
const now = ref(new Date())
const {
  store: reservationStore,
  coordinator,
  createSubmitting,
  writeLocked,
  loadOwnReservations,
  rememberRoomSeats,
} = useReservationStore()

interface MapNotice {
  kind: 'conflict' | 'pending' | 'info' | 'error'
  message: string
  actionLabel?: string
  action?: 'reservations' | 'reload' | 'reconcile'
}
const mapNotice = ref<MapNotice | null>(null)
const confirmOpen = ref(false)

const showFoundBanner = computed(() => (
  reservationStore.coordinator.createPhase === 'accepted'
  && reservationStore.reconciledFoundId !== null
  && reservationStore.coordinator.acceptedReservation !== null
))

const pendingIntentActive = computed(() => {
  const current = reservationStore.coordinator
  return current.intent !== null && (current.createPhase === 'pending' || current.createPhase === 'reconciling')
})

const reservedSeatText = computed(() => {
  const record = reservationStore.coordinator.acceptedReservation
  if (!record) return ''
  const display = displayForReservation(record)
  return display.seatNumber ?? display.fallbackLabel ?? `预约 #${record.id}`
})

function setNotice(kind: MapNotice['kind'], message: string, actionLabel?: string, action?: MapNotice['action']): void {
  mapNotice.value = { kind, message, actionLabel, action }
}

function clearNotice(): void {
  mapNotice.value = null
}

const roomId = computed(() => {
  const value = Number(route.params.id)
  return Number.isInteger(value) && value > 0 ? value : 0
})

function fromRoute(): MapQueryState {
  return parseMapQuery(route.query as Record<string, unknown>, now.value)
}

const state = ref<MapQueryState>(fromRoute())
const zoom = ref(1)
const compact = ref(false)
let mediaQuery: MediaQueryList | null = null
let clockTimer: number | undefined

const {
  room,
  seats,
  totalSeats,
  ownSeatIds,
  availabilityCount,
  availabilityLoading,
  loading,
  refreshing,
  errorMessage,
  notFound,
  selectedSeatId,
  selectionBlocked,
  toggleSeat: toggleSeatSession,
  clearSelection,
  reload,
} = useRoomMapQuery(() => ({
  roomId: roomId.value,
  date: state.value.date,
  start: state.value.start,
  end: state.value.end,
  power: state.value.power,
  window: state.value.window,
  quiet: state.value.quiet,
}))

function sameTime(a: TimeSelection, b: TimeSelection): boolean {
  return a.date === b.date && a.start === b.start && a.end === b.end
}

const facilityFilters = computed<SeatFacilityFilters>(() => ({
  power: state.value.power,
  window: state.value.window,
  quiet: state.value.quiet,
}))
const filtersActive = computed(() => state.value.power || state.value.window || state.value.quiet)
const timeValidity = computed(() => selectionValidity(now.value, state.value))
const timeValid = computed(() => timeValidity.value.valid)
const scheduleOpen = computed<boolean | null>(() => {
  if (!room.value) return null
  return isWithinRoomSchedule(room.value.schedule, state.value.date, state.value.start, state.value.end)
})

const layout = computed(() => buildSeatLayout(
  seats.value,
  compact.value ? COMPACT_LAYOUT_METRICS : DESKTOP_LAYOUT_METRICS,
))

const roomMeta = computed(() => (room.value ? `${room.value.building} · ${room.value.floor} 层` : ''))
const backTarget = computed(() => buildMapReturnRoute(state.value))
const backLabel = computed(() => (state.value.from === 'home' ? '← 首页' : '← 探索空间'))

const door = computed<MapDoor | null>(() => {
  const config = room.value?.layout_config
  if (!config || typeof config !== 'object') return null
  const value = (config as Record<string, unknown>).door
  return value === 'top' || value === 'bottom' || value === 'left' || value === 'right' ? value : null
})

const selectedSeat = computed(() => (
  selectedSeatId.value === null ? null : seats.value.find((seat) => seat.id === selectedSeatId.value) ?? null
))
const selectedFacilities = computed(() => (selectedSeat.value ? seatFacilityLabels(selectedSeat.value) : []))
const dateLabel = computed(() => formatDateLabel(now.value, state.value.date))
const checkInNote = computed(() => formatCheckInNote(state.value.start))

const loadingState = computed(() => loading.value)
const availabilityReady = computed(() => (
  !loading.value && !availabilityLoading.value && !errorMessage.value && !notFound.value && availabilityCount.value !== null
))

const countText = computed(() => {
  if (refreshing.value) return '刷新中…'
  if (loading.value) return '加载中…'
  if (availabilityLoading.value) return '查询中…'
  if (errorMessage.value) return '—'
  return describeAvailableCount(availabilityCount.value)
})

const zeroBannerText = computed(() => {
  if (filtersActive.value) return '当前设施筛选下暂无可选座位，可清空筛选或调整时段。'
  if (scheduleOpen.value === false) return '所选时段不在该自习室的开放时间内，请调整日期或时段。'
  return '该时段暂无可选座位，请调整日期或时段。'
})

const backActionLabel = computed(() => (state.value.from === 'home' ? '返回首页' : '返回探索空间'))

function commit(next: MapQueryState): void {
  state.value = next
  const query = serializeMapQuery(next)
  if (next.from === 'explore') lastExploreQuery.value = serializeExploreQuery(next)
  void router.replace({ path: route.path, query })
}

function refreshNow(): void {
  now.value = new Date()
}

function updateCompact(): void {
  compact.value = window.matchMedia('(max-width: 820px)').matches
}

function onVisibilityChange(): void {
  if (document.visibilityState === 'visible') refreshNow()
}

function updateTime(next: TimeSelection): void {
  if (!sameTime(state.value, next)) clearSelection()
  if (mapNotice.value?.kind !== 'pending') mapNotice.value = null
  commit({ ...state.value, ...next })
}

function updateFacilities(next: FacilitySelection): void {
  if (mapNotice.value?.kind !== 'pending') mapNotice.value = null
  commit({ ...state.value, ...next })
}

function openConfirmDialog(): void {
  if (!selectedSeat.value || !timeValid.value || selectionBlocked.value || writeLocked.value) return
  if (reservationStore.coordinator.intent) return
  clearNotice()
  confirmOpen.value = true
}

function closeConfirmDialog(): void {
  if (createSubmitting.value) return
  confirmOpen.value = false
}

function goToReservations(): void {
  const foundId = reservationStore.reconciledFoundId
  void router.push({
    name: 'reservations',
    query: { tab: 'current', ...(foundId ? { highlight: String(foundId) } : {}) },
  })
}

async function submitReservation(): Promise<void> {
  if (createSubmitting.value || !selectedSeat.value || !room.value) return
  const seat = selectedSeat.value
  const targetRoom = room.value
  const query = { ...state.value }
  const result = await coordinator.create({
    seatId: seat.id,
    roomId: targetRoom.id,
    startISO: toShanghaiISO(query.date, query.start),
    endISO: toShanghaiISO(query.date, query.end),
  })
  confirmOpen.value = false
  if (result.createPhase === 'accepted' && result.acceptedReservation) {
    clearSelection()
    await router.push({
      name: 'reservations',
      query: { tab: 'current', highlight: String(result.acceptedReservation.id) },
    })
    return
  }
  if (result.createPhase === 'pending') {
    clearSelection()
    setNotice('pending', result.createMessage || '暂未收到提交结果，请核对我的预约，避免重复提交。', '核对预约 →', 'reconcile')
    await reload()
    return
  }
  if (result.createPhase === 'rejected') {
    switch (result.createRecovery) {
      case 'seat-conflict':
        clearSelection()
        setNotice('conflict', result.createMessage || '座位刚被预约，已为你保留日期、时段与筛选。请重新选座。')
        await reload()
        break
      case 'user-conflict':
        setNotice('conflict', result.createMessage, '查看我的预约 →', 'reservations')
        await Promise.all([reload(), loadOwnReservations()])
        break
      case 'quota-exceeded':
        setNotice('error', result.createMessage, '查看我的预约 →', 'reservations')
        await loadOwnReservations()
        break
      case 'not-found':
      case 'validation':
      case 'unknown-conflict':
        setNotice('error', result.createMessage, '刷新座位状态', 'reload')
        await reload()
        break
      case 'unauthorized':
      case 'invalid-credentials':
        setNotice('error', result.createMessage)
        break
      default:
        setNotice('error', result.createMessage || '预约提交未成功，请稍后重试。')
    }
  }
}

async function handleNoticeAction(): Promise<void> {
  const notice = mapNotice.value
  if (!notice) return
  if (notice.action === 'reservations') {
    goToReservations()
    return
  }
  if (notice.action === 'reload') {
    await reload()
    if (mapNotice.value?.kind === 'error') mapNotice.value = null
    return
  }
  if (notice.action === 'reconcile') {
    await coordinator.reconcileCreate()
    const current = coordinator.getState()
    if (current.createPhase === 'accepted' && current.acceptedReservation) {
      await router.push({
        name: 'reservations',
        query: { tab: 'current', highlight: String(current.acceptedReservation.id) },
      })
    } else {
      await router.push({ name: 'reservations', query: { tab: 'current' } })
    }
  }
}

watch([room, seats], () => {
  if (room.value && seats.value.length > 0) rememberRoomSeats(room.value, seats.value)
}, { immediate: true })

watch(
  () => [
    reservationStore.coordinator.createPhase,
    reservationStore.coordinator.intent?.id,
    reservationStore.coordinator.acceptedReservation?.id,
    reservationStore.reconciledFoundId,
  ] as const,
  () => {
    const current = reservationStore.coordinator
    if ((current.createPhase === 'pending' || current.createPhase === 'reconciling') && current.intent) {
      let message = current.createMessage || '暂未收到提交结果，请核对我的预约，避免重复提交。'
      if (current.createPhase === 'reconciling') message = '正在只读核对本人预约…'
      setNotice('pending', message, current.createPhase === 'pending' ? '核对预约 →' : undefined, current.createPhase === 'pending' ? 'reconcile' : undefined)
      return
    }
    if (current.createPhase === 'accepted' && mapNotice.value?.kind === 'pending') {
      mapNotice.value = null
    }
  },
  { immediate: true },
)

function clearFacilityFilters(): void {
  updateFacilities({ power: false, window: false, quiet: false })
}

function handleToggleSeat(seatId: number): void {
  if (!timeValid.value || selectionBlocked.value) return
  toggleSeatSession(seatId)
}

function adjustToNextValidTime(): void {
  clearSelection()
  const next = defaultSelection(now.value)
  commit({ ...state.value, ...next })
}

watch(() => route.query, () => {
  state.value = fromRoute()
})

watch(roomId, () => {
  clearSelection()
  zoom.value = 1
  refreshNow()
})

watch(timeValid, (valid) => {
  if (!valid) clearSelection()
})

onMounted(() => {
  refreshNow()
  updateCompact()
  if (route.query.reselect === 'expired') {
    setNotice('info', '原预约时段已失效，已为你切换到最近可用时段，请重新选择日期与时段。')
  }
  mediaQuery = window.matchMedia('(max-width: 820px)')
  mediaQuery.addEventListener('change', updateCompact)
  window.addEventListener('focus', refreshNow)
  document.addEventListener('visibilitychange', onVisibilityChange)
  clockTimer = window.setInterval(refreshNow, 30000)
  if (state.value.from === 'explore') {
    lastExploreQuery.value = serializeExploreQuery(state.value)
  }
  const canonical = serializeMapQuery(state.value)
  const current = route.query as Record<string, unknown>
  const same = Object.keys(canonical).length === Object.keys(current).length
    && Object.entries(canonical).every(([key, value]) => current[key] === value)
  if (!same) void router.replace({ path: route.path, query: canonical })
})

onBeforeUnmount(() => {
  mediaQuery?.removeEventListener('change', updateCompact)
  window.removeEventListener('focus', refreshNow)
  document.removeEventListener('visibilitychange', onVisibilityChange)
  if (clockTimer !== undefined) window.clearInterval(clockTimer)
})
</script>

<template>
  <StudentLayout>
    <div class="room-map-page">
      <div class="room-map-head">
        <div class="room-map-title">
          <div class="eyebrow map-eyebrow">
            <RouterLink class="link map-back" :to="backTarget">{{ backLabel }}</RouterLink>
            <span v-if="roomMeta"> / {{ roomMeta }}</span>
          </div>
          <h1 class="lead">
            {{ room ? room.name : '自习室座位' }}
            <small v-if="room">共 {{ seats.length || totalSeats }} 座<template v-if="room.description"> · {{ room.description }}</template></small>
          </h1>
        </div>
        <div class="room-map-tools">
          <TimeQueryBar :model-value="state" :now="now" @update:model-value="updateTime" />
        </div>
      </div>

      <div v-if="!timeValid && room && !notFound" class="map-expired-banner" role="alert">
        <span>所选时段已失效，请重新选择日期与时段。</span>
        <button type="button" class="map-banner__btn" @click="adjustToNextValidTime">调整为最近可用时段</button>
      </div>

      <div
        v-if="showFoundBanner"
        class="map-banner map-banner--notice is-info"
        role="status"
      >
        <span>已找到匹配预约 · {{ reservedSeatText }}</span>
        <button type="button" class="map-banner__btn" @click="goToReservations">查看我的预约 →</button>
      </div>

      <div
        v-if="mapNotice"
        class="map-banner map-banner--notice"
        :class="`is-${mapNotice.kind}`"
        :role="mapNotice.kind === 'error' || mapNotice.kind === 'conflict' ? 'alert' : 'status'"
      >
        <span>{{ mapNotice.message }}</span>
        <button
          v-if="mapNotice.actionLabel"
          type="button"
          class="map-banner__btn"
          :disabled="mapNotice.action === 'reconcile' && reservationStore.coordinator.createPhase === 'reconciling'"
          @click="handleNoticeAction"
        >
          {{ mapNotice.actionLabel }}
        </button>
      </div>

      <div v-if="notFound" class="map-state-wrap">
        <StatePanel
          kind="empty"
          title="自习室不存在或已停用"
          message="该自习室可能已下架，请返回选择其他自习室。"
        >
          <template #action>
            <RouterLink class="primary button-link state-primary" :to="backTarget">{{ backActionLabel }}</RouterLink>
          </template>
        </StatePanel>
      </div>

      <div v-else-if="errorMessage" class="map-state-wrap">
        <StatePanel
          kind="error"
          title="暂时无法加载座位信息"
          :message="errorMessage"
          @retry="reload"
        />
      </div>

      <div v-else-if="loading && !room" class="map-state-wrap">
        <StatePanel kind="loading" busy-label="正在加载座位布局…" />
      </div>

      <div v-else-if="room" class="map-layout">
        <section class="map-panel" aria-label="座位选择" :aria-busy="refreshing">
          <div class="map-panel__head">
            <div class="map-panel__title">
              <h2>选择座位</h2>
              <span class="map-count" aria-live="polite">{{ countText }}</span>
            </div>
            <FacilityFilters
              :model-value="{ power: state.power, window: state.window, quiet: state.quiet }"
              @update:model-value="updateFacilities"
            />
          </div>

          <div v-if="loadingState && seats.length === 0" class="map-loading-box" role="status" aria-live="polite">
            <span class="spinner" aria-hidden="true"></span>
            正在加载座位布局…
          </div>

          <StatePanel
            v-else-if="!loading && seats.length === 0"
            kind="empty"
            title="该自习室暂未配置座位"
            message="请联系空间管理员或返回选择其他自习室。"
          >
            <template #action>
              <RouterLink class="primary button-link state-primary" :to="backTarget">{{ backActionLabel }}</RouterLink>
            </template>
          </StatePanel>

          <template v-else>
            <div v-if="refreshing" class="map-banner map-banner--refresh" role="status">
              <span>正在刷新座位状态，请稍候…</span>
            </div>
            <div v-if="availabilityReady && availabilityCount === 0" class="map-banner" role="status">
              <span>{{ zeroBannerText }}</span>
              <button v-if="filtersActive" type="button" class="map-banner__btn" @click="clearFacilityFilters">
                清空设施筛选
              </button>
            </div>

            <SeatMap
              :seats="seats"
              :layout="layout"
              :selected-id="selectedSeatId"
              :filters="facilityFilters"
              :own-seat-ids="ownSeatIds"
              :zoom="zoom"
              :disabled="!timeValid || selectionBlocked"
              :room-name="room.name"
              :door="door"
              @toggle="handleToggleSeat"
            />

            <div class="map-bottom">
              <MapLegend :filters-active="filtersActive" />
              <MapZoomControls
                :zoom="zoom"
                @zoom-in="zoom = zoomIn(zoom)"
                @zoom-out="zoom = zoomOut(zoom)"
                @reset="zoom = 1"
              />
            </div>
          </template>
        </section>

        <aside class="map-aside" :class="{ 'is-pending-collapsed': pendingIntentActive }" aria-label="预约确认区">
          <RoomScene :name="room.name" />
          <MapTicket
            :room-name="room.name"
            :date-label="dateLabel"
            :start="state.start"
            :end="state.end"
            :seat-number="selectedSeat?.seat_number ?? null"
            :facilities="selectedFacilities"
            :check-in-note="checkInNote"
            :disabled="!timeValid || selectionBlocked || writeLocked || reservationStore.coordinator.intent !== null"
            :submitting="createSubmitting"
            @cancel="clearSelection"
            @confirm="openConfirmDialog"
          />
        </aside>
      </div>
    </div>

    <AppDialog
      :open="confirmOpen"
      :title="`确认预约 ${selectedSeat?.seat_number ?? ''}？`"
      eyebrow="提交前请核对"
      :busy="createSubmitting"
      confirm-label="提交预约"
      cancel-label="返回"
      @close="closeConfirmDialog"
      @confirm="submitReservation"
    >
      <div class="confirm-summary">
        <div><span>空间</span><b>{{ room ? `${room.name} · ${room.building} · ${room.floor} 层` : '—' }}</b></div>
        <div><span>座位</span><b>{{ selectedSeat?.seat_number ?? '—' }}</b></div>
        <div><span>日期</span><b>{{ dateLabel }}</b></div>
        <div><span>时段</span><b>{{ state.start }} – {{ state.end }}</b></div>
      </div>
      <p class="confirm-summary__note">{{ checkInNote }}</p>
      <p class="confirm-summary__note">提交后座位将被占用，若同时被他人选择，将以服务端结果为准并为你保留当前筛选重新选座。</p>
      <p v-if="createSubmitting" class="confirm-summary__busy" role="status" aria-live="polite">
        <span class="spinner" aria-hidden="true"></span>正在核对预约与座位状态…
      </p>
    </AppDialog>
  </StudentLayout>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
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
  type MapQueryState,
  type TimeSelection,
} from '../../lib/timeQuery'
import { zoomIn, zoomOut } from '../../lib/viewport'
import { lastExploreQuery } from '../../stores/lastExplore'

const route = useRoute()
const router = useRouter()
const now = ref(new Date())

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
  commit({ ...state.value, ...next })
}

function updateFacilities(next: FacilitySelection): void {
  commit({ ...state.value, ...next })
}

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

        <aside class="map-aside" aria-label="预约确认区">
          <RoomScene :name="room.name" />
          <MapTicket
            :room-name="room.name"
            :date-label="dateLabel"
            :start="state.start"
            :end="state.end"
            :seat-number="selectedSeat?.seat_number ?? null"
            :facilities="selectedFacilities"
            :check-in-note="checkInNote"
            @cancel="clearSelection"
          />
        </aside>
      </div>
    </div>
  </StudentLayout>
</template>

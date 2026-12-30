<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import CampusHero from '../../components/CampusHero.vue'
import RoomCard from '../../components/RoomCard.vue'
import StatePanel from '../../components/StatePanel.vue'
import TimeQueryBar from '../../components/TimeQueryBar.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import { useRoomQuery } from '../../composables/useRoomQuery'
import {
  classifyReservation,
  formatReservationDate,
  formatReservationTimeRange,
} from '../../lib/reservationState'
import {
  formatMonthDayCn,
  greetingForShanghai,
  parseTimeQuery,
  serializeTimeQuery,
  type TimeSelection,
} from '../../lib/timeQuery'
import { useAuth } from '../../stores/auth'
import { displayForReservation, useReservationStore } from '../../stores/reservations'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const now = ref(new Date())
let nextClockTimer: number | undefined

function fromRoute(): TimeSelection {
  return parseTimeQuery(route.query as Record<string, unknown>, now.value)
}

const state = ref<TimeSelection>(fromRoute())

watch(() => route.query, () => {
  state.value = fromRoute()
})

function canonicalize() {
  const query = serializeTimeQuery(state.value)
  const current = route.query as Record<string, unknown>
  const same = ['date', 'start', 'end'].every((key) => current[key] === query[key])
    && Object.keys(current).every((key) => ['date', 'start', 'end'].includes(key))
  if (!same) void router.replace({ path: '/home', query })
}

const {
  store: reservationState,
  nextReservation,
  displayFor,
  loadOwnReservations,
  ensureCatalog,
} = useReservationStore()

const nextView = computed(() => (
  nextReservation.value ? classifyReservation(nextReservation.value, now.value.getTime()) : null
))
const nextDisplay = computed(() => (
  nextReservation.value ? displayFor(nextReservation.value) : null
))
const nextRoomLine = computed(() => {
  const info = nextDisplay.value
  if (!info) return ''
  if (!info.mapped) return info.fallbackLabel ?? ''
  return `${info.roomName} · ${info.building} · ${info.floor} 层`
})
const nextDetailTarget = computed(() => (
  nextReservation.value
    ? { name: 'reservation-detail', params: { id: String(nextReservation.value.id) } }
    : { name: 'reservations' }
))
const nextListTarget = computed(() => ({
  name: 'reservations',
  query: { tab: 'current', ...(nextReservation.value ? { highlight: String(nextReservation.value.id) } : {}) },
}))

function refreshClock(): void {
  now.value = new Date()
}

function onHomeVisibility(): void {
  if (document.visibilityState === 'visible') refreshClock()
}

watch(
  () => reservationState.coordinator.accountId,
  (accountId) => {
    if (accountId) {
      void loadOwnReservations()
      void ensureCatalog()
    }
  },
  { immediate: true },
)

watch(() => reservationState.coordinator.dataVersion, () => {
  if (reservationState.coordinator.accountId) void loadOwnReservations()
})

onMounted(() => {
  canonicalize()
  window.addEventListener('focus', refreshClock)
  document.addEventListener('visibilitychange', onHomeVisibility)
  nextClockTimer = window.setInterval(refreshClock, 30000)
})

onBeforeUnmount(() => {
  window.removeEventListener('focus', refreshClock)
  document.removeEventListener('visibilitychange', onHomeVisibility)
  if (nextClockTimer !== undefined) window.clearInterval(nextClockTimer)
})

function updateQuery(next: TimeSelection) {
  state.value = next
  void router.replace({ path: '/home', query: serializeTimeQuery(next) })
}

const exploreTarget = computed(() => ({
  path: '/explore',
  query: serializeTimeQuery(state.value),
}))

function roomTarget(roomId: number) {
  return {
    path: `/rooms/${roomId}`,
    query: { ...serializeTimeQuery(state.value), from: 'home' },
  }
}

const { rooms, total, loading, errorMessage, reload } = useRoomQuery(() => ({
  ...state.value,
  power: false,
  window: false,
  quiet: false,
}))

const visibleRooms = computed(() => rooms.value.slice(0, 3))
const dateLabel = computed(() => formatMonthDayCn(state.value.date))
const greeting = computed(() => greetingForShanghai(now.value))
const displayName = computed(() => user.value?.real_name || '同学')
</script>

<template>
  <StudentLayout>
    <div class="homepage">
      <section class="heroBox" aria-label="今日自习空间概览">
        <CampusHero />
        <div class="heroBox__content">
          <span class="eyebrow">{{ dateLabel }}　/　校园自习</span>
          <h1 class="lead">{{ greeting }}，{{ displayName }}。</h1>
          <p class="muted">找一个安静的位置，开始今天的专注。</p>
        </div>
      </section>

      <div class="finder home-finder">
        <TimeQueryBar :model-value="state" @update:model-value="updateQuery" />
        <RouterLink class="primary button-link" :to="exploreTarget">查找座位　→</RouterLink>
      </div>

      <section v-if="nextReservation && nextView && nextDisplay" class="home-next" aria-label="下一场预约">
        <div class="home-next__main">
          <div class="home-next__label">
            <span class="eyebrow">下一场预约</span>
            <span class="reservation-status" :class="`tone-${nextView.tone}`">{{ nextView.statusLabel }}</span>
          </div>
          <div class="home-next__info">
            <strong class="home-next__seat" :class="{ 'is-empty': !nextDisplay.mapped }">
              {{ nextDisplay.seatNumber ?? '—' }}
            </strong>
            <div>
              <b>{{ nextRoomLine }}</b>
              <p class="muted">
                {{ formatReservationDate(nextReservation.start_time) }}
                {{ formatReservationTimeRange(nextReservation.start_time, nextReservation.end_time) }}
              </p>
            </div>
          </div>
        </div>
        <div class="home-next__actions">
          <RouterLink class="primary button-link" :to="nextListTarget">查看我的预约　→</RouterLink>
          <RouterLink class="link home-next__detail" :to="nextDetailTarget">预约详情</RouterLink>
        </div>
      </section>

      <div class="blockTitle">
        <h2>校园自习室</h2>
        <RouterLink class="link" :to="exploreTarget">全部空间　→</RouterLink>
      </div>

      <StatePanel v-if="loading" kind="loading" busy-label="正在查询可用自习室…" />
      <StatePanel
        v-else-if="errorMessage"
        kind="error"
        title="暂时无法加载自习室"
        :message="errorMessage"
        @retry="reload"
      />
      <StatePanel
        v-else-if="visibleRooms.length === 0"
        kind="empty"
        title="暂无可展示的自习室"
        message="当前没有可查询的自习室，请稍后重试，或联系空间管理员。"
      >
        <template #action>
          <button type="button" class="primary state-primary" @click="reload">重新加载</button>
        </template>
      </StatePanel>
      <div v-else class="roomList">
        <RoomCard v-for="room in visibleRooms" :key="room.id" :room="room" :to="roomTarget(room.id)" />
      </div>
    </div>
  </StudentLayout>
</template>

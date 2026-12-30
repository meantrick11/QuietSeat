<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import FacilityFilters, { type FacilitySelection } from '../../components/FacilityFilters.vue'
import RoomCard from '../../components/RoomCard.vue'
import StatePanel from '../../components/StatePanel.vue'
import TimeQueryBar from '../../components/TimeQueryBar.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import { useRoomQuery } from '../../composables/useRoomQuery'
import {
  clearExploreFilters,
  filterRooms,
  hasActiveFilters,
  parseExploreQuery,
  serializeExploreQuery,
  type ExploreQueryState,
  type TimeSelection,
} from '../../lib/timeQuery'
import { lastExploreQuery } from '../../stores/lastExplore'
import { useReservationStore } from '../../stores/reservations'

const route = useRoute()
const router = useRouter()
const now = new Date()

function fromRoute(): ExploreQueryState {
  return parseExploreQuery(route.query as Record<string, unknown>, now)
}

const state = ref<ExploreQueryState>(fromRoute())
const keyword = ref(state.value.q)
let keywordTimer: number | undefined

function commit(next: ExploreQueryState) {
  state.value = next
  const query = serializeExploreQuery(next)
  lastExploreQuery.value = query
  void router.replace({ path: '/explore', query })
}

function syncFromRoute() {
  state.value = fromRoute()
  if (state.value.q !== keyword.value) keyword.value = state.value.q
}

watch(() => route.query, syncFromRoute)

onMounted(() => {
  const query = serializeExploreQuery(state.value)
  lastExploreQuery.value = query
  const current = route.query as Record<string, unknown>
  const same = JSON.stringify(current) === JSON.stringify(query)
  if (!same) void router.replace({ path: '/explore', query })
})

onBeforeUnmount(() => {
  if (keywordTimer !== undefined) window.clearTimeout(keywordTimer)
})

const { rooms, total, loading, errorMessage, reload } = useRoomQuery(() => state.value)
const { store: reservationState } = useReservationStore()

watch(() => reservationState.coordinator.dataVersion, () => {
  if (reservationState.coordinator.accountId) void reload()
})

const filteredRooms = computed(() => filterRooms(rooms.value, state.value))
const filtersActive = computed(() => hasActiveFilters(state.value))

function roomTarget(roomId: number) {
  return {
    path: `/rooms/${roomId}`,
    query: { ...serializeExploreQuery(state.value), from: 'explore' },
  }
}
const eyebrowText = computed(() => (
  loading.value || errorMessage.value
    ? '校园空间　/　实时余座'
    : `校园空间　/　共 ${total.value} 间`
))

const emptyContent = computed(() => {
  if (filtersActive.value) {
    return {
      title: '没有符合条件的自习室',
      message: '可以清空搜索与设施筛选，或调整日期与时段后再试。',
    }
  }
  return {
    title: '当前时段暂无可展示的自习室',
    message: '请调整日期或时段，或稍后重新加载。',
  }
})

function updateTime(next: TimeSelection) {
  commit({ ...state.value, ...next })
}

function updateFacilities(next: FacilitySelection) {
  commit({ ...state.value, ...next })
}

function commitKeyword(value: string) {
  commit({ ...state.value, q: value.trim().slice(0, 60) })
}

function onKeywordInput(event: Event) {
  const value = (event.target as HTMLInputElement).value
  keyword.value = value
  if (keywordTimer !== undefined) window.clearTimeout(keywordTimer)
  keywordTimer = window.setTimeout(() => {
    commitKeyword(value)
  }, 250)
}

function applyKeywordNow() {
  if (keywordTimer !== undefined) {
    window.clearTimeout(keywordTimer)
    keywordTimer = undefined
  }
  commitKeyword(keyword.value)
}

function clearFilters() {
  if (keywordTimer !== undefined) {
    window.clearTimeout(keywordTimer)
    keywordTimer = undefined
  }
  keyword.value = ''
  commit(clearExploreFilters(state.value))
}
</script>

<template>
  <StudentLayout>
    <div class="explore-page">
      <div class="explore-head">
        <div class="explore-title">
          <span class="eyebrow">{{ eyebrowText }}</span>
          <h1 class="lead">探索空间</h1>
        </div>
        <input
          class="search"
          type="search"
          :value="keyword"
          placeholder="搜索楼宇或自习室"
          aria-label="搜索楼宇或自习室"
          maxlength="60"
          @input="onKeywordInput"
          @keydown.enter.prevent="applyKeywordNow"
        />
      </div>

      <div class="finder explore-finder">
        <TimeQueryBar :model-value="state" @update:model-value="updateTime" />
        <FacilityFilters
          :model-value="{ power: state.power, window: state.window, quiet: state.quiet }"
          @update:model-value="updateFacilities"
        />
      </div>

      <div class="blockTitle">
        <h2>选择自习室</h2>
        <button type="button" class="link" @click="clearFilters">清空筛选</button>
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
        v-else-if="filteredRooms.length === 0"
        kind="empty"
        :title="emptyContent.title"
        :message="emptyContent.message"
      >
        <template #action>
          <button v-if="filtersActive" type="button" class="primary state-primary" @click="clearFilters">清空筛选</button>
          <button v-else type="button" class="primary state-primary" @click="reload">重新加载</button>
        </template>
      </StatePanel>
      <div v-else class="roomList">
        <RoomCard v-for="room in filteredRooms" :key="room.id" :room="room" :to="roomTarget(room.id)" />
      </div>
    </div>
  </StudentLayout>
</template>

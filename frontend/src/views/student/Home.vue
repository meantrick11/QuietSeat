<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import CampusHero from '../../components/CampusHero.vue'
import RoomCard from '../../components/RoomCard.vue'
import StatePanel from '../../components/StatePanel.vue'
import TimeQueryBar from '../../components/TimeQueryBar.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import { useRoomQuery } from '../../composables/useRoomQuery'
import {
  formatMonthDayCn,
  greetingForShanghai,
  parseTimeQuery,
  serializeTimeQuery,
  type TimeSelection,
} from '../../lib/timeQuery'
import { useAuth } from '../../stores/auth'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const now = new Date()

function fromRoute(): TimeSelection {
  return parseTimeQuery(route.query as Record<string, unknown>, now)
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

onMounted(canonicalize)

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
const greeting = computed(() => greetingForShanghai(now))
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

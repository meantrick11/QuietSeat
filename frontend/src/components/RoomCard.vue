<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, type RouteLocationRaw } from 'vue-router'
import type { RoomSummary } from '../api/types'
import { describeAvailableCount } from '../lib/timeQuery'
import RoomScene from './RoomScene.vue'

const props = defineProps<{ room: RoomSummary; to: RouteLocationRaw }>()

const availableText = computed(() => describeAvailableCount(props.room.available_count))
const meta = computed(() => [
  props.room.building,
  `${props.room.floor} 层`,
  props.room.description,
].filter((part) => part !== null && part !== '').join(' · '))
</script>

<template>
  <RouterLink :to="to" class="room-card room-card--link">
    <RoomScene :name="room.name" />
    <div class="roomText">
      <div class="roomTitle">
        <h3>{{ room.name }}</h3>
        <em class="room-count" :class="{ 'is-unknown': room.available_count === null }">{{ availableText }}</em>
      </div>
      <div class="room-meta-row">
        <p class="room-meta">{{ meta }}</p>
        <span class="room-arrow" aria-hidden="true">↗</span>
      </div>
    </div>
  </RouterLink>
</template>

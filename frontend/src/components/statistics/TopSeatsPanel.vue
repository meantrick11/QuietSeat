<script setup lang="ts">
import { computed } from 'vue'
import type { AdminTopSeat } from '../../api/statistics.ts'
import { formatCount } from '../../lib/statistics.ts'

const props = defineProps<{
  seats: AdminTopSeat[]
  unusedCount: number
}>()

const emit = defineEmits<{
  'open-unused': []
}>()

const maxCount = computed(() => Math.max(1, ...props.seats.map((seat) => seat.count)))

function seatKey(seat: AdminTopSeat): string {
  return `${seat.room_id}:${seat.seat_id}:${seat.seat_number}`
}

function rankLabel(rank: number): string {
  return String(rank).padStart(2, '0')
}

function barWidth(seat: AdminTopSeat): string {
  return `${Math.max(4, (seat.count / maxCount.value) * 100)}%`
}
</script>

<template>
  <section class="stat-card stat-top-card" aria-label="热门座位">
    <div class="stat-card__head">
      <h2>热门座位</h2>
      <span class="stat-card__meta">预约次数 · 前 5 席</span>
    </div>

    <p v-if="seats.length === 0" class="stat-empty-line">所选区间暂无预约记录。</p>
    <ol v-else class="stat-top-list" aria-label="预约次数前 5 席，按行截断">
      <li v-for="seat in seats" :key="seatKey(seat)" class="stat-top-row">
        <span class="stat-top-rank" aria-label="名次">{{ rankLabel(seat.rank) }}</span>
        <div class="stat-top-main">
          <div class="stat-top-line">
            <span class="stat-top-name" :title="`${seat.room_name} · ${seat.seat_number}`">
              {{ seat.room_name }}<b>{{ seat.seat_number }}</b>
            </span>
            <span class="stat-top-count">{{ formatCount(seat.count) }}</span>
          </div>
          <div class="stat-top-track" aria-hidden="true">
            <span class="stat-top-fill" :style="{ width: barWidth(seat) }"></span>
          </div>
        </div>
      </li>
    </ol>
    <p v-if="seats.length >= 5" class="stat-top-note">按预约次数取前 5 席 · 并列名次保留</p>

    <button type="button" class="stat-link-btn stat-top-link" @click="emit('open-unused')">
      查看期间未预约座位（{{ unusedCount }}） <span aria-hidden="true">→</span>
    </button>
  </section>
</template>

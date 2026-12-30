<script setup lang="ts">
import { computed } from 'vue'
import { formatDuration } from '../lib/timeQuery'

const props = withDefaults(defineProps<{
  roomName: string
  dateLabel: string
  start: string
  end: string
  seatNumber: string | null
  facilities: string[]
  checkInNote: string
  disabled?: boolean
  submitting?: boolean
}>(), {
  disabled: false,
  submitting: false,
})

defineEmits<{ cancel: []; confirm: [] }>()

const duration = computed(() => formatDuration(props.start, props.end))
const tagText = computed(() => {
  if (!props.seatNumber) return '请选择座位'
  return props.facilities.length ? props.facilities.join(' · ') : '基础座位'
})
</script>

<template>
  <section class="map-ticket" aria-label="预约确认">
    <div class="map-ticket__head">
      <h2>预约确认</h2>
      <span class="map-ticket__tag">{{ seatNumber ? '待确认' : '选座中' }}</span>
    </div>
    <div class="map-ticket__seat" aria-live="polite">
      <strong class="map-ticket__big" :class="{ 'is-empty': !seatNumber }">{{ seatNumber ?? '—' }}</strong>
      <span class="map-ticket__tags">{{ tagText }}</span>
    </div>
    <div class="map-ticket__detail">
      <div class="map-ticket__row"><span>空间</span><b>{{ roomName }}</b></div>
      <div class="map-ticket__row"><span>日期</span><b>{{ dateLabel }}</b></div>
      <div class="map-ticket__row"><span>时段</span><b>{{ start }} – {{ end }}</b></div>
      <div class="map-ticket__row"><span>时长</span><b>{{ duration }}</b></div>
    </div>
    <p class="map-ticket__note">{{ seatNumber ? checkInNote : '请选择一个可用座位后确认预约。' }}</p>
    <div class="map-ticket__actions">
      <button
        type="button"
        class="primary map-ticket__confirm"
        :disabled="!seatNumber || disabled || submitting"
        :aria-busy="submitting"
        @click="$emit('confirm')"
      >
        <template v-if="submitting"><span class="spinner" aria-hidden="true"></span>核对中…</template>
        <template v-else>确认预约</template>
      </button>
      <button
        v-if="seatNumber"
        type="button"
        class="map-ticket__cancel"
        :disabled="submitting"
        aria-label="取消选择"
        @click="$emit('cancel')"
      >
        取消选择
      </button>
    </div>
  </section>
</template>

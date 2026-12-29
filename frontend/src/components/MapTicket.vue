<script setup lang="ts">
import { computed } from 'vue'
import { formatDuration } from '../lib/timeQuery'

const props = defineProps<{
  roomName: string
  dateLabel: string
  start: string
  end: string
  seatNumber: string | null
  facilities: string[]
  checkInNote: string
}>()

defineEmits<{ cancel: [] }>()

const duration = computed(() => formatDuration(props.start, props.end))
const tagText = computed(() => {
  if (!props.seatNumber) return '请选择座位'
  return props.facilities.length ? props.facilities.join(' · ') : '基础座位'
})
</script>

<template>
  <section class="map-ticket" aria-label="预约确认信息预览">
    <div class="map-ticket__head">
      <h2>预约确认</h2>
      <span class="map-ticket__tag">仅预览</span>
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
    <p class="map-ticket__note">{{ seatNumber ? checkInNote : '请选择一个可用座位查看预约信息预览。' }}</p>
    <p class="map-ticket__preview">当前仅提供选座信息预览，预约提交将在后续版本开放。</p>
    <button v-if="seatNumber" type="button" class="map-ticket__cancel" @click="$emit('cancel')">取消选择</button>
  </section>
</template>

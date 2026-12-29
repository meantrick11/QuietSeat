<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'
import {
  dayOptions,
  endSlots,
  formatTime,
  normalizeSelection,
  parseTime,
  startSlots,
  type TimeSelection,
} from '../lib/timeQuery'

const props = defineProps<{ modelValue: TimeSelection; now?: Date }>()
const emit = defineEmits<{ 'update:modelValue': [value: TimeSelection] }>()

const fallbackNow = new Date()
const currentNow = computed(() => props.now ?? fallbackNow)
const days = computed(() => dayOptions(currentNow.value))
const starts = computed(() => startSlots(currentNow.value, props.modelValue.date).map((minute) => ({
  value: formatTime(minute),
  label: formatTime(minute),
})))
const ends = computed(() => {
  const start = parseTime(props.modelValue.start) ?? startSlots(currentNow.value, props.modelValue.date)[0] ?? 8 * 60
  return endSlots(start).map((minute) => ({
    value: formatTime(minute),
    label: formatTime(minute),
  }))
})

function update(patch: Partial<TimeSelection>) {
  emit('update:modelValue', normalizeSelection(currentNow.value, { ...props.modelValue, ...patch }))
}
</script>

<template>
  <div class="tools time-query" role="group" aria-label="查询时段">
    <label class="select-field">
      <AppIcon name="calendar" :size="17" />
      <span class="sr-only">日期</span>
      <select aria-label="日期" :value="modelValue.date" @change="update({ date: ($event.target as HTMLSelectElement).value })">
        <option v-for="day in days" :key="day.value" :value="day.value">{{ day.label }}</option>
      </select>
    </label>
    <label class="select-field">
      <AppIcon name="clock" :size="17" />
      <span class="sr-only">开始时间</span>
      <select aria-label="开始时间" :value="modelValue.start" @change="update({ start: ($event.target as HTMLSelectElement).value })">
        <option v-for="slot in starts" :key="slot.value" :value="slot.value">{{ slot.label }}</option>
      </select>
    </label>
    <label class="select-field">
      <AppIcon name="clock" :size="17" />
      <span class="sr-only">结束时间</span>
      <select aria-label="结束时间" :value="modelValue.end" @change="update({ end: ($event.target as HTMLSelectElement).value })">
        <option v-for="slot in ends" :key="slot.value" :value="slot.value">{{ slot.label }}</option>
      </select>
    </label>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import type { AdminTrendDay } from '../../api/statistics.ts'
import {
  formatCount,
  formatDateCn,
  formatPercent,
  type AdminTrendMetric,
} from '../../lib/statistics.ts'

const props = defineProps<{
  days: AdminTrendDay[]
  metric: AdminTrendMetric
  selectedDay: string
}>()

const emit = defineEmits<{
  select: [day: string]
  'update:metric': [metric: AdminTrendMetric]
}>()

const root = ref<HTMLElement | null>(null)
const metricTabs: Array<{ key: AdminTrendMetric; label: string }> = [
  { key: 'reservations', label: '预约量' },
  { key: 'minutes', label: '分钟' },
  { key: 'attendance', label: '签到率' },
]

const rawValues = computed<Array<number | null>>(() => props.days.map((day) => {
  if (props.metric === 'reservations') return day.reservations_count
  if (props.metric === 'minutes') return day.study_minutes
  return day.attendance_rate === null ? null : Math.round(day.attendance_rate * 1000) / 10
}))

const axis = computed(() => {
  const maxValue = Math.max(0, ...rawValues.value.filter((value): value is number => value !== null))
  if (props.metric === 'attendance') {
    const niceSteps = [10, 20, 25, 50, 100]
    const step = niceSteps.find((candidate) => candidate >= maxValue / 4) ?? 100
    return { step, max: step * 4, suffix: '%' }
  }
  const step = maxValue <= 0 ? 1 : Math.ceil(maxValue / 4)
  return { step, max: step * 4, suffix: '' }
})

const ticks = computed(() => [4, 3, 2, 1, 0].map((index) => ({
  value: index * axis.value.step,
  bottom: `${index * 25}%`,
  label: `${formatCount(index * axis.value.step)}${axis.value.suffix}`,
})))

function barHeight(value: number | null): string {
  if (value === null || value <= 0) return '0%'
  return `${Math.min(100, (value / axis.value.max) * 100)}%`
}

function barAria(day: AdminTrendDay, index: number): string {
  const date = formatDateCn(day.day)
  if (props.metric === 'reservations') return `${date}，预约量 ${day.reservations_count} 次`
  if (props.metric === 'minutes') return `${date}，已完成学习时长 ${day.study_minutes} 分钟`
  return `${date}，签到率 ${formatPercent(day.attendance_rate)}，${day.signed}/${day.eligible}`
}

function dayLabel(day: string, index: number): string {
  const parts = day.split('-')
  const dayNumber = Number(parts[2])
  if (index === 0 || dayNumber === 1) return `${Number(parts[1])}/${dayNumber}`
  return String(dayNumber)
}

const isDense = computed(() => props.days.length > 14)

function showXLabel(day: string, index: number): boolean {
  if (!isDense.value) return true
  return index === 0
    || index === props.days.length - 1
    || day === props.selectedDay
    || day.endsWith('-01')
    || index % 3 === 0
}

function select(day: string): void {
  emit('select', day)
}

function focusDay(day: string): void {
  void nextTick(() => {
    const target = root.value?.querySelector<HTMLElement>(`[data-trend-day="${day}"]`)
    target?.focus()
  })
}

function onBarKeydown(event: KeyboardEvent, index: number): void {
  let nextIndex = -1
  if (event.key === 'ArrowLeft') nextIndex = index - 1
  else if (event.key === 'ArrowRight') nextIndex = index + 1
  else if (event.key === 'Home') nextIndex = 0
  else if (event.key === 'End') nextIndex = props.days.length - 1
  if (nextIndex < 0 || nextIndex >= props.days.length) return
  event.preventDefault()
  const day = props.days[nextIndex].day
  select(day)
  focusDay(day)
}

const selectedRow = computed(() => props.days.find((day) => day.day === props.selectedDay) ?? null)

function focusTab(index: number): void {
  const tabs = root.value?.querySelectorAll<HTMLElement>('[role="tab"]')
  tabs?.[index]?.focus()
}

function onTabKeydown(event: KeyboardEvent, index: number): void {
  let nextIndex = -1
  if (event.key === 'ArrowRight') nextIndex = (index + 1) % metricTabs.length
  else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + metricTabs.length) % metricTabs.length
  if (nextIndex < 0) return
  event.preventDefault()
  emit('update:metric', metricTabs[nextIndex].key)
  void nextTick(() => focusTab(nextIndex))
}
</script>

<template>
  <section ref="root" class="stat-card stat-trend-card" aria-label="每日趋势">
    <div class="stat-card__head">
      <h2>每日趋势</h2>
      <div class="stat-trend-tabs" role="tablist" aria-label="趋势指标">
        <button
          v-for="(tab, index) in metricTabs"
          :key="tab.key"
          type="button"
          role="tab"
          class="stat-trend-tab"
          :class="{ 'is-active': metric === tab.key }"
          :aria-selected="metric === tab.key"
          :tabindex="metric === tab.key ? 0 : -1"
          @click="emit('update:metric', tab.key)"
          @keydown="onTabKeydown($event, index)"
        >
          {{ tab.label }}
        </button>
      </div>
    </div>

    <div class="stat-trend">
      <div class="stat-trend__yaxis" aria-hidden="true">
        <span
          v-for="tick in ticks"
          :key="tick.value"
          class="stat-trend__tick"
          :style="{ bottom: tick.bottom }"
        >{{ tick.label }}</span>
      </div>
      <div class="stat-trend__main">
        <div class="stat-trend__plot">
          <span
            v-for="tick in ticks"
            :key="`line-${tick.value}`"
            class="stat-trend__gridline"
            :style="{ bottom: tick.bottom }"
            aria-hidden="true"
          ></span>
          <div class="stat-trend__bars" role="group" aria-label="每日趋势柱状图，使用左右方向键切换日期">
            <button
              v-for="(day, index) in days"
              :key="day.day"
              type="button"
              class="stat-trend-bar"
              :class="{ 'is-selected': day.day === selectedDay }"
              :data-trend-day="day.day"
              :aria-pressed="day.day === selectedDay"
              :aria-label="barAria(day, index)"
              :title="barAria(day, index)"
              @click="select(day.day)"
              @keydown="onBarKeydown($event, index)"
            >
              <span
                class="stat-trend-bar__fill"
                :class="{ 'is-zero': rawValues[index] === null || rawValues[index] === 0 }"
                :style="{ height: barHeight(rawValues[index]) }"
              ></span>
            </button>
          </div>
        </div>
        <div class="stat-trend__xaxis" :class="{ 'is-dense': isDense }" aria-hidden="true">
          <span
            v-for="(day, index) in days"
            :key="day.day"
            class="stat-trend__xlabel"
            :class="{
              'is-selected': day.day === selectedDay,
              'is-hidden': !showXLabel(day.day, index),
            }"
          >{{ dayLabel(day.day, index) }}</span>
        </div>
      </div>
    </div>

    <div v-if="selectedRow" class="stat-trend-strip" aria-live="polite">
      <b>{{ formatDateCn(selectedRow.day) }}</b>
      <span>{{ formatCount(selectedRow.reservations_count) }} 次预约</span>
      <span aria-hidden="true">·</span>
      <span>{{ formatCount(selectedRow.study_minutes) }} 分钟</span>
      <span aria-hidden="true">·</span>
      <span>签到率 {{ formatPercent(selectedRow.attendance_rate) }}（{{ selectedRow.signed }}/{{ selectedRow.eligible }}）</span>
    </div>
  </section>
</template>

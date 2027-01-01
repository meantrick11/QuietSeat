<script setup lang="ts">
import { computed, nextTick } from 'vue'
import type { StudentStudyDay } from '../../api/statistics.ts'
import {
  addDays,
  buildCalendarGrid,
  formatDateCn,
  formatRangeLabel,
  heatLevel,
} from '../../lib/statistics.ts'

const props = defineProps<{
  from: string
  to: string
  monthKey: string
  days: StudentStudyDay[]
  selectedDay: string | null
  todayKey: string
  canNextMonth: boolean
}>()

const emit = defineEmits<{
  select: [day: string]
  prev: []
  next: []
  help: []
}>()

const monthParts = computed(() => {
  const [year, month] = props.monthKey.split('-').map(Number)
  return { year, month }
})
const grid = computed(() => buildCalendarGrid(monthParts.value.year, monthParts.value.month))
const dayMap = computed(() => new Map(props.days.map((row) => [row.day, row])))
const maxMinutes = computed(() => Math.max(0, ...props.days.map((row) => row.study_minutes)))

function cellLevel(date: string): number {
  const row = dayMap.value.get(date)
  if (!row || row.study_minutes <= 0) return 0
  return heatLevel(row.study_minutes, maxMinutes.value)
}

function cellLabel(date: string): string {
  const row = dayMap.value.get(date)
  if (!row) return `${formatDateCn(date)}，不在当前统计区间`
  if (row.study_minutes > 0) {
    const extra = row.no_show_count > 0 ? `，违约 ${row.no_show_count} 场` : ''
    return `${formatDateCn(date)}，学习 ${row.study_minutes} 分钟，完成 ${row.completed_count} 场${extra}`
  }
  const extra = row.no_show_count > 0 ? `，违约 ${row.no_show_count} 场` : ''
  return `${formatDateCn(date)}，当日无学习记录${extra}`
}

function selectDay(date: string): void {
  if (dayMap.value.has(date)) emit('select', date)
}

function focusDate(date: string): void {
  void nextTick(() => {
    const target = document.querySelector<HTMLElement>(`[data-cal-date="${date}"]`)
    target?.focus()
  })
}

function onDayKeydown(event: KeyboardEvent, date: string): void {
  let delta = 0
  if (event.key === 'ArrowLeft') delta = -1
  else if (event.key === 'ArrowRight') delta = 1
  else if (event.key === 'ArrowUp') delta = -7
  else if (event.key === 'ArrowDown') delta = 7
  else return
  event.preventDefault()
  const target = addDays(date, delta)
  if (!dayMap.value.has(target)) return
  emit('select', target)
  focusDate(target)
}
</script>

<template>
  <section class="stat-card stat-calendar" aria-label="学习日历">
    <div class="stat-calendar__head">
      <div>
        <h2>学习日历</h2>
        <p>{{ formatRangeLabel(from, to) }} · 单位为分钟，点击日期查看明细</p>
      </div>
      <div class="stat-calendar__tools">
        <div class="stat-month-nav" role="group" aria-label="切换月份">
          <button type="button" aria-label="上个月" title="上个月" @click="emit('prev')">‹</button>
          <span aria-live="polite">{{ monthParts.year }}.{{ String(monthParts.month).padStart(2, '0') }}</span>
          <button type="button" aria-label="下个月" title="下个月" :disabled="!canNextMonth" @click="emit('next')">›</button>
        </div>
        <div class="stat-legend" aria-label="学习分钟颜色图例">
          <span>少</span>
          <i v-for="level in 5" :key="level" class="stat-legend__swatch" :class="`is-l${level}`"></i>
          <span>多</span>
        </div>
      </div>
    </div>

    <div class="stat-calendar__weekdays" aria-hidden="true">
      <span v-for="weekday in ['一', '二', '三', '四', '五', '六', '日']" :key="weekday">{{ weekday }}</span>
    </div>
    <div class="stat-calendar__grid" role="group" aria-label="按周排列的日期">
      <template v-for="(cell, index) in grid" :key="cell.date ?? `blank-${index}`">
        <span v-if="!cell.date" class="stat-cal-day stat-cal-day--blank" aria-hidden="true"></span>
        <button
          v-else
          type="button"
          class="stat-cal-day"
          :class="[
            `is-l${cellLevel(cell.date)}`,
            {
              'is-selected': cell.date === selectedDay,
              'is-outside': !dayMap.has(cell.date),
              'is-future': cell.date > todayKey,
            },
          ]"
          :disabled="!dayMap.has(cell.date)"
          :data-cal-date="cell.date"
          :aria-pressed="cell.date === selectedDay"
          :aria-label="cellLabel(cell.date)"
          :title="cellLabel(cell.date)"
          @click="selectDay(cell.date)"
          @keydown="onDayKeydown($event, cell.date)"
        >
          <span class="stat-cal-day__num">{{ cell.day }}</span>
          <template v-if="dayMap.has(cell.date)">
            <span v-if="dayMap.get(cell.date)!.study_minutes > 0" class="stat-cal-day__mins">
              {{ dayMap.get(cell.date)!.study_minutes }}
            </span>
            <span v-else class="stat-cal-day__dot" aria-hidden="true">·</span>
          </template>
        </button>
      </template>
    </div>

    <div class="stat-calendar__foot">
      <span>日均按有学习分钟的自然日计算</span>
      <button type="button" class="stat-link-btn" @click="emit('help')">
        <span aria-hidden="true">ⓘ</span> 指标说明
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import type { HeatmapCell } from '../../api/statistics.ts'
import {
  heatCoordKey,
  defaultHeatSelection,
  heatLevel,
  heatmapIndex,
  moveHeatSelection,
  type HeatSelection,
} from '../../lib/statistics.ts'

const props = defineProps<{
  cells: HeatmapCell[]
  selection: HeatSelection | null
}>()

const emit = defineEmits<{
  select: [selection: HeatSelection]
}>()

const root = ref<HTMLElement | null>(null)
const scrollBox = ref<HTMLElement | null>(null)
const weekdays = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
const hours = Array.from({ length: 24 }, (_, hour) => hour)

const index = computed(() => heatmapIndex(props.cells))
const maxMinutes = computed(() => Math.max(0, ...props.cells.map((cell) => cell.seat_minutes)))
const selectedCell = computed(() => {
  if (!props.selection) return null
  return index.value.get(heatCoordKey(props.selection.weekday, props.selection.hour)) ?? null
})

function pad2(value: number): string {
  return String(value).padStart(2, '0')
}

function hourLabel(hour: number): string {
  return `${pad2(hour)}:00–${pad2(hour + 1)}:00`
}

function cellFor(weekday: number, hour: number): HeatmapCell | null {
  return index.value.get(heatCoordKey(weekday, hour)) ?? null
}

function levelFor(weekday: number, hour: number): number {
  const cell = cellFor(weekday, hour)
  if (!cell) return 0
  return heatLevel(cell.seat_minutes, maxMinutes.value)
}

function isSelected(weekday: number, hour: number): boolean {
  return props.selection?.weekday === weekday && props.selection?.hour === hour
}

function cellAria(weekday: number, hour: number): string {
  const cell = cellFor(weekday, hour)
  return `${weekdays[weekday - 1]} ${hourLabel(hour)}，${cell?.seat_minutes ?? 0} 座分钟`
}

function choose(weekday: number, hour: number): void {
  emit('select', { weekday, hour })
}

function focusCell(selection: HeatSelection): void {
  void nextTick(() => {
    const target = root.value?.querySelector<HTMLElement>(
      `[data-heat="${heatCoordKey(selection.weekday, selection.hour)}"]`,
    )
    target?.focus()
  })
}

function onCellKeydown(event: KeyboardEvent, weekday: number, hour: number): void {
  let deltaWeekday = 0
  let deltaHour = 0
  if (event.key === 'ArrowUp') deltaWeekday = -1
  else if (event.key === 'ArrowDown') deltaWeekday = 1
  else if (event.key === 'ArrowLeft') deltaHour = -1
  else if (event.key === 'ArrowRight') deltaHour = 1
  else return
  event.preventDefault()
  const next = moveHeatSelection({ weekday, hour }, deltaWeekday, deltaHour)
  emit('select', next)
  focusCell(next)
}

function stepSelection(deltaWeekday: number, deltaHour: number): void {
  const base = props.selection ?? defaultHeatSelection(props.cells) ?? { weekday: 1, hour: 0 }
  emit('select', moveHeatSelection(base, deltaWeekday, deltaHour))
}

function scrollToTeaching(): void {
  const box = scrollBox.value
  if (!box || box.scrollWidth <= box.clientWidth + 1) return
  const target = box.querySelector<HTMLElement>('[data-heat="1-8"]')
  if (!target) return
  const boxRect = box.getBoundingClientRect()
  const targetRect = target.getBoundingClientRect()
  const label = box.querySelector<HTMLElement>('.stat-heat__weekday')
  const labelWidth = label?.getBoundingClientRect().width ?? 44
  const delta = targetRect.left - boxRect.left - labelWidth - 4
  box.scrollLeft = Math.max(0, box.scrollLeft + delta)
}

const readout = computed(() => {
  if (!selectedCell.value || !props.selection) {
    return `点击或使用方向键查看单元格数值 · 最大值 ${maxMinutes.value} 座分钟`
  }
  const { weekday, hour } = props.selection
  return `${weekdays[weekday - 1]} ${hourLabel(hour)}　${selectedCell.value.seat_minutes} 座分钟　·　最大值 ${maxMinutes.value} 座分钟`
})

watch(() => props.cells, () => { void nextTick(scrollToTeaching) })
onMounted(() => { void nextTick(scrollToTeaching) })
</script>

<template>
  <section ref="root" class="stat-card stat-heat-card" aria-label="预约时段热力图">
    <div class="stat-heat__head">
      <div>
        <h2>预约时段热力图</h2>
        <p>按星期与小时累计 · 预约覆盖座分钟，含未到场</p>
      </div>
      <div class="stat-legend" aria-label="热力颜色图例">
        <span>少</span>
        <i v-for="level in 6" :key="level" class="stat-legend__swatch" :class="`is-l${level - 1}`"></i>
        <span>多</span>
      </div>
    </div>

    <div
      ref="scrollBox"
      class="stat-heat__scroll"
      role="group"
      aria-label="预约时段热力图，星期为行，0 到 23 时为列"
    >
      <div class="stat-heat__grid">
        <div class="stat-heat__corner" aria-hidden="true">时</div>
        <div v-for="hour in hours" :key="`hour-${hour}`" class="stat-heat__hour" aria-hidden="true">
          {{ pad2(hour) }}
        </div>
        <template v-for="weekday in 7" :key="`row-${weekday}`">
          <div class="stat-heat__weekday">{{ weekdays[weekday - 1] }}</div>
          <button
            v-for="hour in hours"
            :key="`cell-${weekday}-${hour}`"
            type="button"
            class="stat-heat__cell"
            :class="[`is-l${levelFor(weekday, hour)}`, { 'is-selected': isSelected(weekday, hour) }]"
            :data-heat="heatCoordKey(weekday, hour)"
            :aria-pressed="isSelected(weekday, hour)"
            :aria-label="cellAria(weekday, hour)"
            :title="cellAria(weekday, hour)"
            @click="choose(weekday, hour)"
            @keydown="onCellKeydown($event, weekday, hour)"
          ></button>
        </template>
      </div>
    </div>

    <div class="stat-heat__readout" role="status" aria-live="polite">{{ readout }}</div>
    <div class="stat-heat__stepper" role="group" aria-label="热力图时段微调">
      <button type="button" class="stat-heat-step" @click="stepSelection(0, -1)">← 前一小时</button>
      <button type="button" class="stat-heat-step" @click="stepSelection(0, 1)">后一小时 →</button>
      <button type="button" class="stat-heat-step" @click="stepSelection(-1, 0)">↑ 上一行</button>
      <button type="button" class="stat-heat-step" @click="stepSelection(1, 0)">↓ 下一行</button>
    </div>
    <p class="stat-heat__note">
      文字单位：座分钟 · 日期类型：预约计划开始日 · 时间边界：00:00–24:00 · 颜色按当前结果最大值分五档，0 单独一档
    </p>
  </section>
</template>

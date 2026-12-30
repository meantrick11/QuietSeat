<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { RoomSeat } from '../api/types'
import { findNextSeat, firstSelectableSeat, type NavDirection, type NavSeat } from '../lib/keyboardNav'
import type { SeatGeometry, SeatMapLayout } from '../lib/seatLayout'
import {
  classifySeat,
  seatAriaLabel,
  seatFacilityLabels,
  seatStateLabel,
  type SeatClassification,
  type SeatFacilityFilters,
} from '../lib/seatState'
import { isZoomed, panScroll, preserveScrollCenter } from '../lib/viewport'

export type MapDoor = 'top' | 'bottom' | 'left' | 'right'

interface SeatEntry {
  seat: RoomSeat
  geometry: SeatGeometry
  classification: SeatClassification
  ariaLabel: string
  facilities: string[]
  stateClass: string
}

const props = defineProps<{
  seats: RoomSeat[]
  layout: SeatMapLayout
  selectedId: number | null
  filters: SeatFacilityFilters
  ownSeatIds: Set<number>
  zoom: number
  disabled?: boolean
  roomName: string
  door?: MapDoor | null
  variant?: 'student' | 'admin'
  busySeatIds?: ReadonlySet<number>
}>()

const emit = defineEmits<{ toggle: [seatId: number] }>()

const viewportRef = ref<HTMLDivElement | null>(null)
const focusedId = ref<number | null>(null)
const dragging = ref(false)
const suppressClick = ref(false)
let dragState: { startX: number; startY: number; left: number; top: number; moved: boolean } | null = null
let suppressTimer: number | undefined

const compact = computed(() => props.layout.metrics.seatWidth < 60)

const entries = computed<SeatEntry[]>(() => {
  const geometryById = new Map(props.layout.seats.map((item) => [item.id, item]))
  const result: SeatEntry[] = []
  for (const seat of props.seats) {
    const geometry = geometryById.get(seat.id)
    if (!geometry) continue
    if (props.variant === 'admin') {
      const busy = Boolean(props.busySeatIds?.has(seat.id))
      const baseState = seat.status === 'MAINTENANCE'
        ? 'maintenance'
        : seat.status === 'DISABLED' ? 'disabled' : busy ? 'busy' : 'available'
      const selected = props.selectedId === seat.id
      const state = selected ? 'selected' : baseState
      const classification: SeatClassification = {
        state,
        selectable: true,
        matchesFilters: true,
        label: seatStateLabel(state),
      }
      const baseLabel = seat.status === 'MAINTENANCE'
        ? '维修'
        : seat.status === 'DISABLED' ? '停用' : busy ? '存在有效预约' : '正常'
      result.push({
        seat,
        geometry,
        classification,
        ariaLabel: `${seat.seat_number}，管理员维护对象，${baseLabel}${selected ? '，已选中' : ''}`,
        facilities: seatFacilityLabels(seat),
        stateClass: `seat--${state}${selected && baseState !== 'available' ? ` seat--admin-base-${baseState}` : ''}`,
      })
      continue
    }
    const classified = classifySeat(seat, props.filters, props.selectedId, props.ownSeatIds)
    const classification = props.disabled && classified.selectable
      ? { ...classified, selectable: false }
      : classified
    const mismatch = !classification.matchesFilters && classification.state !== 'filtered'
    result.push({
      seat,
      geometry,
      classification,
      ariaLabel: `${seatAriaLabel(seat, classification)}${mismatch ? '，不符筛选' : ''}`,
      facilities: seatFacilityLabels(seat),
      stateClass: `seat--${classification.state}${mismatch ? ' seat--mismatch' : ''}`,
    })
  }
  return result
})

const navSeats = computed<NavSeat[]>(() => entries.value.map((entry) => ({
  id: entry.seat.id,
  x: entry.geometry.centerX,
  y: entry.geometry.centerY,
  row: entry.geometry.row,
  col: entry.geometry.col,
  selectable: entry.classification.selectable,
})))

const tabbableId = computed<number | null>(() => {
  const selectable = navSeats.value.filter((seat) => seat.selectable)
  if (!selectable.length) return null
  if (props.selectedId !== null && selectable.some((seat) => seat.id === props.selectedId)) return props.selectedId
  if (focusedId.value !== null && selectable.some((seat) => seat.id === focusedId.value)) return focusedId.value
  return firstSelectableSeat(navSeats.value)
})

function isTabbable(entry: SeatEntry): boolean {
  return entry.classification.selectable && entry.seat.id === tabbableId.value
}

function badgeGeometry(entry: SeatEntry) {
  const radius = compact.value ? 6 : 8
  const inset = compact.value ? 4 : 5
  const cx = entry.geometry.x + entry.geometry.width - inset
  const cy = entry.geometry.y + inset
  return { cx, cy, r: radius, fontSize: compact.value ? 8 : 10 }
}

function glyphCursor(entry: SeatEntry) {
  return entry.classification.selectable ? 'pointer' : 'default'
}

function focusRing(entry: SeatEntry) {
  const g = entry.geometry
  const pad = compact.value ? 4 : 6
  return {
    x: g.x - pad,
    y: g.y - pad,
    width: g.width + pad * 2,
    height: g.chairY + g.chairHeight - g.y + pad * 2,
    rx: compact.value ? 7 : 10,
  }
}

function focusSeat(id: number): void {
  const root = viewportRef.value
  if (!root) return
  const element = root.querySelector<SVGGElement>(`[data-seat-id="${id}"]`)
  if (!element) return
  focusedId.value = id
  element.focus()
}

function onSeatFocus(entry: SeatEntry): void {
  focusedId.value = entry.seat.id
}

function onSeatClick(entry: SeatEntry): void {
  if (suppressClick.value) return
  if (!entry.classification.selectable) return
  focusedId.value = entry.seat.id
  emit('toggle', entry.seat.id)
}

function onSeatKeydown(event: KeyboardEvent, entry: SeatEntry): void {
  const directions: Record<string, NavDirection> = {
    ArrowLeft: 'left',
    ArrowRight: 'right',
    ArrowUp: 'up',
    ArrowDown: 'down',
  }
  const direction = directions[event.key]
  if (direction) {
    event.preventDefault()
    const nextId = findNextSeat(navSeats.value, entry.seat.id, direction)
    if (nextId !== null) focusSeat(nextId)
    return
  }
  if (event.key === 'Enter' || event.key === ' ' || event.key === 'Spacebar') {
    event.preventDefault()
    onSeatClick(entry)
  }
}

function onPointerDown(event: PointerEvent): void {
  if (!isZoomed(props.zoom) || event.pointerType !== 'mouse' || event.button !== 0) return
  const target = event.target as Element | null
  if (target?.closest('.seat')) return
  const viewport = viewportRef.value
  if (!viewport) return
  dragState = {
    startX: event.clientX,
    startY: event.clientY,
    left: viewport.scrollLeft,
    top: viewport.scrollTop,
    moved: false,
  }
  dragging.value = true
  viewport.setPointerCapture?.(event.pointerId)
  event.preventDefault()
}

function onPointerMove(event: PointerEvent): void {
  const viewport = viewportRef.value
  if (!dragState || !viewport) return
  const dx = event.clientX - dragState.startX
  const dy = event.clientY - dragState.startY
  if (Math.abs(dx) > 4 || Math.abs(dy) > 4) dragState.moved = true
  const next = panScroll(
    { left: dragState.left, top: dragState.top },
    { x: dx, y: dy },
    { width: viewport.scrollWidth, height: viewport.scrollHeight },
    { width: viewport.clientWidth, height: viewport.clientHeight },
  )
  viewport.scrollLeft = next.left
  viewport.scrollTop = next.top
}

function finishDrag(event?: PointerEvent): void {
  if (!dragState) return
  const moved = dragState.moved
  dragState = null
  dragging.value = false
  if (event && viewportRef.value?.hasPointerCapture?.(event.pointerId)) {
    viewportRef.value.releasePointerCapture(event.pointerId)
  }
  if (moved) {
    suppressClick.value = true
    if (suppressTimer !== undefined) window.clearTimeout(suppressTimer)
    suppressTimer = window.setTimeout(() => {
      suppressClick.value = false
      suppressTimer = undefined
    }, 0)
  }
}

watch(() => props.zoom, (newZoom, oldZoom) => {
  const viewport = viewportRef.value
  if (!viewport) return
  const previous = {
    left: viewport.scrollLeft,
    top: viewport.scrollTop,
    width: viewport.scrollWidth,
    height: viewport.scrollHeight,
    clientWidth: viewport.clientWidth,
    clientHeight: viewport.clientHeight,
  }
  void nextTick(() => {
    if (!viewportRef.value) return
    if (newZoom === 1) {
      viewportRef.value.scrollLeft = 0
      viewportRef.value.scrollTop = 0
      return
    }
    if (newZoom === oldZoom) return
    viewportRef.value.scrollLeft = preserveScrollCenter(
      previous.left, previous.width, viewportRef.value.scrollWidth, previous.clientWidth,
    )
    viewportRef.value.scrollTop = preserveScrollCenter(
      previous.top, previous.height, viewportRef.value.scrollHeight, previous.clientHeight,
    )
  })
})

watch(() => props.layout.width, () => {
  if (props.zoom === 1 && viewportRef.value) {
    viewportRef.value.scrollLeft = 0
    viewportRef.value.scrollTop = 0
  }
})

onBeforeUnmount(() => {
  if (suppressTimer !== undefined) window.clearTimeout(suppressTimer)
})

const doorLabelPosition = computed(() => {
  const layout = props.layout
  const pad = layout.metrics.padY
  if (props.door === 'top') return { x: layout.width / 2, y: Math.max(11, pad / 2 + 2), anchor: 'middle' }
  if (props.door === 'bottom') return { x: layout.width / 2, y: layout.height - Math.max(5, pad / 2 - 8), anchor: 'middle' }
  if (props.door === 'left') return { x: layout.metrics.padX / 2, y: layout.height / 2, anchor: 'middle' }
  if (props.door === 'right') return { x: layout.width - layout.metrics.padX / 2, y: layout.height / 2, anchor: 'middle' }
  return null
})
</script>

<template>
  <div
    ref="viewportRef"
    class="seat-map-viewport"
    :class="{ 'is-zoomed': isZoomed(zoom), 'is-dragging': dragging }"
    :style="{ aspectRatio: layout.width > 0 && layout.height > 0 ? `${layout.width} / ${layout.height}` : undefined }"
    @pointerdown="onPointerDown"
    @pointermove="onPointerMove"
    @pointerup="finishDrag($event)"
    @pointercancel="finishDrag($event)"
  >
    <div class="seat-map-canvas" :style="{ width: `${Math.round(zoom * 100)}%` }">
      <svg
        class="seat-map-svg"
        :class="{ 'is-compact': compact }"
        :viewBox="`0 0 ${layout.width} ${layout.height}`"
        preserveAspectRatio="xMidYMid meet"
        role="group"
        :aria-label="`${roomName}座位平面图，共 ${layout.seats.length} 座`"
      >
        <defs>
          <pattern id="seat-map-grid" width="20" height="20" patternUnits="userSpaceOnUse">
            <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#dceae5" stroke-width="1" />
          </pattern>
          <pattern id="seat-repair-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="8" height="8" fill="#f8ead8" />
            <rect width="3" height="8" fill="#d8a05a" />
          </pattern>
          <pattern id="seat-disabled-hatch" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
            <rect width="8" height="8" fill="#eceeed" />
            <rect width="2" height="8" fill="#9aa5a1" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="url(#seat-map-grid)" />
        <text
          v-if="doorLabelPosition"
          class="seat-map-door"
          :x="doorLabelPosition.x"
          :y="doorLabelPosition.y"
          :text-anchor="doorLabelPosition.anchor"
        >入口</text>

        <g
          v-for="entry in entries"
          :key="entry.seat.id"
          class="seat"
          :class="entry.stateClass"
          :data-seat-id="entry.seat.id"
          :data-seat-number="entry.seat.seat_number"
          :data-seat-state="entry.classification.state"
          :data-seat-rotation="entry.geometry.rotation"
          :data-seat-x="entry.geometry.x"
          :data-seat-y="entry.geometry.y"
          role="button"
          :tabindex="isTabbable(entry) ? 0 : -1"
          :aria-label="entry.ariaLabel"
          :aria-pressed="entry.classification.state === 'selected' ? 'true' : 'false'"
          :aria-disabled="entry.classification.selectable ? 'false' : 'true'"
          :style="{ cursor: glyphCursor(entry) }"
          @click="onSeatClick(entry)"
          @keydown="onSeatKeydown($event, entry)"
          @focus="onSeatFocus(entry)"
        >
          <g class="seat__glyph" :transform="`rotate(${entry.geometry.rotation} ${entry.geometry.centerX} ${entry.geometry.centerY})`">
            <rect
              class="seat__focus-ring"
              v-bind="focusRing(entry)"
              fill="none"
            />
            <rect
              class="seat__hit"
              :x="entry.geometry.x - 2"
              :y="entry.geometry.y - 2"
              :width="entry.geometry.width + 4"
              :height="entry.geometry.chairY + entry.geometry.chairHeight - entry.geometry.y + 4"
              fill="transparent"
            />
            <rect
              class="seat__desk"
              :x="entry.geometry.x"
              :y="entry.geometry.y"
              :width="entry.geometry.width"
              :height="entry.geometry.height"
              :rx="compact ? 6 : 8"
              stroke-width="1.5"
            />
            <rect
              class="seat__chair"
              :x="entry.geometry.chairX"
              :y="entry.geometry.chairY"
              :width="entry.geometry.chairWidth"
              :height="entry.geometry.chairHeight"
              rx="2"
            />
          </g>

          <text
            class="seat__number"
            :x="entry.geometry.centerX"
            :y="entry.geometry.centerY"
            text-anchor="middle"
            dominant-baseline="central"
          >{{ entry.seat.seat_number }}</text>

          <g v-if="entry.classification.state === 'selected'" class="seat__badge seat__badge--selected" pointer-events="none">
            <circle
              :cx="badgeGeometry(entry).cx"
              :cy="badgeGeometry(entry).cy"
              :r="badgeGeometry(entry).r"
            />
            <path
              :d="`M ${badgeGeometry(entry).cx - badgeGeometry(entry).r * 0.42} ${badgeGeometry(entry).cy} L ${badgeGeometry(entry).cx - badgeGeometry(entry).r * 0.08} ${badgeGeometry(entry).cy + badgeGeometry(entry).r * 0.34} L ${badgeGeometry(entry).cx + badgeGeometry(entry).r * 0.46} ${badgeGeometry(entry).cy - badgeGeometry(entry).r * 0.36}`"
              fill="none"
              stroke="#ffffff"
              :stroke-width="compact ? 1.5 : 2"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
          </g>
          <g v-else-if="entry.classification.state === 'mine'" class="seat__badge seat__badge--mine" pointer-events="none">
            <circle :cx="badgeGeometry(entry).cx" :cy="badgeGeometry(entry).cy" :r="badgeGeometry(entry).r" />
            <text
              :x="badgeGeometry(entry).cx"
              :y="badgeGeometry(entry).cy"
              :font-size="badgeGeometry(entry).fontSize"
              text-anchor="middle"
              dominant-baseline="central"
            >我</text>
          </g>
          <g v-else-if="entry.classification.state === 'maintenance'" class="seat__badge seat__badge--maintenance" pointer-events="none">
            <circle :cx="badgeGeometry(entry).cx" :cy="badgeGeometry(entry).cy" :r="badgeGeometry(entry).r" />
            <text
              :x="badgeGeometry(entry).cx"
              :y="badgeGeometry(entry).cy + 0.5"
              :font-size="badgeGeometry(entry).fontSize + 1"
              font-weight="700"
              text-anchor="middle"
              dominant-baseline="central"
            >!</text>
          </g>
          <g v-else-if="entry.classification.state === 'disabled'" class="seat__badge seat__badge--disabled" pointer-events="none">
            <circle :cx="badgeGeometry(entry).cx" :cy="badgeGeometry(entry).cy" :r="badgeGeometry(entry).r" />
            <text
              :x="badgeGeometry(entry).cx"
              :y="badgeGeometry(entry).cy + 0.5"
              :font-size="badgeGeometry(entry).fontSize + 2"
              font-weight="700"
              text-anchor="middle"
              dominant-baseline="central"
            >×</text>
          </g>
        </g>
      </svg>
    </div>
  </div>
</template>

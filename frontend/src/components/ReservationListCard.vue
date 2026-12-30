<script setup lang="ts">
import { computed } from 'vue'
import RoomScene from './RoomScene.vue'
import {
  buildReservationTimeline,
  checkInWindow,
  classifyReservation,
  currentStudyMinutes,
  formatReservationDate,
  formatReservationTimeRange,
  formatStudyMinutes,
  isTerminalStatus,
  shanghaiDateTime,
  studyMinutes,
  type ReservationLike,
} from '../lib/reservationState'
import type { ReservationDisplay } from '../lib/reservationCatalog'

const props = withDefaults(defineProps<{
  reservation: ReservationLike
  display: ReservationDisplay
  nowMs: number
  variant?: 'current' | 'history'
  busy?: boolean
  showDetail?: boolean
}>(), {
  variant: 'current',
  busy: false,
  showDetail: true,
})

const emit = defineEmits<{
  cancel: []
  'check-in': []
  'check-out': []
  detail: []
  reselect: []
  refresh: []
}>()

const view = computed(() => classifyReservation(props.reservation, props.nowMs))
const terminal = computed(() => isTerminalStatus(props.reservation.status))
const historyCard = computed(() => props.variant === 'history' || terminal.value)
const startParts = computed(() => shanghaiDateTime(props.reservation.start_time))
const dateLabel = computed(() => formatReservationDate(props.reservation.start_time))
const timeLabel = computed(() => formatReservationTimeRange(props.reservation.start_time, props.reservation.end_time))
const checkInWindowText = computed(() => checkInWindow(props.reservation.start_time))
const seatLabel = computed(() => props.display.seatNumber ?? '—')
const tagText = computed(() => {
  if (!props.display.mapped) return '座位信息待核对'
  return props.display.facilities.length ? props.display.facilities.join(' · ') : '基础座位'
})
const roomPrimary = computed(() => (
  props.display.mapped
    ? props.display.roomName ?? `座位信息暂不可用 · 预约 #${props.reservation.id}`
    : props.display.fallbackLabel ?? `座位信息暂不可用 · 预约 #${props.reservation.id}`
))
const checkedInText = computed(() => shanghaiDateTime(props.reservation.check_in_time)?.time ?? '—')
const completedMinutes = computed(() => studyMinutes(props.reservation))
const ongoingMinutes = computed(() => currentStudyMinutes(props.reservation, props.nowMs))

const subLine = computed(() => {
  if (!props.display.mapped) return '房间与座位映射暂不可用'
  const base = `${props.display.building} · ${props.display.floor} 层`
  if (view.value.stage === 'booked-waiting' || view.value.stage === 'booked-checkin' || view.value.stage === 'booked-checkin-only') {
    return `${base} · ${checkInWindowText.value?.to ?? '开始后 15 分钟'} 前签到`
  }
  if (view.value.stage === 'booked-overdue') return `${base} · 状态确认中，请刷新`
  if (view.value.stage === 'checked-in-early') return `${base} · ${checkedInText.value} 已签到，等待开始计时`
  if (view.value.stage === 'studying') {
    return ongoingMinutes.value === null
      ? `${base} · 正在学习中`
      : `${base} · 正在学习 ${formatStudyMinutes(ongoingMinutes.value)}`
  }
  if (view.value.stage === 'checked-in-pending') return `${base} · ${checkedInText.value} 已签到，等待结算`
  if (view.value.stage === 'completed') return `${base} · 学习 ${formatStudyMinutes(completedMinutes.value)}`
  if (view.value.stage === 'cancelled') return base
  if (view.value.stage === 'no-show') return `${base} · 未签到违约`
  return `${base} · 状态待核对`
})

const timeline = computed(() => buildReservationTimeline(props.reservation, props.nowMs))
const showTimeline = computed(() => props.variant === 'current' && !terminal.value && timeline.value.length > 0)
const timelineCaption = computed(() => {
  if (!props.display.mapped) return props.display.fallbackLabel ?? `预约 #${props.reservation.id}`
  return `${props.display.roomName} · ${props.display.seatNumber} / ${dateLabel.value}`
})
</script>

<template>
  <article
    class="reservation-list-item"
    :class="[`is-${variant}`, `tone-${view.tone}`]"
    :data-reservation-id="reservation.id"
    :aria-label="`预约 #${reservation.id} ${seatLabel}`"
  >
    <div class="reservation-card">
      <div class="reservation-card__seat">
        <span class="reservation-card__status" :class="`tone-${view.tone}`">{{ view.statusLabel }}</span>
        <strong class="reservation-card__number" :class="{ 'is-empty': !display.mapped }">{{ seatLabel }}</strong>
        <span v-if="display.mapped" class="reservation-card__facility">{{ tagText }}</span>
      </div>

      <div class="reservation-card__divider" aria-hidden="true"></div>

      <div class="reservation-card__info">
        <h2 class="reservation-card__room">{{ roomPrimary }}</h2>
        <p class="reservation-card__when">{{ dateLabel }}　{{ timeLabel }}</p>
        <p class="reservation-card__sub" :class="{ 'is-alert': view.tone === 'invalid' }">{{ subLine }}</p>
      </div>

      <div class="reservation-card__art" aria-hidden="true">
        <RoomScene v-if="display.roomName" :name="display.roomName" />
      </div>

      <div class="reservation-card__actions">
        <template v-if="historyCard">
          <button
            v-if="showDetail"
            type="button"
            class="reservation-action reservation-action--ghost"
            @click="emit('detail')"
          >
            详情
          </button>
          <button type="button" class="reservation-action reservation-action--ghost" @click="emit('reselect')">
            再次选座
          </button>
        </template>
        <template v-else>
          <button
            v-if="showDetail"
            type="button"
            class="reservation-action reservation-action--ghost"
            :disabled="busy"
            @click="emit('detail')"
          >
            详情
          </button>
          <button
            v-if="view.stage === 'booked-waiting' || view.stage === 'booked-checkin' || view.stage === 'booked-checkin-only' || view.stage === 'booked-overdue'"
            type="button"
            class="reservation-action reservation-action--ghost"
            :disabled="!view.canCancel || busy"
            :title="view.canCancel ? '' : view.cancelReason"
            @click="emit('cancel')"
          >
            取消预约
          </button>
          <button
            v-if="reservation.status === 'BOOKED'"
            type="button"
            class="reservation-action primary"
            :disabled="!view.canCheckIn || busy"
            :title="view.canCheckIn ? '' : view.checkInReason"
            @click="emit('check-in')"
          >
            签到
          </button>
          <button
            v-if="reservation.status === 'CHECKED_IN'"
            type="button"
            class="reservation-action primary"
            :disabled="!view.canFinish || busy"
            :title="view.canFinish ? '' : view.finishReason"
            @click="emit('check-out')"
          >
            提前结束
          </button>
          <button
            v-if="view.stage === 'booked-overdue' || view.stage === 'checked-in-pending' || view.stage === 'invalid'"
            type="button"
            class="reservation-action reservation-action--ghost"
            :disabled="busy"
            @click="emit('refresh')"
          >
            刷新状态
          </button>
        </template>
      </div>
    </div>

    <div v-if="showTimeline" class="reservation-timeline-panel">
      <p class="reservation-timeline-panel__caption">{{ timelineCaption }}</p>
      <ol class="reservation-timeline-panel__track" aria-label="预约时间线">
        <li v-for="step in timeline" :key="`${step.label}-${step.time}`" :class="`is-${step.state}`">
          <span class="reservation-timeline-panel__dot" aria-hidden="true"></span>
          <strong class="reservation-timeline-panel__time">{{ step.time }}</strong>
          <span class="reservation-timeline-panel__label">{{ step.label }}</span>
          <span class="reservation-timeline-panel__hint">{{ step.hint }}</span>
        </li>
      </ol>
    </div>
  </article>
</template>

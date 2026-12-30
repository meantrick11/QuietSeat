<script setup lang="ts">
import { computed } from 'vue'
import {
  checkInWindow,
  classifyReservation,
  currentStudyMinutes,
  formatReservationDate,
  formatReservationTimeRange,
  formatStudyMinutes,
  isTerminalStatus,
  parseInstant,
  shanghaiDateTime,
  studyMinutes,
  type ReservationLike,
} from '../lib/reservationState'
import type { ReservationDisplay } from '../lib/reservationCatalog'
import type { ReservationActionKind } from '../lib/reservationCoordinator'

const props = withDefaults(defineProps<{
  reservation: ReservationLike
  display: ReservationDisplay
  nowMs: number
  variant?: 'current' | 'history' | 'detail'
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
const endParts = computed(() => shanghaiDateTime(props.reservation.end_time))
const dateLabel = computed(() => formatReservationDate(props.reservation.start_time))
const timeLabel = computed(() => formatReservationTimeRange(props.reservation.start_time, props.reservation.end_time))
const checkInWindowText = computed(() => checkInWindow(props.reservation.start_time))
const roomLine = computed(() => {
  if (!props.display.mapped) return props.display.fallbackLabel ?? `座位信息暂不可用 · 预约 #${props.reservation.id}`
  return `${props.display.roomName} · ${props.display.building} · ${props.display.floor} 层`
})
const seatLabel = computed(() => props.display.seatNumber ?? '—')
const tagText = computed(() => {
  if (!props.display.mapped) return '座位信息待核对'
  return props.display.facilities.length ? props.display.facilities.join(' · ') : '基础座位'
})
const completedMinutes = computed(() => studyMinutes(props.reservation))
const ongoingMinutes = computed(() => currentStudyMinutes(props.reservation, props.nowMs))
const checkedInText = computed(() => shanghaiDateTime(props.reservation.check_in_time)?.time ?? '—')
const cancelledText = computed(() => shanghaiDateTime(props.reservation.cancelled_at)?.display ?? null)

const stageNote = computed(() => {
  if (view.value.stage === 'booked-waiting') {
    return `签到将于 ${checkInWindowText.value?.from ?? '开始前 10 分钟'} 开放，可先取消预约。`
  }
  if (view.value.stage === 'booked-checkin') {
    return `签到窗口已开放，${checkInWindowText.value?.to ?? '开始后 15 分钟'} 截止。`
  }
  if (view.value.stage === 'booked-checkin-only') {
    return `预约已开始，仅可签到，签到将于 ${checkInWindowText.value?.to ?? '开始后 15 分钟'} 截止。`
  }
  if (view.value.stage === 'booked-overdue') {
    return '签到时间已截止，正在确认最新预约状态，请刷新后查看。'
  }
  if (view.value.stage === 'checked-in-early') {
    return `已记录签到，将从 ${startParts.value?.time ?? '计划开始时间'} 开始计时，开始前不可提前结束。`
  }
  if (view.value.stage === 'studying') {
    return ongoingMinutes.value === null
      ? '正在学习中，请按计划结束或提前结束。'
      : `正在学习中，已学习 ${formatStudyMinutes(ongoingMinutes.value)}。`
  }
  if (view.value.stage === 'checked-in-pending') {
    return '计划时段已结束，等待服务端结算，请刷新后查看。'
  }
  if (view.value.stage === 'completed') {
    return `已完成学习，实际学习 ${formatStudyMinutes(completedMinutes.value)}。`
  }
  if (view.value.stage === 'cancelled') {
    return cancelledText.value ? `已于 ${cancelledText.value} 取消，座位已重新开放。` : '预约已取消，座位已重新开放。'
  }
  if (view.value.stage === 'no-show') {
    return '签到时间已截止且未签到，已按违约记录处理。'
  }
  return '当前状态暂不可执行操作，请刷新后查看最新状态。'
})

interface TimelineStep {
  label: string
  time: string
  state: 'done' | 'current' | 'upcoming' | 'alert'
}

const timeline = computed<TimelineStep[]>(() => {
  if (view.value.stage === 'booked-waiting' || view.value.stage === 'booked-checkin' || view.value.stage === 'booked-checkin-only' || view.value.stage === 'booked-overdue') {
    const window = checkInWindowText.value
    const openState: TimelineStep['state'] = view.value.stage === 'booked-waiting' ? 'upcoming' : 'done'
    const deadlineState: TimelineStep['state'] = view.value.stage === 'booked-waiting'
      ? 'upcoming'
      : view.value.stage === 'booked-overdue'
        ? 'alert'
        : 'current'
    return [
      { label: '开放签到', time: window?.from ?? '—', state: openState },
      { label: view.value.stage === 'booked-overdue' ? '签到截止已过' : '签到截止', time: window?.to ?? '—', state: deadlineState },
      { label: '计划结束', time: endParts.value?.time ?? '—', state: 'upcoming' },
    ]
  }
  if (view.value.stage === 'checked-in-early' || view.value.stage === 'studying' || view.value.stage === 'checked-in-pending') {
    const startState: TimelineStep['state'] = view.value.stage === 'checked-in-early'
      ? 'upcoming'
      : 'current'
    const endState: TimelineStep['state'] = view.value.stage === 'checked-in-pending' ? 'alert' : 'upcoming'
    return [
      { label: '已签到', time: checkedInText.value, state: 'done' },
      { label: '开始计时', time: startParts.value?.time ?? '—', state: startState },
      { label: view.value.stage === 'checked-in-pending' ? '计划结束 · 待结算' : '计划结束', time: endParts.value?.time ?? '—', state: endState },
    ]
  }
  return []
})

const historyTimeText = computed(() => {
  if (props.reservation.status === 'COMPLETED') return formatStudyMinutes(completedMinutes.value)
  return timeLabel.value
})
const historyTimeLabel = computed(() => {
  if (props.reservation.status === 'COMPLETED') return '学习时长'
  return '预约时段'
})
const showTimeline = computed(() => props.variant !== 'history' && terminal.value === false)
</script>

<template>
  <article
    class="reservation-ticket"
    :class="[`is-${variant}`, `tone-${view.tone}`]"
    :data-reservation-id="reservation.id"
    :aria-label="`预约 #${reservation.id} ${seatLabel}`"
  >
    <div class="reservation-ticket__head">
      <div class="reservation-ticket__seat">
        <strong class="reservation-ticket__big" :class="{ 'is-empty': !display.mapped }">{{ seatLabel }}</strong>
        <span class="reservation-ticket__tags">{{ tagText }}</span>
      </div>
      <span class="reservation-status" :class="`tone-${view.tone}`">{{ view.statusLabel }}</span>
    </div>

    <div class="reservation-ticket__room">
      <b>{{ roomLine }}</b>
      <span>{{ dateLabel }}　{{ timeLabel }}</span>
    </div>

    <dl class="reservation-ticket__meta">
      <div>
        <dt>预约编号</dt>
        <dd>#{{ reservation.id }}</dd>
      </div>
      <div>
        <dt>预约时段</dt>
        <dd>{{ startParts?.time ?? '—' }} – {{ endParts?.time ?? '—' }}</dd>
      </div>
      <div v-if="reservation.check_in_time">
        <dt>签到时间</dt>
        <dd>{{ checkedInText }}</dd>
      </div>
      <div v-if="reservation.status === 'COMPLETED'">
        <dt>{{ historyTimeLabel }}</dt>
        <dd>{{ historyTimeText }}</dd>
      </div>
    </dl>

    <p class="reservation-ticket__note" :class="{ 'is-alert': view.tone === 'invalid' }">{{ stageNote }}</p>

    <ol v-if="showTimeline && timeline.length" class="reservation-timeline" aria-label="预约时间线">
      <li v-for="step in timeline" :key="`${step.label}-${step.time}`" :class="`is-${step.state}`">
        <span class="reservation-timeline__dot" aria-hidden="true"></span>
        <span class="reservation-timeline__label">{{ step.label }}</span>
        <span class="reservation-timeline__time">{{ step.time }}</span>
      </li>
    </ol>

    <div v-if="historyCard" class="reservation-actions">
      <button v-if="showDetail" type="button" class="reservation-action reservation-action--ghost" @click="emit('detail')">
        查看详情
      </button>
      <button type="button" class="reservation-action primary" @click="emit('reselect')">
        再次选座
      </button>
    </div>

    <div v-else class="reservation-actions">
      <button v-if="showDetail" type="button" class="reservation-action reservation-action--ghost" :disabled="busy" @click="emit('detail')">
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
    </div>
  </article>
</template>

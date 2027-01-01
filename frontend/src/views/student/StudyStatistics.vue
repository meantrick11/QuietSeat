<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import type { StudentStatisticsResponse } from '../../api/statistics.ts'
import { fetchStudentStatistics } from '../../api/statistics.ts'
import AppDialog from '../../components/AppDialog.vue'
import CampusHero from '../../components/CampusHero.vue'
import StatePanel from '../../components/StatePanel.vue'
import StatisticsCalendar from '../../components/statistics/StatisticsCalendar.vue'
import StudentLayout from '../../layouts/StudentLayout.vue'
import {
  ADMIN_TIMEZONE,
  aggregateFrequentRooms,
  averageDailyMinutes,
  buildRangeQuery,
  buildStudentRangeFromQuery,
  chooseStudentInitialDay,
  formatAsOfClock,
  formatDateCn,
  formatDateTimeRange,
  formatMonthHeroTitle,
  monthRangeFor,
  resolveSelectedDay,
  shiftMonthKey,
  todayInShanghai,
  validateDateRange,
  validateStudentStatisticsPayload,
  type FrozenStatisticsContext,
} from '../../lib/statistics.ts'
import {
  StatisticsRequestController,
  type StatisticsState,
} from '../../lib/statisticsRequest.ts'
import { redirectOnStatisticsUnauthorized, statisticsAccountKey } from '../../stores/statistics.ts'
import { useAuth } from '../../stores/auth.ts'

const now = new Date()
const todayKey = todayInShanghai(now)
const route = useRoute()
const router = useRouter()
const { user } = useAuth()

const state = reactive<StatisticsState<StudentStatisticsResponse>>({
  status: 'idle',
  data: null,
  error: '',
  errorCode: '',
})
const range = reactive({ from: '', to: '' })
const routeDay = ref<string | null>(null)
const selectedDay = ref<string | null>(null)
const helpOpen = ref(false)

const accountKey = computed(() => statisticsAccountKey(user.value))

const controller = new StatisticsRequestController<StudentStatisticsResponse>({
  fetchData: (context, signal) => fetchStudentStatistics(context.from, context.to, { signal }),
  validate: (payload, context) => validateStudentStatisticsPayload(payload, context),
  onState: (next) => {
    state.status = next.status
    state.data = next.data
    state.error = next.error
    state.errorCode = next.errorCode
    if (next.status === 'success' && next.data) syncSelections(next.data)
  },
  onUnauthorized: () => {
    redirectOnStatisticsUnauthorized(router)
  },
})

function currentContext(): FrozenStatisticsContext | null {
  const key = accountKey.value
  if (!key) return null
  return {
    role: 'STUDENT',
    accountKey: key,
    from: range.from,
    to: range.to,
    room_id: null,
    timezone: ADMIN_TIMEZONE,
  }
}

function resetState(): void {
  state.status = 'idle'
  state.data = null
  state.error = ''
  state.errorCode = ''
}

function resetDerived(accountChanged: boolean): void {
  selectedDay.value = null
  if (accountChanged) helpOpen.value = false
}

function sameQuery(next: Record<string, string>): boolean {
  const current = route.query as Record<string, unknown>
  const keys = Object.keys(current)
  if (keys.length !== Object.keys(next).length) return false
  return Object.entries(next).every(([key, value]) => current[key] === value)
}

function updateRoute(
  next: { from: string; to: string; day: string | null },
  mode: 'push' | 'replace' = 'replace',
): void {
  const query = buildRangeQuery(next)
  if (sameQuery(query)) return
  const target = { name: 'statistics', query }
  void (mode === 'push' ? router.push(target) : router.replace(target))
}

function canonicalize(): void {
  const day = routeDay.value && routeDay.value >= range.from && routeDay.value <= range.to
    ? routeDay.value
    : null
  updateRoute({ from: range.from, to: range.to, day })
}

function readRoute(): boolean {
  const query = route.query as Record<string, unknown>
  const parsed = buildStudentRangeFromQuery(query, now)
  const hasFromTo = typeof query.from === 'string' && typeof query.to === 'string'
    && validateDateRange(query.from, query.to, todayKey) === null
  const rawDay = query.day
  const extraKeys = Object.keys(query).some((key) => !['from', 'to', 'day'].includes(key))
  const dayInvalid = rawDay !== undefined && parsed.day === null
  const changed = parsed.from !== range.from || parsed.to !== range.to
  range.from = parsed.from
  range.to = parsed.to
  routeDay.value = parsed.day
  if (!hasFromTo || parsed.hadInvalid || dayInvalid || extraKeys) canonicalize()
  return changed
}

watch(() => route.query, () => {
  const changed = readRoute()
  if (!changed && state.status === 'success' && state.data) {
    const parsedDay = routeDay.value
    if (parsedDay && state.data.days.some((row) => row.day === parsedDay)) {
      selectedDay.value = parsedDay
    } else if (!parsedDay && selectedDay.value && !state.data.days.some((row) => row.day === selectedDay.value)) {
      selectedDay.value = null
    }
  }
}, { immediate: true })

watch(
  [accountKey, () => range.from, () => range.to],
  ([key, from, to], previous) => {
    const accountChanged = !previous || key !== previous[0]
    const rangeChanged = !previous || from !== previous[1] || to !== previous[2]
    if (accountChanged) {
      controller.setAccount(key)
      resetDerived(true)
      resetState()
    } else if (rangeChanged) {
      selectedDay.value = null
    }
    if (!key) return
    const context = currentContext()
    if (!context || validateDateRange(from, to, todayKey)) return
    void controller.load(context)
  },
  { immediate: true },
)

function syncSelections(data: StudentStatisticsResponse): void {
  const dayKeys = data.days.map((row) => row.day)
  const routePreferred = routeDay.value && dayKeys.includes(routeDay.value)
    ? routeDay.value
    : chooseStudentInitialDay(data.days)
  const resolved = resolveSelectedDay(selectedDay.value, dayKeys, routePreferred)
  selectedDay.value = resolved
  if (resolved && routeDay.value !== resolved) {
    updateRoute({ from: data.meta.from, to: data.meta.to, day: resolved })
  }
}

function selectDay(day: string): void {
  if (!state.data?.days.some((row) => row.day === day)) return
  selectedDay.value = day
  updateRoute({ from: range.from, to: range.to, day }, 'push')
}

function stepSelectedDay(offset: number): void {
  if (!state.data || !selectedDay.value) return
  const index = state.data.days.findIndex((row) => row.day === selectedDay.value)
  const target = state.data.days[index + offset]
  if (!target) return
  selectDay(target.day)
}

const adjacentDays = computed(() => {
  if (!state.data || !selectedDay.value) return { prev: null as string | null, next: null as string | null }
  const index = state.data.days.findIndex((row) => row.day === selectedDay.value)
  return {
    prev: index > 0 ? state.data.days[index - 1].day : null,
    next: index >= 0 && index < state.data.days.length - 1 ? state.data.days[index + 1].day : null,
  }
})

const calendarMonthKey = computed(() => (range.from ? range.from.slice(0, 7) : range.to.slice(0, 7)))
const calendarMonthParts = computed(() => {
  const [year, month] = calendarMonthKey.value.split('-').map(Number)
  return { year, month }
})
const monthEyebrow = computed(() => `${calendarMonthParts.value.year}.${String(calendarMonthParts.value.month).padStart(2, '0')}`)
const monthTitle = computed(() => formatMonthHeroTitle(calendarMonthKey.value))
const canNextMonth = computed(() => shiftMonthKey(calendarMonthKey.value, 1) <= todayKey.slice(0, 7))

function goMonth(delta: number): void {
  const targetKey = shiftMonthKey(calendarMonthKey.value, delta)
  const targetRange = monthRangeFor(targetKey, todayKey)
  if (!targetRange) return
  updateRoute({ from: targetRange.from, to: targetRange.to, day: null }, 'push')
}

const dayMap = computed(() => new Map((state.data?.days ?? []).map((row) => [row.day, row])))
const selectedInfo = computed(() => (
  selectedDay.value ? dayMap.value.get(selectedDay.value) ?? null : null
))
const daySessions = computed(() => {
  const sessions = state.data?.sessions ?? []
  if (!selectedDay.value) return []
  return sessions
    .filter((session) => session.day === selectedDay.value)
    .slice()
    .sort((a, b) => a.start_time.localeCompare(b.start_time) || a.reservation_id - b.reservation_id)
})
const frequentRooms = computed(() => aggregateFrequentRooms(state.data?.sessions ?? []))
const maxRoomMinutes = computed(() => Math.max(1, ...frequentRooms.value.map((room) => room.study_minutes)))

const heroDuration = computed(() => {
  const minutes = state.data?.summary.study_minutes ?? 0
  const hours = Math.floor(minutes / 60)
  const rest = minutes % 60
  return { minutes, hours, rest }
})
const heroHint = computed(() => {
  if (state.status === 'loading' || state.status === 'idle') return '正在整理学习记录…'
  if (state.status === 'forbidden') return state.error || '当前账号无权查看学习足迹。'
  if (state.status === 'not-found') return '未找到对应的学习统计范围。'
  return state.error || '暂时无法读取学习统计，请稍后重试。'
})

function retry(): void {
  const context = currentContext()
  if (!context || validateDateRange(range.from, range.to, todayKey)) return
  void controller.load(context)
}

function roomBarWidth(minutes: number): string {
  return `${Math.max(4, (minutes / maxRoomMinutes.value) * 100)}%`
}

onBeforeUnmount(() => {
  controller.dispose()
})
</script>

<template>
  <StudentLayout>
    <div class="study-page">
      <section class="heroBox study-hero" aria-label="学习足迹概览">
        <CampusHero />
        <div class="heroBox__content">
          <span class="eyebrow">学习足迹　/　{{ monthEyebrow }}</span>
          <h1 class="study-hero__title">{{ monthTitle }}</h1>
          <template v-if="state.status === 'success' && state.data">
            <p
              class="study-hero__duration"
              :aria-label="`累计学习 ${state.data.summary.study_minutes} 分钟`"
            >
              <template v-if="heroDuration.minutes >= 60">
                <b>{{ heroDuration.hours }}</b><small>小时</small>
                <template v-if="heroDuration.rest > 0">
                  <b>{{ heroDuration.rest }}</b><small>分</small>
                </template>
              </template>
              <template v-else>
                <b>{{ heroDuration.minutes }}</b><small>分钟</small>
              </template>
            </p>
            <p class="study-hero__meta">
              <span>学习 <b>{{ state.data.summary.study_days }}</b> 天</span>
              <span>完成 <b>{{ state.data.summary.completed_count }}</b> 场</span>
              <span>日均 <b>{{ averageDailyMinutes(state.data.summary.study_minutes, state.data.summary.study_days) }}</b> 分钟</span>
              <span v-if="state.data.summary.no_show_count > 0" class="study-hero__noshow">
                违约 <b>{{ state.data.summary.no_show_count }}</b> 场
              </span>
            </p>
            <p class="study-hero__asof">数据截至 {{ formatAsOfClock(state.data.meta.as_of) }}（Asia/Shanghai）</p>
          </template>
          <p v-else class="study-hero__hint">
            <span v-if="state.status === 'loading' || state.status === 'idle'" class="spinner" aria-hidden="true"></span>
            {{ heroHint }}
          </p>
        </div>
      </section>

      <template v-if="state.status === 'success' && state.data">
        <div class="study-grid">
          <StatisticsCalendar
            :from="state.data.meta.from"
            :to="state.data.meta.to"
            :month-key="calendarMonthKey"
            :days="state.data.days"
            :selected-day="selectedDay"
            :today-key="todayKey"
            :can-next-month="canNextMonth"
            @select="selectDay"
            @prev="goMonth(-1)"
            @next="goMonth(1)"
            @help="helpOpen = true"
          />

          <section class="stat-card study-detail" aria-label="选中日期学习明细">
            <template v-if="selectedInfo && selectedDay">
              <div class="study-detail__head">
                <h2>{{ formatDateCn(selectedDay) }}</h2>
                <span class="stat-pill" :class="{ 'stat-pill--warn': selectedInfo.no_show_count > 0 }">
                  已完成 {{ selectedInfo.completed_count }} 场
                  <template v-if="selectedInfo.no_show_count > 0"> · 违约 {{ selectedInfo.no_show_count }} 场</template>
                </span>
              </div>
              <p class="study-detail__minutes">
                <b>{{ selectedInfo.study_minutes }}</b> <small>分钟</small>
              </p>
              <div class="study-mobile-daynav" role="group" aria-label="切换选中日期">
                <button type="button" :disabled="!adjacentDays.prev" @click="stepSelectedDay(-1)">← 前一日</button>
                <button type="button" :disabled="!adjacentDays.next" @click="stepSelectedDay(1)">后一日 →</button>
              </div>

              <div v-if="daySessions.length > 0" class="study-session-list">
                <article v-for="session in daySessions" :key="session.reservation_id" class="study-session">
                  <div>
                    <h3>{{ session.room_name }} · {{ session.seat_number }}</h3>
                    <p>计划 {{ formatDateTimeRange(session.start_time, session.end_time) }}</p>
                  </div>
                  <b>{{ session.study_minutes }} 分钟</b>
                </article>
              </div>
              <p v-else class="study-empty-line">
                当日暂无已完成的学习记录<template v-if="selectedInfo.no_show_count > 0">，当日违约 {{ selectedInfo.no_show_count }} 场</template>。
              </p>

              <div class="study-detail__divider"></div>
              <h2 class="study-detail__subtitle">常去的空间</h2>
              <p class="study-detail__subnote">按完整所选区间汇总，不随选中日变化</p>
              <div v-if="frequentRooms.length > 0" class="study-room-list">
                <div v-for="room in frequentRooms" :key="room.room_id" class="study-room-row">
                  <div class="study-room-line">
                    <span :title="room.room_name">{{ room.room_name }}</span>
                    <b>{{ room.study_minutes }} 分钟</b>
                  </div>
                  <div class="study-room-track" aria-hidden="true">
                    <span :style="{ width: roomBarWidth(room.study_minutes) }"></span>
                  </div>
                </div>
              </div>
              <p v-else class="study-empty-line">所选区间还没有已完成的学习记录。</p>

              <p class="study-detail__foot">仅本人可见 · 进行中的学习将在完成后计入。</p>
            </template>
            <p v-else class="study-empty-line">点击日历中的日期查看当日明细。</p>
          </section>
        </div>
      </template>

      <div v-else class="study-state">
        <StatePanel
          v-if="state.status === 'loading' || state.status === 'idle'"
          kind="loading"
          busy-label="正在读取学习统计…"
        />
        <StatePanel
          v-else-if="state.status === 'forbidden'"
          kind="empty"
          title="无权查看学习足迹"
          :message="state.error || '当前账号无权查看个人学习统计。'"
        >
          <template #action>
            <RouterLink class="primary button-link" to="/home">返回首页</RouterLink>
          </template>
        </StatePanel>
        <StatePanel
          v-else
          kind="error"
          title="学习统计暂时不可用"
          :message="state.error || '无法读取学习统计，请稍后重试。'"
          @retry="retry"
        />
      </div>

      <AppDialog
        :open="helpOpen"
        title="学习统计指标说明"
        eyebrow="口径说明"
        hide-confirm
        cancel-label="关闭"
        @close="helpOpen = false"
      >
        <ul class="stat-help-list">
          <li><b>学习时长</b>：仅统计已完成预约的实际学习分钟；进行中的学习完成后才计入。</li>
          <li><b>学习日与日均</b>：当日学习分钟大于 0 计为学习日；日均按累计分钟除以学习日数取整，学习日为 0 时显示 0。</li>
          <li><b>完成与违约</b>：完成场次为已完成预约数；违约场次单列，不计入学习时长。</li>
          <li><b>常去空间</b>：按完整所选区间的已完成记录汇总分钟并降序排列，不随选中日期变化。</li>
          <li><b>数据时点</b>：同一只读快照读取，采样时间见概览；日期按上海自然日归属。</li>
        </ul>
      </AppDialog>
    </div>
  </StudentLayout>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  fetchAllAdminRooms,
  type AdminRoomListItem,
} from '../../api/admin.ts'
import type { AdminDashboardResponse } from '../../api/statistics.ts'
import { fetchAdminDashboard } from '../../api/statistics.ts'
import AppDialog from '../../components/AppDialog.vue'
import StatePanel from '../../components/StatePanel.vue'
import HeatmapGrid from '../../components/statistics/HeatmapGrid.vue'
import TopSeatsPanel from '../../components/statistics/TopSeatsPanel.vue'
import TrendBarChart from '../../components/statistics/TrendBarChart.vue'
import UnusedSeatsDialog from '../../components/statistics/UnusedSeatsDialog.vue'
import { isAbortError, type AllPagesResult } from '../../lib/dataFlow.ts'
import {
  ADMIN_TIMEZONE,
  addDays,
  buildAdminRangeFromQuery,
  buildRangeQuery,
  chooseAdminInitialDay,
  defaultHeatSelection,
  formatAsOfClock,
  formatCount,
  formatPercent,
  formatRangeLabel,
  heatCoordKey,
  heatmapIndex,
  resolveHeatSelection,
  resolveSelectedDay,
  todayInShanghai,
  validateAdminDashboardPayload,
  validateDateRange,
  type AdminTrendMetric,
  type FrozenStatisticsContext,
  type HeatSelection,
} from '../../lib/statistics.ts'
import {
  StatisticsAuxiliaryRequestController,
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

const state = reactive<StatisticsState<AdminDashboardResponse>>({
  status: 'idle',
  data: null,
  error: '',
  errorCode: '',
})
const range = reactive({ from: '', to: '' })
const roomId = ref<number | null>(null)
const routeDay = ref<string | null>(null)
const selectedDay = ref<string | null>(null)
const metric = ref<AdminTrendMetric>('reservations')
const heatSelection = ref<HeatSelection | null>(null)
const heatExplicit = ref(false)
const unusedOpen = ref(false)
const helpOpen = ref(false)
const filterError = ref('')

const rooms = ref<AdminRoomListItem[]>([])
const roomsError = ref('')
const roomsRequest = new StatisticsAuxiliaryRequestController<AllPagesResult<AdminRoomListItem>>(() => {
  redirectOnStatisticsUnauthorized(router)
})

const accountKey = computed(() => statisticsAccountKey(user.value))

const controller = new StatisticsRequestController<AdminDashboardResponse>({
  fetchData: (context, signal) => {
    if (context.role !== 'ADMIN') {
      return Promise.reject(new Error('仅管理员可读取运营分析'))
    }
    return fetchAdminDashboard({
      from: context.from,
      to: context.to,
      room_id: context.room_id,
    }, { signal })
  },
  validate: (payload, context) => validateAdminDashboardPayload(payload, context),
  onState: (next) => {
    if (next.status === 'loading') unusedOpen.value = false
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
    role: 'ADMIN',
    accountKey: key,
    from: range.from,
    to: range.to,
    room_id: roomId.value,
    timezone: ADMIN_TIMEZONE,
  }
}

function resetState(): void {
  state.status = 'idle'
  state.data = null
  state.error = ''
  state.errorCode = ''
}

function resetSelectionsForAccount(): void {
  selectedDay.value = null
  metric.value = 'reservations'
  heatSelection.value = null
  heatExplicit.value = false
  unusedOpen.value = false
  helpOpen.value = false
  filterError.value = ''
}

function resetSelectionsForFilter(): void {
  selectedDay.value = null
  heatSelection.value = null
  heatExplicit.value = false
  unusedOpen.value = false
  filterError.value = ''
}

function sameQuery(next: Record<string, string>): boolean {
  const current = route.query as Record<string, unknown>
  const keys = Object.keys(current)
  if (keys.length !== Object.keys(next).length) return false
  return Object.entries(next).every(([key, value]) => current[key] === value)
}

function updateRoute(next: {
  from: string
  to: string
  room_id: number | null
  day: string | null
}, mode: 'push' | 'replace' = 'replace'): void {
  const query = buildRangeQuery(next)
  if (sameQuery(query)) return
  const target = { name: 'admin-statistics', query }
  void (mode === 'push' ? router.push(target) : router.replace(target))
}

function canonicalize(): void {
  const day = routeDay.value && routeDay.value >= range.from && routeDay.value <= range.to
    ? routeDay.value
    : null
  updateRoute({ from: range.from, to: range.to, room_id: roomId.value, day })
}

function readRoute(): boolean {
  const query = route.query as Record<string, unknown>
  const parsed = buildAdminRangeFromQuery(query, now)
  const rawFrom = query.from
  const rawTo = query.to
  const rangeValid = typeof rawFrom === 'string' && typeof rawTo === 'string'
    && validateDateRange(rawFrom, rawTo, todayKey) === null
  const rawRoom = query.room_id
  const roomValid = rawRoom === undefined
    || (parsed.room_id !== null && rawRoom === String(parsed.room_id))
  const rawDay = query.day
  const dayValid = rawDay === undefined || parsed.day !== null
  const extraKeys = Object.keys(query).some((key) => !['from', 'to', 'room_id', 'day'].includes(key))
  const changed = parsed.from !== range.from
    || parsed.to !== range.to
    || parsed.room_id !== roomId.value
  range.from = parsed.from
  range.to = parsed.to
  roomId.value = parsed.room_id
  routeDay.value = parsed.day
  if (!rangeValid || !roomValid || !dayValid || extraKeys) canonicalize()
  return changed
}

watch(() => route.query, () => {
  const changed = readRoute()
  if (!changed && state.status === 'success' && state.data) {
    const dayKeys = state.data.days.map((row) => row.day)
    if (routeDay.value && dayKeys.includes(routeDay.value)) {
      selectedDay.value = routeDay.value
    } else if (selectedDay.value && !dayKeys.includes(selectedDay.value)) {
      selectedDay.value = null
    }
  }
}, { immediate: true })

watch(
  [accountKey, () => range.from, () => range.to, roomId],
  ([key, from, to, rid], previous) => {
    const accountChanged = !previous || key !== previous[0]
    const filterChanged = !previous
      || from !== previous[1] || to !== previous[2] || rid !== previous[3]
    if (accountChanged) {
      controller.setAccount(key)
      roomsRequest.setAccount(key)
      rooms.value = []
      roomsError.value = ''
      resetSelectionsForAccount()
      resetState()
    } else if (filterChanged) {
      resetSelectionsForFilter()
    }
    if (previous && accountChanged && key) void loadRooms()
    if (!key) return
    const context = currentContext()
    if (!context || validateDateRange(from, to, todayKey)) return
    void controller.load(context)
  },
  { immediate: true },
)

function syncSelections(data: AdminDashboardResponse): void {
  const dayKeys = data.days.map((row) => row.day)
  const routePreferred = routeDay.value && dayKeys.includes(routeDay.value)
    ? routeDay.value
    : chooseAdminInitialDay(data.days, data.meta.to)
  const resolved = resolveSelectedDay(selectedDay.value, dayKeys, routePreferred)
  selectedDay.value = resolved
  if (resolved && routeDay.value !== resolved) {
    updateRoute({
      from: data.meta.from,
      to: data.meta.to,
      room_id: data.meta.room_id,
      day: resolved,
    })
  }
  const cells = data.heatmap.cells
  if (!heatExplicit.value) {
    heatSelection.value = resolveHeatSelection(heatSelection.value, cells)
  } else if (heatSelection.value) {
    const index = heatmapIndex(cells)
    if (!index.has(heatCoordKey(heatSelection.value.weekday, heatSelection.value.hour))) {
      heatSelection.value = resolveHeatSelection(null, cells)
      heatExplicit.value = false
    }
  } else {
    heatSelection.value = defaultHeatSelection(cells)
  }
}

function selectTrendDay(day: string): void {
  if (!state.data?.days.some((row) => row.day === day)) return
  selectedDay.value = day
  updateRoute({ from: range.from, to: range.to, room_id: roomId.value, day }, 'push')
}

function selectHeat(selection: HeatSelection): void {
  heatSelection.value = selection
  heatExplicit.value = true
}

function retry(): void {
  const context = currentContext()
  if (!context || validateDateRange(range.from, range.to, todayKey)) return
  void controller.load(context)
}

function onRoomChange(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  let next: number | null = null
  if (value !== '') {
    const parsed = Number(value)
    if (!Number.isSafeInteger(parsed) || parsed <= 0) {
      filterError.value = '空间参数无效，请重新选择。'
      ;(event.target as HTMLSelectElement).value = roomId.value === null ? '' : String(roomId.value)
      return
    }
    next = parsed
  }
  filterError.value = ''
  updateRoute({ from: range.from, to: range.to, room_id: next, day: null }, 'push')
}

function onDateChange(which: 'from' | 'to', event: Event): void {
  const input = event.target as HTMLInputElement
  const nextFrom = which === 'from' ? input.value : range.from
  const nextTo = which === 'to' ? input.value : range.to
  const error = validateDateRange(nextFrom, nextTo, todayKey)
  if (error) {
    filterError.value = error
    input.value = which === 'from' ? range.from : range.to
    return
  }
  filterError.value = ''
  updateRoute({ from: nextFrom, to: nextTo, room_id: roomId.value, day: null }, 'push')
}

function setQuickRange(days: number): void {
  const to = todayKey
  const from = addDays(todayKey, -(days - 1))
  filterError.value = ''
  updateRoute({ from, to, room_id: roomId.value, day: null }, 'push')
}

function isQuickRange(days: number): boolean {
  return range.to === todayKey && range.from === addDays(todayKey, -(days - 1))
}

function resetToAllRooms(): void {
  filterError.value = ''
  if (roomId.value === null) {
    retry()
    return
  }
  updateRoute({ from: range.from, to: range.to, room_id: null, day: null }, 'push')
}

async function loadRooms(): Promise<void> {
  const account = accountKey.value
  if (!account) return
  roomsError.value = ''
  const result = await roomsRequest.load(account, (signal) => (
    fetchAllAdminRooms(signal, { suppressUnauthorized: true })
  ))
  if (result.status === 'success') {
    if (accountKey.value !== account) return
    rooms.value = result.data.items
    roomsError.value = ''
  } else if (result.status === 'error') {
    if (accountKey.value !== account || isAbortError(result.error)) return
    roomsError.value = '空间列表暂未加载，仍可按全部空间查看统计。'
  }
}

const roomOptions = computed(() => {
  const options = [{ value: '', label: '全部空间' }]
  for (const room of rooms.value) {
    options.push({ value: String(room.id), label: room.name })
  }
  if (roomId.value !== null && !rooms.value.some((room) => room.id === roomId.value)) {
    options.push({ value: String(roomId.value), label: `空间 #${roomId.value}` })
  }
  return options
})

const roomSelectValue = computed(() => (roomId.value === null ? '' : String(roomId.value)))
const yearMonth = computed(() => `${range.to.slice(0, 4)}.${range.to.slice(5, 7)}`)
const headerSub = computed(() => {
  const label = formatRangeLabel(range.from, range.to)
  if (state.status === 'success' && state.data) {
    return `${label} · 截至 ${formatAsOfClock(state.data.meta.as_of)}`
  }
  return label
})

function formatHours(minutes: number): string {
  if (!Number.isFinite(minutes) || minutes <= 0) return '0'
  const rounded = Math.round((minutes / 60) * 10) / 10
  const [whole, fraction] = rounded.toFixed(1).split('.')
  const wholeText = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return fraction === '0' ? wholeText : `${wholeText}.${fraction}`
}

onMounted(() => {
  if (accountKey.value) void loadRooms()
})

onBeforeUnmount(() => {
  roomsRequest.dispose()
  controller.dispose()
})
</script>

<template>
  <div class="admin-stats">
    <header class="stat-page-head">
      <div class="stat-page-head__title">
        <p class="stat-kicker">空间运营　/　{{ yearMonth }}</p>
        <h1>运营分析</h1>
        <p class="stat-page-sub">{{ headerSub }}</p>
      </div>

      <div class="stat-filters" role="group" aria-label="运营分析筛选">
        <label class="stat-filter-field">
          <span class="sr-only">空间</span>
          <select
            class="stat-select"
            :value="roomSelectValue"
            :title="roomOptions.find((option) => option.value === roomSelectValue)?.label"
            aria-label="选择空间"
            @change="onRoomChange"
          >
            <option v-for="option in roomOptions" :key="option.value" :value="option.value">
              {{ option.label }}
            </option>
          </select>
        </label>
        <div class="stat-date-range" role="group" aria-label="日期范围">
          <label class="stat-date-field">
            <span class="sr-only">开始日期</span>
            <input
              type="date"
              :value="range.from"
              :max="todayKey"
              aria-label="开始日期"
              @change="onDateChange('from', $event)"
            >
          </label>
          <span aria-hidden="true">—</span>
          <label class="stat-date-field">
            <span class="sr-only">结束日期</span>
            <input
              type="date"
              :value="range.to"
              :max="todayKey"
              aria-label="结束日期"
              @change="onDateChange('to', $event)"
            >
          </label>
        </div>
        <div class="stat-quick" role="group" aria-label="快捷区间">
          <button
            type="button"
            class="stat-quick__btn"
            :class="{ 'is-active': isQuickRange(7) }"
            :aria-pressed="isQuickRange(7)"
            @click="setQuickRange(7)"
          >近 7 天</button>
          <button
            type="button"
            class="stat-quick__btn"
            :class="{ 'is-active': isQuickRange(30) }"
            :aria-pressed="isQuickRange(30)"
            @click="setQuickRange(30)"
          >近 30 天</button>
        </div>
        <button type="button" class="stat-link-btn stat-help-btn" @click="helpOpen = true">
          <span aria-hidden="true">ⓘ</span> 指标说明
        </button>
      </div>
    </header>

    <p v-if="filterError" class="stat-filter-error" role="alert">{{ filterError }}</p>
    <p v-if="roomsError" class="stat-filter-note" role="status">{{ roomsError }}</p>

    <template v-if="state.status === 'success' && state.data">
      <div class="stat-cards" aria-label="运营核心指标">
        <article class="stat-metric stat-metric--dark">
          <div class="stat-metric__top">
            <span>当前上座率</span>
            <span class="stat-metric__icon" aria-hidden="true">
              <svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 20V10m5 10V4m5 16v-7m5 7V7" /></svg>
            </span>
          </div>
          <p class="stat-metric__value" :class="{ 'is-text': state.data.current.occupancy_rate === null }">
            {{ formatPercent(state.data.current.occupancy_rate) }}
          </p>
          <p class="stat-metric__note">
            {{ state.data.current.occupied }} 座使用中 / {{ state.data.current.capacity }} 座开放
            <span class="stat-nowrap">· 此刻</span>
          </p>
        </article>
        <article class="stat-metric">
          <div class="stat-metric__top">
            <span>预约总量</span>
            <span class="stat-metric__icon" aria-hidden="true">
              <svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h16v16H4z M8 3v4m8-4v4M4 10h16M8 15l3 3 5-5" /></svg>
            </span>
          </div>
          <p class="stat-metric__value">{{ formatCount(state.data.summary.reservations_count) }}</p>
          <p class="stat-metric__note">已排除取消 · {{ state.data.days.length }} 天</p>
        </article>
        <article class="stat-metric">
          <div class="stat-metric__top">
            <span>签到率</span>
            <span class="stat-metric__icon" aria-hidden="true">
              <svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7" /></svg>
            </span>
          </div>
          <p class="stat-metric__value" :class="{ 'is-text': state.data.summary.attendance_rate === null }">
            {{ formatPercent(state.data.summary.attendance_rate) }}
          </p>
          <p class="stat-metric__note">
            {{ state.data.summary.signed }} 已签到 / {{ state.data.summary.eligible }} 已截止
          </p>
        </article>
        <article class="stat-metric">
          <div class="stat-metric__top">
            <span>已完成学习时长</span>
            <span class="stat-metric__icon" aria-hidden="true">
              <svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a10 10 0 1 0 .01 0M12 6v6l4 2" /></svg>
            </span>
          </div>
          <p class="stat-metric__value">
            {{ formatHours(state.data.summary.study_minutes) }} <small>小时</small>
          </p>
          <p class="stat-metric__note">
            {{ formatCount(state.data.summary.study_minutes) }} 分钟 · 仅已结束
          </p>
        </article>
      </div>

      <div class="stat-admin-grid">
        <TrendBarChart
          v-model:metric="metric"
          :days="state.data.days"
          :selected-day="selectedDay ?? ''"
          @select="selectTrendDay"
        />
        <TopSeatsPanel
          :seats="state.data.top_seats"
          :unused-count="state.data.unused_seats.length"
          @open-unused="unusedOpen = true"
        />
      </div>

      <HeatmapGrid
        :cells="state.data.heatmap.cells"
        :selection="heatSelection"
        @select="selectHeat"
      />
    </template>

    <div v-else class="stat-state-panel">
      <StatePanel
        v-if="state.status === 'loading' || state.status === 'idle'"
        kind="loading"
        busy-label="正在读取运营统计…"
      />
      <StatePanel
        v-else-if="state.status === 'forbidden'"
        kind="empty"
        title="无权查看运营分析"
        :message="state.error || '当前账号无权查看运营分析。'"
      >
        <template #action>
          <RouterLink class="primary button-link" to="/admin">返回工作台</RouterLink>
        </template>
      </StatePanel>
      <StatePanel
        v-else-if="state.status === 'not-found'"
        kind="empty"
        title="未找到该空间"
        :message="state.error || '该空间不存在或已删除，请返回全部空间查看。'"
      >
        <template #action>
          <button type="button" class="primary" @click="resetToAllRooms">返回全部空间</button>
        </template>
      </StatePanel>
      <StatePanel
        v-else
        kind="error"
        title="运营统计暂时不可用"
        :message="state.error || '无法读取运营统计，请稍后重试。'"
        @retry="retry"
      />
    </div>

    <UnusedSeatsDialog
      :open="unusedOpen"
      :seats="state.data?.unused_seats ?? []"
      @close="unusedOpen = false"
    />

    <AppDialog
      :open="helpOpen"
      title="运营分析指标说明"
      eyebrow="口径说明"
      hide-confirm
      cancel-label="关闭"
      @close="helpOpen = false"
    >
      <ul class="stat-help-list">
        <li><b>当前上座率</b>：上海时钟此刻开放正常座位中使用中的比例，不受所选日期区间回放影响。</li>
        <li><b>预约总量</b>：所选区间内非取消预约数，按计划开始日归属。</li>
        <li><b>签到率</b>：已到签到截止（计划开始后 15 分钟）且未取消的预约中，已签到或已完成的比例；分母为 0 显示“暂无数据”。</li>
        <li><b>已完成学习时长</b>：仅统计已完成预约的实际学习分钟，小时为换算展示。</li>
        <li><b>预约时段热度</b>：按星期与小时累计预约覆盖座分钟，含未到场；按计划开始日归属，日内区间 [00:00, 24:00)。</li>
        <li><b>热门座位 / 未预约</b>：按非取消预约次数排序，并列名次保留，热门座位最多展示 5 席；未预约清单包含当前停用或维修座位。</li>
      </ul>
    </AppDialog>
  </div>
</template>

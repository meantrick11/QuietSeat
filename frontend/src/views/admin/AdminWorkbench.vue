<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import CampusHero from '../../components/CampusHero.vue'
import RoomScene from '../../components/RoomScene.vue'
import {
  fetchAdminAuditLogs, fetchAdminReservations, fetchAdminRooms, fetchAdminUsers, fetchAllAdminRooms,
  type AdminAuditLog, type AdminReservation, type AdminRoomListItem,
} from '../../api/admin'
import { useAuth } from '../../stores/auth'
import {
  errorMessage, formatOperator, formatRecordKey, formatShanghaiDateTime, formatShanghaiTime,
  statusLabel, tableLabel, todayShanghaiDate,
} from '../../lib/adminFormat'
import { shanghaiParts } from '../../lib/timeQuery'

interface MetricState {
  loading: boolean
  error: string
  value: string
  note: string
}

const router = useRouter()
const { user } = useAuth()
const today = todayShanghaiDate()
const hour = shanghaiParts(new Date()).hour
const greeting = hour < 12 ? '上午好' : hour < 18 ? '下午好' : '晚上好'
const dateHeading = computed(() => {
  const parts = shanghaiParts(new Date())
  const weekday = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][
    new Date(`${parts.date}T12:00:00+08:00`).getUTCDay()
  ]
  return `${parts.month} 月 ${parts.day} 日 · ${weekday}`
})

const metrics = reactive<Record<'active' | 'booked' | 'maintenance' | 'restricted', MetricState>>({
  active: { loading: true, error: '', value: '—', note: '' },
  booked: { loading: true, error: '', value: '—', note: '' },
  maintenance: { loading: true, error: '', value: '—', note: '' },
  restricted: { loading: true, error: '', value: '—', note: '' },
})

const metricDefs = [
  { key: 'active' as const, title: '已启用空间', note: '已启用空间占全部空间的比例。' },
  { key: 'booked' as const, title: '今日待签到预约', note: '今日待签到预约，含尚待结算记录。' },
  { key: 'maintenance' as const, title: '维修座位', note: '所有空间中正在维修的座位。' },
  { key: 'restricted' as const, title: '预约受限学生', note: '当前处于预约限制期的学生。' },
]

const rooms = ref<AdminRoomListItem[]>([])
const roomsError = ref('')
const roomsLoading = ref(true)
const todayReservations = ref<AdminReservation[]>([])
const todayTotal = ref(0)
const todayError = ref('')
const todayLoading = ref(true)
const recentLogs = ref<AdminAuditLog[]>([])
const logsError = ref('')
const logsLoading = ref(true)

function go(path: string) {
  void router.push(path)
}

async function loadActive() {
  metrics.active = { loading: true, error: '', value: '—', note: metricDefs[0].note }
  try {
    const [all, active] = await Promise.all([
      fetchAdminRooms({ page: 1, page_size: 1 }),
      fetchAdminRooms({ status: 'ACTIVE', page: 1, page_size: 1 }),
    ])
    metrics.active = {
      loading: false, error: '', value: `${active.total} / ${all.total}`,
      note: metricDefs[0].note,
    }
  } catch (error) {
    metrics.active = { loading: false, error: errorMessage(error), value: '—', note: metricDefs[0].note }
  }
}

async function loadBooked() {
  metrics.booked = { loading: true, error: '', value: '—', note: metricDefs[1].note }
  try {
    const result = await fetchAdminReservations({ date: today, status: 'BOOKED', page: 1, page_size: 1 })
    metrics.booked = { loading: false, error: '', value: String(result.total), note: metricDefs[1].note }
  } catch (error) {
    metrics.booked = { loading: false, error: errorMessage(error), value: '—', note: metricDefs[1].note }
  }
}

async function loadMaintenance() {
  metrics.maintenance = { loading: true, error: '', value: '—', note: metricDefs[2].note }
  try {
    const all = await fetchAllAdminRooms()
    const total = all.items.reduce((sum, room) => sum + room.maintenance_count, 0)
    metrics.maintenance = { loading: false, error: '', value: String(total), note: metricDefs[2].note }
  } catch (error) {
    metrics.maintenance = { loading: false, error: errorMessage(error), value: '—', note: metricDefs[2].note }
  }
}

async function loadRestricted() {
  metrics.restricted = { loading: true, error: '', value: '—', note: metricDefs[3].note }
  try {
    const result = await fetchAdminUsers({ restricted: true, page: 1, page_size: 1 })
    metrics.restricted = { loading: false, error: '', value: String(result.total), note: metricDefs[3].note }
  } catch (error) {
    metrics.restricted = { loading: false, error: errorMessage(error), value: '—', note: metricDefs[3].note }
  }
}

async function loadRooms() {
  roomsLoading.value = true
  roomsError.value = ''
  try {
    const result = await fetchAdminRooms({ page: 1, page_size: 5 })
    rooms.value = result.items
  } catch (error) {
    roomsError.value = errorMessage(error)
  } finally {
    roomsLoading.value = false
  }
}

async function loadToday() {
  todayLoading.value = true
  todayError.value = ''
  try {
    const result = await fetchAdminReservations({ date: today, page: 1, page_size: 5 })
    todayReservations.value = result.items
    todayTotal.value = result.total
  } catch (error) {
    todayError.value = errorMessage(error)
  } finally {
    todayLoading.value = false
  }
}

async function loadLogs() {
  logsLoading.value = true
  logsError.value = ''
  try {
    const result = await fetchAdminAuditLogs({ page: 1, page_size: 3 })
    recentLogs.value = result.items
  } catch (error) {
    logsError.value = errorMessage(error)
  } finally {
    logsLoading.value = false
  }
}

const metricAction: Record<string, () => void> = {
  active: () => go('/admin/rooms?status=ACTIVE'),
  booked: () => go(`/admin/reservations?date=${today}&status=BOOKED`),
  maintenance: () => go('/admin/rooms?maintenance=1'),
  restricted: () => go('/admin/users?restricted=true'),
}
const metricRetry: Record<string, () => void> = {
  active: () => void loadActive(),
  booked: () => void loadBooked(),
  maintenance: () => void loadMaintenance(),
  restricted: () => void loadRestricted(),
}

const heroSummary = computed(() => {
  if (metrics.booked.loading || metrics.maintenance.loading) return '正在读取今日预约与维修座位信息。'
  if (metrics.booked.error || metrics.maintenance.error) return '部分信息暂未取得，可在对应指标卡片重试。'
  return `今日待签到预约 ${metrics.booked.value} 条，${metrics.maintenance.value} 个座位维修中。`
})

onMounted(() => {
  void loadActive()
  void loadBooked()
  void loadMaintenance()
  void loadRestricted()
  void loadRooms()
  void loadToday()
  void loadLogs()
})
</script>

<template>
  <div class="admin-workbench">
    <section class="admin-hero" aria-label="今日工作概览">
      <CampusHero />
      <div class="admin-hero__content">
        <p class="admin-kicker">校园自习空间 / {{ dateHeading }}</p>
        <h1>{{ greeting }}，{{ user?.real_name || '管理员' }}。</h1>
        <p>{{ heroSummary }}</p>
      </div>
    </section>

    <div class="admin-metrics">
      <div
        v-for="def in metricDefs"
        :key="def.key"
        class="admin-metric"
        :class="{ 'admin-metric--error': metrics[def.key].error, 'admin-metric--warm': def.key === 'restricted' }"
        role="group"
        :aria-label="def.title"
      >
        <button type="button" class="admin-metric__head" style="border:0;background:none;padding:0;width:100%" @click="metricAction[def.key]()">
          <span>{{ def.title }}</span>
          <span class="admin-metric__symbol" aria-hidden="true">
            <svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
              <path :d="def.key === 'active' ? 'M4 5h16v16H4z M8 3v4m8-4v4M4 10h16' : def.key === 'booked' ? 'M4 5h16v16H4z M8 15l3 3 5-5' : def.key === 'maintenance' ? 'M4 4h16v12H4zM7 20h10m-5-4v4' : 'M15 21v-2a6 6 0 0 0-12 0v2M9 11a4 4 0 1 0 0-8 4 4 0 1 0 0 8'" />
            </svg>
          </span>
        </button>
        <span v-if="metrics[def.key].loading" class="admin-metric__value" aria-live="polite">加载中…</span>
        <span v-else-if="metrics[def.key].error" class="admin-metric__value">暂不可用</span>
        <span v-else class="admin-metric__value">{{ metrics[def.key].value }}</span>
        <small v-if="metrics[def.key].error" class="admin-metric__note" role="alert">
          {{ metrics[def.key].error }}
          <button type="button" class="admin-btn admin-btn--link" @click="metricRetry[def.key]()">重试</button>
        </small>
        <small v-else class="admin-metric__note">{{ metrics[def.key].note }}</small>
      </div>
    </div>

    <div class="admin-columns">
      <section class="admin-box">
        <div class="admin-section-head">
          <h2>空间一览</h2>
          <button type="button" class="admin-btn admin-btn--link" @click="go('/admin/rooms')">全部空间 →</button>
        </div>
        <p v-if="roomsLoading" class="admin-empty" role="status">正在加载空间列表…</p>
        <div v-else-if="roomsError" class="admin-notice admin-notice--danger" role="alert">
          {{ roomsError }}
          <button type="button" class="admin-btn admin-btn--link" @click="loadRooms">重新加载</button>
        </div>
        <p v-else-if="rooms.length === 0" class="admin-empty">暂无可管理的空间</p>
        <template v-else>
          <button
            v-for="room in rooms"
            :key="room.id"
            type="button"
            class="admin-space-row"
            @click="go(`/admin/rooms/${room.id}`)"
          >
            <RoomScene :name="room.name" />
            <span>
              <b>{{ room.name }}</b>
              <small>{{ room.building }} · {{ room.floor }} 层 · {{ room.description || '暂无描述' }}</small>
            </span>
            <span class="admin-space-row__count">
              <b>{{ room.seat_count }} 座</b>
              <small>{{ room.maintenance_count > 0 ? `${room.maintenance_count} 座维修` : '无维修' }}</small>
            </span>
            <span class="admin-pill" :class="room.status === 'ACTIVE' ? '' : 'admin-pill--gray'">{{ statusLabel(room.status) }}</span>
            <span aria-hidden="true">›</span>
          </button>
        </template>
      </section>

      <div class="admin-stack">
        <section class="admin-box">
          <div class="admin-section-head">
            <h2>今日预约</h2>
            <button type="button" class="admin-btn admin-btn--link" @click="go(`/admin/reservations?date=${today}`)">查看全部 →</button>
          </div>
          <p v-if="todayLoading" class="admin-empty" role="status">正在加载今日预约…</p>
          <div v-else-if="todayError" class="admin-notice admin-notice--danger" role="alert">
            {{ todayError }}
            <button type="button" class="admin-btn admin-btn--link" @click="loadToday">重新加载</button>
          </div>
          <p v-else-if="todayReservations.length === 0" class="admin-empty">今日暂无预约记录</p>
          <template v-else>
            <div v-for="item in todayReservations" :key="item.id" class="admin-item">
              <span class="admin-item__dot" aria-hidden="true"></span>
              <div class="admin-item__main">
                <b>{{ item.room_name }} · {{ item.seat_number }}</b>
                <small>{{ formatShanghaiTime(item.start_time) }} – {{ formatShanghaiTime(item.end_time) }} · {{ item.real_name }}</small>
              </div>
              <span class="admin-pill" :class="item.status === 'BOOKED' ? 'admin-pill--amber' : item.status === 'CANCELLED' || item.status === 'NO_SHOW' ? 'admin-pill--gray' : ''">
                {{ statusLabel(item.status) }}
              </span>
            </div>
            <p class="admin-sub" style="margin-top:10px">今日共 {{ todayTotal }} 条预约。</p>
          </template>
        </section>

        <section class="admin-box">
          <div class="admin-section-head">
            <h2>最近操作</h2>
            <button type="button" class="admin-btn admin-btn--link" @click="go('/admin/audit-logs')">审计日志</button>
          </div>
          <p v-if="logsLoading" class="admin-empty" role="status">正在加载最近操作…</p>
          <div v-else-if="logsError" class="admin-notice admin-notice--danger" role="alert">
            {{ logsError }}
            <button type="button" class="admin-btn admin-btn--link" @click="loadLogs">重新加载</button>
          </div>
          <p v-else-if="recentLogs.length === 0" class="admin-empty">暂无已记录的审计操作</p>
          <template v-else>
            <div v-for="log in recentLogs" :key="log.id" class="admin-item">
              <span class="admin-item__time">{{ formatShanghaiDateTime(log.created_at).slice(11) }}</span>
              <div class="admin-item__main">
                <b>{{ tableLabel(log.table_name) }} {{ formatRecordKey(log.table_name, log.record_id) }}</b>
                <small>{{ log.reason || '未填写原因' }} · {{ formatOperator(log.operator_role, log.operator_id) }}</small>
              </div>
              <button type="button" class="admin-btn admin-btn--link" @click="go(`/admin/audit-logs?record_id=${encodeURIComponent(log.record_id)}&table_name=${encodeURIComponent(log.table_name)}`)">详情</button>
            </div>
          </template>
        </section>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import AdminPagination from '../../components/AdminPagination.vue'
import {
  cancelAdminReservation, fetchAdminReservations, fetchAllAdminRooms,
  type AdminReservation, type AdminReservationStatus, type AdminRoomListItem,
} from '../../api/admin'
import { useAuth } from '../../stores/auth'
import { bumpAdminDataVersion, getAdminStorage, refreshPendingIntent } from '../../stores/admin'
import {
  errorMessage, formatShanghaiDateTime, formatShanghaiTime, statusLabel,
} from '../../lib/adminFormat'
import { clearAdminIntent, prepareFailureMessage } from '../../lib/adminIntent'
import { WriteGate, classifyApiFailure } from '../../lib/adminConsistency'
import { prepareAdminIntent } from '../../lib/adminRecovery'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const filters = reactive({
  date: '', roomId: '', seatId: '', status: '' as AdminReservationStatus | '', userId: '', q: '',
})
const page = ref(1)
const pageSize = 10
const items = ref<AdminReservation[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const rooms = ref<AdminRoomListItem[]>([])
const detailItem = ref<AdminReservation | null>(null)
const detailOpen = ref(false)
const cancelOpen = ref(false)
const cancelBusy = ref(false)
const cancelError = ref('')
const cancelReason = ref('')
const cancelTarget = ref<AdminReservation | null>(null)
const gate = new WriteGate()

function initFromQuery() {
  filters.date = String(route.query.date ?? '')
  filters.roomId = String(route.query.room_id ?? '')
  filters.seatId = String(route.query.seat_id ?? '')
  const rawStatus = String(route.query.status ?? '')
  filters.status = ['BOOKED', 'CHECKED_IN', 'COMPLETED', 'CANCELLED', 'NO_SHOW'].includes(rawStatus)
    ? rawStatus as AdminReservationStatus : ''
  filters.userId = String(route.query.user_id ?? '')
  filters.q = String(route.query.q ?? '')
}

function positiveNumber(value: string): number | undefined {
  if (!/^[1-9]\d*$/.test(value.trim())) return undefined
  return Number(value.trim())
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await fetchAdminReservations({
      date: filters.date || undefined,
      room_id: filters.roomId ? positiveNumber(filters.roomId) ?? '' : '',
      seat_id: filters.seatId ? positiveNumber(filters.seatId) ?? '' : '',
      status: filters.status,
      user_id: filters.userId ? positiveNumber(filters.userId) ?? '' : '',
      q: filters.q.trim() || undefined,
      page: page.value,
      page_size: pageSize,
    })
    items.value = result.items
    total.value = result.total
  } catch (err) {
    error.value = errorMessage(err)
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

async function loadRooms() {
  try {
    const result = await fetchAllAdminRooms()
    rooms.value = result.items
  } catch {
    rooms.value = []
  }
}

function applyFilters() {
  page.value = 1
  void router.replace({
    query: {
      ...(filters.date ? { date: filters.date } : {}),
      ...(filters.roomId ? { room_id: filters.roomId } : {}),
      ...(filters.seatId ? { seat_id: filters.seatId } : {}),
      ...(filters.status ? { status: filters.status } : {}),
      ...(filters.userId ? { user_id: filters.userId } : {}),
      ...(filters.q.trim() ? { q: filters.q.trim() } : {}),
    },
  })
  void load()
}

function resetFilters() {
  filters.date = ''
  filters.roomId = ''
  filters.seatId = ''
  filters.status = ''
  filters.userId = ''
  filters.q = ''
  page.value = 1
  void router.replace({ query: {} })
  void load()
}

function openDetail(item: AdminReservation) {
  detailItem.value = item
  detailOpen.value = true
}

function openCancel(item: AdminReservation) {
  if (item.status !== 'BOOKED') return
  if (user.value?.role !== 'ADMIN') return
  cancelTarget.value = item
  cancelReason.value = ''
  cancelError.value = ''
  detailOpen.value = false
  cancelOpen.value = true
}

async function submitCancel() {
  const target = cancelTarget.value
  if (!target || cancelBusy.value) return
  const snapshot = {
    reservationId: target.id,
    roomId: target.room_id,
    reason: cancelReason.value.trim(),
  }
  if (!snapshot.reason) { cancelError.value = '请填写操作原因'; return }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { cancelError.value = '当前账号无权执行该操作'; return }
  const key = `cancel-${snapshot.reservationId}`
  if (!gate.tryBegin(key)) return
  cancelBusy.value = true
  cancelError.value = ''
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'cancel-reservation', {
    reservationId: snapshot.reservationId, expectedStatus: 'BOOKED', roomId: snapshot.roomId,
  })
  if (!prepared.ok) {
    gate.end(key)
    cancelBusy.value = false
    cancelError.value = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await cancelAdminReservation(snapshot.reservationId, { reason: snapshot.reason, expected_status: 'BOOKED' })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    cancelOpen.value = false
    notice.value = `预约 #${snapshot.reservationId} 已管理取消。重复取消不会覆盖首次取消原因与时间。`
    bumpAdminDataVersion()
    await load()
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.phase !== 'unknown') clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    cancelError.value = failure.phase === 'unknown'
      ? '写入结果未知，已保留待核对意图；请通过只读查询核对，系统不会自动重发。'
      : failure.message
    refreshPendingIntent()
    if (failure.kind === 'state-conflict') await load()
  } finally {
    gate.end(key)
    cancelBusy.value = false
  }
}

watch(() => route.fullPath, () => {
  initFromQuery()
  page.value = 1
  void load()
})

onMounted(() => {
  initFromQuery()
  void load()
  void loadRooms()
})
</script>

<template>
  <div>
    <div class="admin-page-title">
      <div>
        <p class="admin-kicker">预约核对　 /　 跨用户查询</p>
        <h1>预约管理</h1>
        <p>按日期、空间、状态与检索条件核对预约；管理取消仅处理“待签到”且未超过开始后 15 分钟的预约。</p>
      </div>
    </div>
    <p v-if="notice" class="admin-notice admin-notice--calm" role="status">{{ notice }}</p>
    <section class="admin-box">
      <form class="admin-tools" role="search" @submit.prevent="applyFilters">
        <input v-model="filters.q" type="search" aria-label="预约检索" placeholder="按学生姓名或学号搜索" />
        <input v-model="filters.date" type="date" aria-label="预约日期" />
        <select v-model="filters.roomId" aria-label="空间筛选">
          <option value="">全部空间</option>
          <option v-for="room in rooms" :key="room.id" :value="String(room.id)">{{ room.name }}</option>
        </select>
        <select v-model="filters.status" aria-label="预约状态">
          <option value="">全部状态</option>
          <option value="BOOKED">待签到</option>
          <option value="CHECKED_IN">已签到</option>
          <option value="COMPLETED">已完成</option>
          <option value="CANCELLED">已取消</option>
          <option value="NO_SHOW">已违约</option>
        </select>
        <input v-model="filters.seatId" type="number" min="1" aria-label="座位编号" placeholder="座位编号" style="max-width:120px" />
        <input v-model="filters.userId" type="number" min="1" aria-label="学生编号" placeholder="学生编号" style="max-width:120px" />
        <button type="submit" class="admin-btn admin-btn--primary">筛选</button>
        <button type="button" class="admin-btn" @click="resetFilters">重置</button>
      </form>
      <p class="admin-sub" style="margin-top:-8px">搜索仅匹配学生姓名与学号；按预约编号查找时请结合空间、座位、日期与状态筛选并翻页核对，避免把部分列表当作全部结果。</p>

      <p v-if="loading" class="admin-empty" role="status">正在加载预约列表…</p>
      <div v-else-if="error" class="admin-notice admin-notice--danger" role="alert">
        {{ error }} <button type="button" class="admin-btn admin-btn--link" @click="load">重新加载</button>
      </div>
      <p v-else-if="items.length === 0" class="admin-empty">暂无匹配预约</p>
      <div v-else class="admin-table-wrap">
        <table class="admin-table">
          <thead>
            <tr>
              <th>预约号</th><th>空间 / 座位</th><th>学生</th><th>预约时段</th><th>状态</th><th class="is-actions">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.id">
              <td data-key="预约号">#{{ item.id }}</td>
              <td data-key="空间 / 座位"><b>{{ item.room_name }} · {{ item.seat_number }}</b></td>
              <td data-key="学生">{{ item.real_name }}<small class="admin-sub">{{ item.username }}</small></td>
              <td data-key="预约时段">{{ formatShanghaiDateTime(item.start_time) }} – {{ formatShanghaiTime(item.end_time) }}</td>
              <td data-key="状态">
                <span class="admin-pill" :class="item.status === 'BOOKED' ? 'admin-pill--amber' : item.status === 'CHECKED_IN' ? '' : 'admin-pill--gray'">{{ statusLabel(item.status) }}</span>
                <small v-if="item.cancel_reason" class="admin-sub">取消原因：{{ item.cancel_reason }}</small>
              </td>
              <td data-key="操作" class="is-actions">
                <button type="button" class="admin-btn" @click="openDetail(item)">查看详情</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <AdminPagination :page="page" :page-size="pageSize" :total="total" :busy="loading" @update:page="page = $event; load()" />
    </section>

    <AppDialog :open="detailOpen && Boolean(detailItem)" title="预约详情" eyebrow="只读信息" hide-confirm initial-focus="panel" cancel-label="关闭" @close="detailOpen = false">
      <div v-if="detailItem">
        <p><b>#{{ detailItem.id }} · {{ detailItem.room_name }} · {{ detailItem.seat_number }}</b></p>
        <dl class="admin-kv">
          <dt>学生</dt><dd>{{ detailItem.real_name }}（{{ detailItem.username }}，编号 {{ detailItem.user_id }}）</dd>
          <dt>计划时段</dt><dd>{{ formatShanghaiDateTime(detailItem.start_time) }} – {{ formatShanghaiTime(detailItem.end_time) }}</dd>
          <dt>状态</dt><dd>{{ statusLabel(detailItem.status) }}</dd>
          <dt>更新时间</dt><dd>{{ formatShanghaiDateTime(detailItem.updated_at) }}</dd>
          <dt>取消时间</dt><dd>{{ formatShanghaiDateTime(detailItem.cancelled_at) }}</dd>
          <dt>取消原因</dt><dd>{{ detailItem.cancel_reason || '—' }}</dd>
        </dl>
        <p v-if="detailItem.status === 'BOOKED'" class="admin-notice">管理取消后将释放座位；请确认已通知学生，操作不可撤销。</p>
        <p v-else-if="detailItem.status === 'CHECKED_IN'" class="admin-notice">已签到记录不可强制取消，请等待学习结束或调整可用时段。</p>
        <p v-else class="admin-notice admin-notice--calm">该预约处于终态，只读展示当前信息，不提供强制状态修改。</p>
        <div v-if="detailItem.status === 'BOOKED'" class="admin-inline-actions" style="margin-top:12px">
          <button type="button" class="admin-btn admin-btn--danger" @click="openCancel(detailItem)">管理取消</button>
        </div>
      </div>
    </AppDialog>

    <AppDialog :open="cancelOpen && Boolean(cancelTarget)" title="管理取消预约" eyebrow="预约处理" :busy="cancelBusy" danger confirm-label="确认管理取消" @close="cancelOpen = false" @confirm="submitCancel">
      <form v-if="cancelTarget" class="admin-form" @submit.prevent="submitCancel">
        <fieldset :disabled="cancelBusy" style="border:0;padding:0;margin:0;min-width:0">
        <p><b>预约 #{{ cancelTarget.id }} · {{ cancelTarget.room_name }} · {{ cancelTarget.seat_number }}</b></p>
        <p class="admin-sub">{{ formatShanghaiDateTime(cancelTarget.start_time) }} – {{ formatShanghaiTime(cancelTarget.end_time) }} · {{ cancelTarget.real_name }} · {{ statusLabel(cancelTarget.status) }}</p>
        <p class="admin-notice admin-notice--danger">仅“待签到”且当前时间早于开始后 15 分钟时可取消；已签到、已完成或已过期的预约会被拒绝并重新读取。</p>
        <label>操作原因<textarea v-model="cancelReason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="cancelBusy" /></label>
        </fieldset>
        <p v-if="cancelError" class="admin-error-text" role="alert">{{ cancelError }}</p>
      </form>
    </AppDialog>
  </div>
</template>

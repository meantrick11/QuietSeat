<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import AdminPagination from '../../components/AdminPagination.vue'
import {
  createAdminRoom, fetchAdminRooms, fetchAllAdminRooms,
  type AdminRoomListItem, type AdminRoomStatus,
} from '../../api/admin'
import { ApiError } from '../../api/client'
import { useAuth } from '../../stores/auth'
import { bumpAdminDataVersion, getAdminStorage } from '../../stores/admin'
import {
  LAYOUT_PRESETS, WEEKDAY_LABELS, buildSeatPreset, defaultSchedules, errorMessage, statusLabel,
} from '../../lib/adminFormat'
import { clearAdminIntent, prepareFailureMessage } from '../../lib/adminIntent'
import { WriteGate, classifyApiFailure } from '../../lib/adminConsistency'
import { prepareAdminIntent } from '../../lib/adminRecovery'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()

const q = ref('')
const status = ref<AdminRoomStatus | ''>('')
const maintenanceOnly = ref(false)
const page = ref(1)
const pageSize = 10
const items = ref<AdminRoomListItem[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')
const clientFiltered = ref(false)

const createOpen = ref(false)
const createBusy = ref(false)
const createError = ref('')
const createField = ref('')
const form = reactive({
  name: '',
  building: '明德楼',
  floor: 5,
  description: '',
  presetId: LAYOUT_PRESETS[0].id,
  openTime: '08:00',
  closeTime: '22:00',
  weekdays: [1, 2, 3, 4, 5, 6, 7] as number[],
  facilityPower: false,
  facilityWindow: false,
  facilityQuiet: false,
  reason: '',
})
const gate = new WriteGate()
const preset = computed(() => LAYOUT_PRESETS.find((item) => item.id === form.presetId) ?? LAYOUT_PRESETS[0])
const previewSeats = computed(() => preset.value.seats.map((seat, index) => ({
  ...seat,
  number: seat.seat_number,
  power: form.facilityPower,
  window: form.facilityWindow,
  quiet: form.facilityQuiet,
  index,
})))
const previewSchedules = computed(() => form.weekdays.slice().sort((a, b) => a - b)
  .map((weekday) => `${WEEKDAY_LABELS[weekday - 1]} ${form.openTime}–${form.closeTime}`))

function normalizeQuery() {
  const rawStatus = String(route.query.status ?? '')
  status.value = rawStatus === 'ACTIVE' || rawStatus === 'DISABLED' ? rawStatus : ''
  q.value = String(route.query.q ?? '')
  maintenanceOnly.value = route.query.maintenance === '1'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    if (maintenanceOnly.value) {
      clientFiltered.value = true
      const all = await fetchAllAdminRooms()
      const keyword = q.value.trim().toLowerCase()
      const filtered = all.items.filter((room) => {
        if (status.value && room.status !== status.value) return false
        if (room.maintenance_count <= 0) return false
        if (keyword && !`${room.name} ${room.building} ${room.description ?? ''}`.toLowerCase().includes(keyword)) return false
        return true
      })
      total.value = filtered.length
      const start = (page.value - 1) * pageSize
      items.value = filtered.slice(start, start + pageSize)
      return
    }
    clientFiltered.value = false
    const result = await fetchAdminRooms({
      q: q.value.trim() || undefined,
      status: status.value || undefined,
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

function applyFilters() {
  page.value = 1
  void router.replace({
    query: {
      ...(q.value.trim() ? { q: q.value.trim() } : {}),
      ...(status.value ? { status: status.value } : {}),
      ...(maintenanceOnly.value ? { maintenance: '1' } : {}),
    },
  })
  void load()
}

function resetFilters() {
  q.value = ''
  status.value = ''
  maintenanceOnly.value = false
  page.value = 1
  void router.replace({ query: {} })
  void load()
}

function changePage(next: number) {
  page.value = next
  void load()
}

function openCreate() {
  createError.value = ''
  createField.value = ''
  form.name = ''
  form.building = '明德楼'
  form.floor = 5
  form.description = ''
  form.presetId = LAYOUT_PRESETS[0].id
  form.openTime = '08:00'
  form.closeTime = '22:00'
  form.weekdays = [1, 2, 3, 4, 5, 6, 7]
  form.facilityPower = false
  form.facilityWindow = false
  form.facilityQuiet = false
  form.reason = ''
  createOpen.value = true
}

function toggleWeekday(weekday: number, checked: boolean) {
  if (checked && !form.weekdays.includes(weekday)) form.weekdays.push(weekday)
  if (!checked) form.weekdays = form.weekdays.filter((item) => item !== weekday)
}

function captureCreateSnapshot() {
  const selected = LAYOUT_PRESETS.find((item) => item.id === form.presetId) ?? LAYOUT_PRESETS[0]
  return {
    name: form.name.trim(),
    building: form.building.trim(),
    floor: form.floor,
    description: form.description.trim() || null,
    reason: form.reason.trim(),
    rows: selected.rows,
    columns: selected.columns,
    seatCount: selected.seats.length,
    openTime: form.openTime,
    closeTime: form.closeTime,
    weekdays: [...form.weekdays].sort((a, b) => a - b),
    facilityPower: form.facilityPower,
    facilityWindow: form.facilityWindow,
    facilityQuiet: form.facilityQuiet,
  }
}

function validateCreate(snapshot: ReturnType<typeof captureCreateSnapshot>): string {
  if (!snapshot.name) return '请填写空间名称'
  if (!snapshot.building) return '请填写楼宇'
  if (!Number.isInteger(snapshot.floor) || snapshot.floor < -32768 || snapshot.floor > 32767) return '楼层必须为有效整数'
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(snapshot.openTime) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(snapshot.closeTime)) return '开放与关闭时间必须为 HH:MM'
  if (snapshot.openTime >= snapshot.closeTime) return '关闭时间必须晚于开放时间'
  if (snapshot.weekdays.length === 0) return '请至少选择一个开放日'
  if (!snapshot.reason) return '请填写操作原因'
  return ''
}

async function submitCreate() {
  if (createBusy.value) return
  const snapshot = captureCreateSnapshot()
  const invalid = validateCreate(snapshot)
  if (invalid) {
    createError.value = invalid
    return
  }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') {
    createError.value = '当前账号无权创建空间'
    return
  }
  if (!gate.tryBegin('create-room')) return
  createBusy.value = true
  createError.value = ''
  createField.value = ''
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'create-room', {
    name: snapshot.name,
    building: snapshot.building,
    floor: snapshot.floor,
    seatCount: snapshot.seatCount,
  })
  if (!prepared.ok) {
    gate.end('create-room')
    createBusy.value = false
    createError.value = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    const created = await createAdminRoom({
      name: snapshot.name,
      building: snapshot.building,
      floor: snapshot.floor,
      description: snapshot.description,
      reason: snapshot.reason,
      seats: buildSeatPreset(snapshot.rows, snapshot.columns).map((seat) => ({
        ...seat,
        has_power: snapshot.facilityPower,
        is_window: snapshot.facilityWindow,
        is_quiet: snapshot.facilityQuiet,
      })),
      schedules: snapshot.weekdays
        .map((weekday) => ({ weekday, open_time: snapshot.openTime, close_time: snapshot.closeTime })),
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    bumpAdminDataVersion()
    createOpen.value = false
    await router.push(`/admin/rooms/${created.id}`)
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.phase !== 'unknown') clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    if (failure.kind === 'duplicate' && err instanceof ApiError) {
      createField.value = err.field ?? ''
      if (err.existing_id) {
        createError.value = `${failure.message} 已存在资源 #${err.existing_id}，请打开已有空间或核对后修改。`
      } else {
        createError.value = failure.message
      }
    } else {
      createError.value = failure.phase === 'unknown'
        ? '写入结果未知，已保留待核对意图；请通过只读查询核对，系统不会自动重发写入。'
        : failure.message
    }
  } finally {
    gate.end('create-room')
    createBusy.value = false
  }
}

watch(() => route.fullPath, () => {
  normalizeQuery()
  void load()
})

onMounted(() => {
  normalizeQuery()
  void load()
})
</script>

<template>
  <div>
    <div class="admin-page-title">
      <div>
        <p class="admin-kicker">空间供给　 /　 配置与维护</p>
        <h1>空间管理</h1>
        <p>管理空间状态、座位布局与开放计划；初始创建为停用，确认配置后再启用。</p>
      </div>
      <button type="button" class="admin-btn admin-btn--primary" @click="openCreate">＋ 新建空间</button>
    </div>

    <section class="admin-box">
      <form class="admin-tools" role="search" @submit.prevent="applyFilters">
        <input v-model="q" type="search" aria-label="搜索空间" placeholder="搜索空间名称、楼宇或描述" />
        <select v-model="status" aria-label="空间状态">
          <option value="">全部状态</option>
          <option value="ACTIVE">已启用</option>
          <option value="DISABLED">已停用</option>
        </select>
        <label class="admin-inline-actions" style="font-weight:500">
          <input v-model="maintenanceOnly" type="checkbox" style="min-height:0;width:auto" /> 仅看有维修座位
        </label>
        <button type="submit" class="admin-btn admin-btn--primary">筛选</button>
        <button type="button" class="admin-btn" @click="resetFilters">重置</button>
      </form>
      <p v-if="clientFiltered" class="admin-notice admin-notice--calm">当前按“有维修座位”从全部空间中筛选，点击重置可返回完整空间列表。</p>

      <p v-if="loading" class="admin-empty" role="status">正在加载空间列表…</p>
      <div v-else-if="error" class="admin-notice admin-notice--danger" role="alert">
        {{ error }}
        <button type="button" class="admin-btn admin-btn--link" @click="load">可恢复：重新加载</button>
      </div>
      <p v-else-if="items.length === 0" class="admin-empty">暂无匹配空间</p>
      <div v-else class="admin-table-wrap">
        <table class="admin-table">
          <thead>
            <tr>
              <th>自习室</th>
              <th>位置</th>
              <th>座位</th>
              <th>维修</th>
              <th>状态</th>
              <th class="is-actions">管理</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="room in items" :key="room.id">
              <td data-key="自习室"><b>{{ room.name }}</b><small v-if="room.description" class="admin-sub">{{ room.description }}</small></td>
              <td data-key="位置">{{ room.building }} · {{ room.floor }} 层</td>
              <td data-key="座位">{{ room.seat_count }} 座</td>
              <td data-key="维修">{{ room.maintenance_count > 0 ? `${room.maintenance_count} 座维修` : '无维修' }}</td>
              <td data-key="状态">
                <span class="admin-pill" :class="room.status === 'ACTIVE' ? '' : 'admin-pill--gray'">{{ statusLabel(room.status) }}</span>
              </td>
              <td data-key="管理" class="is-actions">
                <button type="button" class="admin-btn" @click="router.push(`/admin/rooms/${room.id}`)">进入管理 →</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <AdminPagination :page="page" :page-size="pageSize" :total="total" :busy="loading" @update:page="changePage" />
    </section>

    <AppDialog
      :open="createOpen"
      title="新建空间"
      eyebrow="空间供给"
      :busy="createBusy"
      confirm-label="创建空间"
      @close="createOpen = false"
      @confirm="submitCreate"
    >
      <form class="admin-form" novalidate @submit.prevent="submitCreate">
        <fieldset :disabled="createBusy" style="border:0;padding:0;margin:0;min-width:0">
        <div class="admin-form-row">
          <label>空间名称
            <input v-model="form.name" name="name" maxlength="100" placeholder="例如 竹影自习室" required :disabled="createBusy" />
          </label>
          <label>楼宇
            <input v-model="form.building" name="building" maxlength="100" placeholder="例如 明德楼" required :disabled="createBusy" />
          </label>
        </div>
        <div class="admin-form-row">
          <label>楼层
            <input v-model.number="form.floor" name="floor" type="number" min="-5" max="60" required :disabled="createBusy" />
          </label>
          <label>布局预设
            <select v-model="form.presetId" name="preset" :disabled="createBusy">
              <option v-for="item in LAYOUT_PRESETS" :key="item.id" :value="item.id">{{ item.label }}</option>
            </select>
          </label>
        </div>
        <label>空间描述（可选）
          <textarea v-model="form.description" name="description" maxlength="1000" placeholder="用于学生端展示的空间说明" :disabled="createBusy" />
        </label>
        <div class="admin-form-row">
          <label>开放时间
            <input v-model="form.openTime" name="open_time" type="time" required :disabled="createBusy" />
          </label>
          <label>关闭时间
            <input v-model="form.closeTime" name="close_time" type="time" required :disabled="createBusy" />
          </label>
        </div>
        <fieldset style="border:0;padding:0;margin:0">
          <legend style="font-weight:600;font-size:13px;margin-bottom:6px">开放日</legend>
          <div class="admin-checkbox-row">
            <label v-for="weekday in 7" :key="weekday">
              <input
                type="checkbox"
                :checked="form.weekdays.includes(weekday)"
                :disabled="createBusy"
                @change="toggleWeekday(weekday, ($event.target as HTMLInputElement).checked)"
              />
              {{ WEEKDAY_LABELS[weekday - 1] }}
            </label>
          </div>
        </fieldset>
        <fieldset style="border:0;padding:0;margin:0">
          <legend style="font-weight:600;font-size:13px;margin-bottom:6px">预设设施（将对全部初始座位生效，创建后可在座位维护中逐个调整）</legend>
          <div class="admin-checkbox-row">
            <label><input v-model="form.facilityPower" type="checkbox" :disabled="createBusy" /> 电源</label>
            <label><input v-model="form.facilityWindow" type="checkbox" :disabled="createBusy" /> 靠窗</label>
            <label><input v-model="form.facilityQuiet" type="checkbox" :disabled="createBusy" /> 安静</label>
          </div>
        </fieldset>
        <label>操作原因
          <textarea v-model="form.reason" name="reason" maxlength="200" required placeholder="说明新建用途，请勿输入凭据或无关个人信息" :disabled="createBusy" />
        </label>
        <div class="admin-notice admin-notice--calm">
          <b>真实布局预览 · {{ previewSeats.length }} 座</b>
          <p class="admin-sub" style="margin:4px 0 0">初始状态：停用（创建后核对布局与开放计划，再手动启用）。</p>
          <p class="admin-sub" style="margin:4px 0 0">开放计划：{{ previewSchedules.join('；') || '未选择开放日' }}</p>
          <p class="admin-sub" style="margin:4px 0 0">预设设施：{{ [form.facilityPower ? '电源' : '', form.facilityWindow ? '靠窗' : '', form.facilityQuiet ? '安静' : ''].filter(Boolean).join('、') || '无附加设施' }}</p>
          <div class="admin-preview-list" aria-label="座位预览">
            <span v-for="seat in previewSeats" :key="seat.number" class="admin-preview-seat" :class="{ 'is-power': seat.power, 'is-window': seat.window }">{{ seat.number }}</span>
          </div>
        </div>
        </fieldset>
        <p v-if="createError" class="admin-error-text" role="alert">{{ createError }}</p>
      </form>
    </AppDialog>
  </div>
</template>

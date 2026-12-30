<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AdminPagination from '../../components/AdminPagination.vue'
import {
  fetchAdminUsers, fetchAdminViolations, type AdminUser, type AdminViolation,
} from '../../api/admin'
import {
  errorMessage, formatShanghaiDateTime, statusLabel,
} from '../../lib/adminFormat'

const route = useRoute()
const router = useRouter()
const filters = reactive({ userId: '', reservationId: '', from: '', to: '' })
const studentQuery = ref('')
const studentResults = ref<AdminUser[]>([])
const studentSearching = ref(false)
const studentSearchError = ref('')
const page = ref(1)
const pageSize = 10
const items = ref<AdminViolation[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')

function initQuery() {
  filters.userId = String(route.query.user_id ?? '')
  filters.reservationId = String(route.query.reservation_id ?? '')
  filters.from = String(route.query.from ?? '')
  filters.to = String(route.query.to ?? '')
}

function positive(value: string): number | undefined {
  if (!/^[1-9]\d*$/.test(value.trim())) return undefined
  return Number(value.trim())
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await fetchAdminViolations({
      user_id: filters.userId ? positive(filters.userId) ?? '' : '',
      reservation_id: filters.reservationId ? positive(filters.reservationId) ?? '' : '',
      from: filters.from || undefined,
      to: filters.to || undefined,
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

async function searchStudents() {
  studentSearchError.value = ''
  studentSearching.value = true
  try {
    const result = await fetchAdminUsers({ q: studentQuery.value.trim() || undefined, page: 1, page_size: 20 })
    studentResults.value = result.items
  } catch (err) {
    studentSearchError.value = errorMessage(err)
    studentResults.value = []
  } finally {
    studentSearching.value = false
  }
}

function chooseStudent(student: AdminUser) {
  filters.userId = String(student.id)
  studentResults.value = []
  applyFilters()
}

function applyFilters() {
  page.value = 1
  void router.replace({
    query: {
      ...(filters.userId ? { user_id: filters.userId } : {}),
      ...(filters.reservationId ? { reservation_id: filters.reservationId } : {}),
      ...(filters.from ? { from: filters.from } : {}),
      ...(filters.to ? { to: filters.to } : {}),
    },
  })
  void load()
}

function resetFilters() {
  filters.userId = ''
  filters.reservationId = ''
  filters.from = ''
  filters.to = ''
  studentQuery.value = ''
  studentResults.value = []
  page.value = 1
  void router.replace({ query: {} })
  void load()
}

watch(() => route.fullPath, () => {
  initQuery()
  page.value = 1
  void load()
})

onMounted(() => {
  initQuery()
  void load()
})
</script>

<template>
  <div>
    <div class="admin-page-title">
      <div>
        <p class="admin-kicker">用户与治理　 /　 违约事实</p>
        <h1>违约记录</h1>
        <p>按发生时间只读查看违约事实；解除限制后违约记录仍保留可追溯，本页不提供新增、修改或删除入口。</p>
      </div>
    </div>
    <section class="admin-box">
      <div class="admin-tools">
        <input v-model="studentQuery" type="search" aria-label="搜索学生" placeholder="搜索学生学号或姓名后选择" @keyup.enter="searchStudents" />
        <button type="button" class="admin-btn" :disabled="studentSearching" @click="searchStudents">{{ studentSearching ? '搜索中…' : '搜索学生' }}</button>
        <span v-if="filters.userId" class="admin-pill">已选学生编号 {{ filters.userId }}</span>
      </div>
      <p v-if="studentSearchError" class="admin-error-text" role="alert">{{ studentSearchError }}</p>
      <div v-if="studentResults.length" class="admin-card-list" style="margin-bottom:12px">
        <div v-for="student in studentResults" :key="student.id" class="admin-conflict-row">
          <span><b>{{ student.real_name }}</b> · {{ student.username }} · 编号 {{ student.id }} · {{ statusLabel(student.status) }}</span>
          <button type="button" class="admin-btn" @click="chooseStudent(student)">按此学生筛选</button>
        </div>
      </div>
      <form class="admin-tools" role="search" @submit.prevent="applyFilters">
        <input v-model="filters.userId" type="number" min="1" aria-label="学生编号" placeholder="学生编号" style="max-width:130px" />
        <input v-model="filters.reservationId" type="number" min="1" aria-label="预约编号" placeholder="预约编号" style="max-width:130px" />
        <label class="admin-sub">开始日期 <input v-model="filters.from" type="date" aria-label="发生开始日期" /></label>
        <label class="admin-sub">结束日期 <input v-model="filters.to" type="date" aria-label="发生结束日期" /></label>
        <button type="submit" class="admin-btn admin-btn--primary">筛选</button>
        <button type="button" class="admin-btn" @click="resetFilters">重置</button>
      </form>
      <p class="admin-sub" style="margin-top:-8px">可先按学号或姓名选择学生，再结合预约编号和日期核对违约记录。</p>
      <p v-if="loading" class="admin-empty" role="status">正在加载违约记录…</p>
      <div v-else-if="error" class="admin-notice admin-notice--danger" role="alert">
        {{ error }} <button type="button" class="admin-btn admin-btn--link" @click="load">重新加载</button>
      </div>
      <p v-else-if="items.length === 0" class="admin-empty">暂无匹配违约记录</p>
      <div v-else class="admin-table-wrap">
        <table class="admin-table">
          <thead>
            <tr><th>学生</th><th>预约号</th><th>违约类型</th><th>发生时间</th><th>记录号</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.id">
              <td data-key="学生"><b>{{ item.real_name }}</b><small class="admin-sub">{{ item.username }} · 学生编号 {{ item.user_id }}</small></td>
              <td data-key="预约号">#{{ item.reservation_id }}</td>
              <td data-key="违约类型"><span class="admin-pill admin-pill--amber">{{ item.type === 'NO_SHOW' ? '未签到' : item.type }}</span></td>
              <td data-key="发生时间">{{ formatShanghaiDateTime(item.created_at) }}</td>
              <td data-key="记录号">#{{ item.id }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <AdminPagination :page="page" :page-size="pageSize" :total="total" :busy="loading" @update:page="page = $event; load()" />
    </section>
  </div>
</template>

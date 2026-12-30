<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import AdminPagination from '../../components/AdminPagination.vue'
import {
  ADMIN_AUDITED_TABLES, fetchAdminAuditLogs, type AdminAuditLog, type AdminOperation,
} from '../../api/admin'
import {
  OPERATION_LABELS, buildAuditDiff, errorMessage, formatOperator, formatRecordKey,
  formatShanghaiDateTime, tableLabel,
} from '../../lib/adminFormat'

const route = useRoute()
const router = useRouter()
const filters = reactive({
  operatorId: '', tableName: '', recordId: '', operation: '' as AdminOperation | '', from: '', to: '',
})
const page = ref(1)
const pageSize = 10
const items = ref<AdminAuditLog[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')
const selected = ref<AdminAuditLog | null>(null)
const detailOpen = ref(false)
const diff = computed(() => (selected.value ? buildAuditDiff(selected.value) : null))

function initQuery() {
  filters.operatorId = String(route.query.operator_id ?? '')
  filters.tableName = String(route.query.table_name ?? '')
  filters.recordId = String(route.query.record_id ?? '')
  const op = String(route.query.operation ?? '')
  filters.operation = ['INSERT', 'UPDATE', 'DELETE'].includes(op) ? op as AdminOperation : ''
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
    const result = await fetchAdminAuditLogs({
      operator_id: filters.operatorId ? positive(filters.operatorId) ?? '' : '',
      table_name: filters.tableName || undefined,
      record_id: filters.recordId.trim() || undefined,
      operation: filters.operation,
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

function applyFilters() {
  page.value = 1
  void router.replace({
    query: {
      ...(filters.operatorId ? { operator_id: filters.operatorId } : {}),
      ...(filters.tableName ? { table_name: filters.tableName } : {}),
      ...(filters.recordId.trim() ? { record_id: filters.recordId.trim() } : {}),
      ...(filters.operation ? { operation: filters.operation } : {}),
      ...(filters.from ? { from: filters.from } : {}),
      ...(filters.to ? { to: filters.to } : {}),
    },
  })
  void load()
}

function resetFilters() {
  filters.operatorId = ''
  filters.tableName = ''
  filters.recordId = ''
  filters.operation = ''
  filters.from = ''
  filters.to = ''
  page.value = 1
  void router.replace({ query: {} })
  void load()
}

function openDetail(item: AdminAuditLog) {
  selected.value = item
  detailOpen.value = true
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
        <p class="admin-kicker">追踪与问责　 /　 只读审计</p>
        <h1>审计日志</h1>
        <p>仅记录已提交的管理与系统业务变更；按目标回查修改前后内容、操作者、时间与原因，不提供新增、篡改或删除入口。</p>
      </div>
    </div>
    <section class="admin-box">
      <form class="admin-tools" role="search" @submit.prevent="applyFilters">
        <select v-model="filters.tableName" aria-label="目标业务表">
          <option value="">全部业务对象</option>
          <option v-for="table in ADMIN_AUDITED_TABLES" :key="table" :value="table">{{ tableLabel(table) }}</option>
        </select>
        <select v-model="filters.operation" aria-label="操作类型">
          <option value="">全部操作</option>
          <option value="INSERT">新增</option>
          <option value="UPDATE">修改</option>
          <option value="DELETE">删除</option>
        </select>
        <input v-model="filters.recordId" type="search" aria-label="对象编号" placeholder="对象编号，例如 12 或 3:2" />
        <input v-model="filters.operatorId" type="number" min="1" aria-label="操作者编号" placeholder="操作者编号" style="max-width:120px" />
        <label class="admin-sub">开始日期 <input v-model="filters.from" type="date" aria-label="开始日期" /></label>
        <label class="admin-sub">结束日期 <input v-model="filters.to" type="date" aria-label="结束日期" /></label>
        <button type="submit" class="admin-btn admin-btn--primary">筛选</button>
        <button type="button" class="admin-btn" @click="resetFilters">重置</button>
      </form>
      <p class="admin-sub" style="margin-top:-8px">操作者按角色与编号显示，不展示管理员姓名。</p>
      <p v-if="loading" class="admin-empty" role="status">正在加载审计日志…</p>
      <div v-else-if="error" class="admin-notice admin-notice--danger" role="alert">
        {{ error }} <button type="button" class="admin-btn admin-btn--link" @click="load">重新加载</button>
      </div>
      <p v-else-if="items.length === 0" class="admin-empty">暂无匹配审计记录</p>
      <div v-else class="admin-table-wrap">
        <table class="admin-table">
          <thead>
            <tr><th>时间</th><th>操作者</th><th>操作</th><th>对象</th><th>对象编号</th><th>原因</th><th class="is-actions">详情</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.id">
              <td data-key="时间">{{ formatShanghaiDateTime(item.created_at) }}</td>
              <td data-key="操作者">{{ formatOperator(item.operator_role, item.operator_id) }}</td>
              <td data-key="操作"><span class="admin-pill" :class="item.operation === 'DELETE' ? 'admin-pill--danger' : item.operation === 'UPDATE' ? 'admin-pill--amber' : ''">{{ OPERATION_LABELS[item.operation] ?? item.operation }}</span></td>
              <td data-key="对象">{{ tableLabel(item.table_name) }}</td>
              <td data-key="对象编号">{{ formatRecordKey(item.table_name, item.record_id) }}</td>
              <td data-key="原因" class="admin-long-text">{{ item.reason || '—' }}</td>
              <td data-key="详情" class="is-actions">
                <button type="button" class="admin-btn" @click="openDetail(item)">查看差异</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <AdminPagination :page="page" :page-size="pageSize" :total="total" :busy="loading" @update:page="page = $event; load()" />
    </section>

    <AppDialog :open="detailOpen && Boolean(selected)" title="变更详情" eyebrow="审计差异" hide-confirm initial-focus="panel" cancel-label="关闭" @close="detailOpen = false">
      <div v-if="selected && diff">
        <p><b>{{ diff.objectLabel }}</b></p>
        <p class="admin-sub">{{ diff.operatorLabel }}　·　{{ diff.timeLabel }}　·　{{ OPERATION_LABELS[selected.operation] ?? selected.operation }}</p>
        <p class="admin-notice admin-notice--calm"><b>原因：</b>{{ diff.reasonLabel }}</p>
        <p v-if="diff.rows.length === 0" class="admin-empty">该记录没有可展示的变更内容。</p>
        <div v-else class="admin-diff-list">
          <div class="admin-diff-row" role="row">
            <span class="admin-diff-row__field">项目</span>
            <span class="admin-diff-row__field">变更前</span>
            <span class="admin-diff-row__field">变更后</span>
          </div>
          <div v-for="row in diff.rows" :key="row.field" class="admin-diff-row" :data-field="row.field">
            <span class="admin-diff-row__field">
              {{ row.label }}
              <span v-if="row.change === 'added'" class="admin-diff-row__tag">新增</span>
              <span v-else-if="row.change === 'removed'" class="admin-diff-row__tag">移除</span>
            </span>
            <span class="admin-diff-row__before"><small class="admin-sub">变更前</small>{{ row.before }}</span>
            <span class="admin-diff-row__after"><small class="admin-sub">变更后</small>{{ row.after }}</span>
          </div>
        </div>
        <dl class="admin-kv">
          <dt>业务对象</dt><dd>{{ tableLabel(selected.table_name) }} · {{ formatRecordKey(selected.table_name, selected.record_id) }}</dd>
          <dt>审计编号</dt><dd>#{{ selected.id }}</dd>
        </dl>
        <p class="admin-sub">只读记录 · 仅展示审核允许的业务内容；空值与缺失内容分别标识。</p>
      </div>
    </AppDialog>
  </div>
</template>

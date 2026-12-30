<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppDialog from '../../components/AppDialog.vue'
import AdminPagination from '../../components/AdminPagination.vue'
import { fetchAdminUsers, patchAdminUser, type AdminUser } from '../../api/admin'
import { ApiError } from '../../api/client'
import { useAuth } from '../../stores/auth'
import { bumpAdminDataVersion, getAdminStorage, refreshPendingIntent } from '../../stores/admin'
import {
  errorMessage, formatShanghaiDateTime, shanghaiDateToISO, statusLabel,
} from '../../lib/adminFormat'
import { clearAdminIntent, prepareFailureMessage } from '../../lib/adminIntent'
import { WriteGate, classifyApiFailure } from '../../lib/adminConsistency'
import { prepareAdminIntent } from '../../lib/adminRecovery'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const q = ref('')
const restricted = ref<'' | 'true' | 'false'>('')
const page = ref(1)
const pageSize = 10
const items = ref<AdminUser[]>([])
const total = ref(0)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const dialogOpen = ref(false)
const target = ref<AdminUser | null>(null)
const mode = ref<'limit' | 'unlock'>('limit')
const form = reactive({ date: '', reason: '' })
const busy = ref(false)
const dialogError = ref('')
const staleCurrent = ref<Record<string, unknown> | null>(null)
const gate = new WriteGate()

function initQuery() {
  q.value = String(route.query.q ?? '')
  const raw = String(route.query.restricted ?? '')
  restricted.value = raw === 'true' ? 'true' : raw === 'false' ? 'false' : ''
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await fetchAdminUsers({
      q: q.value.trim() || undefined,
      restricted: restricted.value === '' ? '' : restricted.value === 'true',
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
      ...(restricted.value ? { restricted: restricted.value } : {}),
    },
  })
  void load()
}

function resetFilters() {
  q.value = ''
  restricted.value = ''
  page.value = 1
  void router.replace({ query: {} })
  void load()
}

function openDialog(student: AdminUser) {
  target.value = student
  mode.value = student.restricted_until && Date.parse(student.restricted_until) > Date.now() ? 'unlock' : 'limit'
  form.date = ''
  form.reason = ''
  dialogError.value = ''
  staleCurrent.value = null
  dialogOpen.value = true
}

async function submit() {
  const student = target.value
  if (!student || busy.value) return
  const snapshot = {
    userId: student.id,
    realName: student.real_name,
    updatedAt: student.updated_at,
    restrictedUntil: student.restricted_until,
    mode: mode.value,
    date: form.date,
    reason: form.reason.trim(),
  }
  if (!snapshot.reason) { dialogError.value = '请填写操作原因'; return }
  let newRestricted: string | null = null
  if (snapshot.mode === 'limit') {
    const iso = shanghaiDateToISO(snapshot.date, '00:00')
    if (!iso) { dialogError.value = '请选择有效的限制截止日期（上海时间 00:00）'; return }
    if (Date.parse(iso) <= Date.now()) { dialogError.value = '限制截止时间必须晚于当前时间'; return }
    newRestricted = iso
  }
  const currentUser = user.value
  if (!currentUser || currentUser.role !== 'ADMIN') { dialogError.value = '当前账号无权执行该操作'; return }
  const key = `user-${snapshot.userId}`
  if (!gate.tryBegin(key)) return
  busy.value = true
  dialogError.value = ''
  staleCurrent.value = null
  const storage = getAdminStorage()
  const prepared = await prepareAdminIntent(storage, currentUser.id, 'user-restriction', {
    userId: snapshot.userId,
    expectedUpdatedAt: snapshot.updatedAt,
    expectedRestrictedUntil: snapshot.restrictedUntil,
    targetRestrictedUntil: newRestricted,
  })
  if (!prepared.ok) {
    gate.end(key)
    busy.value = false
    dialogError.value = prepareFailureMessage(prepared.reason)
    return
  }
  const intent = prepared.intent
  try {
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') {
      clearAdminIntent(storage, intent.userId, intent.id)
      return
    }
    await patchAdminUser(snapshot.userId, {
      restricted_until: newRestricted,
      expected_updated_at: snapshot.updatedAt,
      reason: snapshot.reason,
    })
    clearAdminIntent(storage, intent.userId, intent.id)
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    dialogOpen.value = false
    notice.value = snapshot.mode === 'limit'
      ? `已设置 ${snapshot.realName} 的预约限制；违约记录仍保留。`
      : `已解除 ${snapshot.realName} 的预约限制；既有违约记录仍保留。`
    bumpAdminDataVersion()
    await load()
  } catch (err) {
    const failure = classifyApiFailure(err)
    if (failure.kind === 'stale' || failure.phase !== 'unknown') {
      clearAdminIntent(storage, intent.userId, intent.id)
    }
    if (user.value?.id !== intent.userId || user.value?.role !== 'ADMIN') return
    if (failure.kind === 'stale' && err instanceof ApiError) {
      staleCurrent.value = err.current ?? {}
      dialogError.value = '学生记录已被其他操作修改（例如自动限制或另一管理员操作），草稿已保留，请核对最新值后重新确认。'
      await load()
      const fresh = items.value.find((item) => item.id === snapshot.userId)
      if (fresh) target.value = fresh
    } else {
      dialogError.value = failure.phase === 'unknown'
        ? '写入结果未知，已保留待核对意图；系统不会自动重发写入，请稍后通过只读查询核对。'
        : failure.message
      refreshPendingIntent()
    }
  } finally {
    gate.end(key)
    busy.value = false
  }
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
        <p class="admin-kicker">用户与治理　 /　 预约资格</p>
        <h1>学生管理</h1>
        <p>限制只影响将来的预约资格，不删除既有预约与违约事实；身份信息只读，不提供角色或密码修改。</p>
      </div>
    </div>
    <p v-if="notice" class="admin-notice admin-notice--calm" role="status">{{ notice }}</p>
    <section class="admin-box">
      <form class="admin-tools" role="search" @submit.prevent="applyFilters">
        <input v-model="q" type="search" aria-label="搜索学生" placeholder="搜索学号或姓名" />
        <select v-model="restricted" aria-label="限制筛选">
          <option value="">全部资格</option>
          <option value="true">受限</option>
          <option value="false">未受限</option>
        </select>
        <button type="submit" class="admin-btn admin-btn--primary">筛选</button>
        <button type="button" class="admin-btn" @click="resetFilters">重置</button>
      </form>
      <p v-if="loading" class="admin-empty" role="status">正在加载学生列表…</p>
      <div v-else-if="error" class="admin-notice admin-notice--danger" role="alert">
        {{ error }} <button type="button" class="admin-btn admin-btn--link" @click="load">重新加载</button>
      </div>
      <p v-else-if="items.length === 0" class="admin-empty">暂无匹配学生</p>
      <div v-else class="admin-table-wrap">
        <table class="admin-table">
          <thead>
            <tr><th>学生</th><th>学号</th><th>账号状态</th><th>预约资格</th><th>限制至</th><th class="is-actions">操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in items" :key="item.id">
              <td data-key="学生"><b>{{ item.real_name }}</b><small class="admin-sub">学生编号 {{ item.id }}</small></td>
              <td data-key="学号">{{ item.username }}</td>
              <td data-key="账号状态"><span class="admin-pill" :class="item.status === 'ACTIVE' ? '' : 'admin-pill--gray'">{{ item.status === 'ACTIVE' ? '正常' : '停用' }}</span></td>
              <td data-key="预约资格">
                <span class="admin-pill" :class="item.restricted_until && Date.parse(item.restricted_until) > Date.now() ? 'admin-pill--amber' : ''">
                  {{ item.restricted_until && Date.parse(item.restricted_until) > Date.now() ? '受限' : '可预约' }}
                </span>
              </td>
              <td data-key="限制至">{{ item.restricted_until ? formatShanghaiDateTime(item.restricted_until) : '—' }}</td>
              <td data-key="操作" class="is-actions">
                <button type="button" class="admin-btn" @click="openDialog(item)">
                  {{ item.restricted_until && Date.parse(item.restricted_until) > Date.now() ? '解除限制' : '限制预约' }}
                </button>
                <button type="button" class="admin-btn admin-btn--link" @click="router.push({ path: '/admin/violations', query: { user_id: String(item.id) } })">违约记录</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <AdminPagination :page="page" :page-size="pageSize" :total="total" :busy="loading" @update:page="page = $event; load()" />
    </section>

    <AppDialog :open="dialogOpen && Boolean(target)" :title="mode === 'limit' ? '限制预约' : '解除预约限制'" eyebrow="学生资格" :busy="busy" :danger="mode === 'unlock'" :confirm-label="mode === 'limit' ? '确认限制' : '确认解除'" @close="dialogOpen = false" @confirm="submit">
      <form v-if="target" class="admin-form" @submit.prevent="submit">
        <fieldset :disabled="busy" style="border:0;padding:0;margin:0;min-width:0">
        <p><b>{{ target.real_name }}　{{ target.username }}</b></p>
        <p class="admin-sub">账号状态 {{ statusLabel(target.status) }} · 更新时间 {{ formatShanghaiDateTime(target.updated_at) }}</p>
        <p v-if="mode === 'unlock'" class="admin-notice">当前限制至 {{ formatShanghaiDateTime(target.restricted_until) }}。解除后保留全部违约记录，不自动取消既有预约。</p>
        <label v-else>限制至（上海时间 00:00）
          <input v-model="form.date" name="date" type="date" required :min="new Date().toISOString().slice(0, 10)" :disabled="busy" />
        </label>
        <div v-if="staleCurrent" class="admin-notice admin-notice--danger" role="alert">
          最新值：限制至 {{ formatShanghaiDateTime(String(staleCurrent.restricted_until ?? '')) }}，更新时间 {{ formatShanghaiDateTime(String(staleCurrent.updated_at ?? '')) }}。
          <button type="button" class="admin-btn admin-btn--link" :disabled="busy" @click="staleCurrent = null">已重新读取，保留草稿继续确认</button>
        </div>
        <label>操作原因<textarea v-model="form.reason" name="reason" maxlength="200" required placeholder="填写具体原因，请勿输入凭据或联系方式" :disabled="busy" /></label>
        </fieldset>
        <p v-if="dialogError" class="admin-error-text" role="alert">{{ dialogError }}</p>
      </form>
    </AppDialog>
  </div>
</template>

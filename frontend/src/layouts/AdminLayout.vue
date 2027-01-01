<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import AppDialog from '../components/AppDialog.vue'
import BrandMark from '../components/BrandMark.vue'
import { logoutAccount, useAuth } from '../stores/auth'
import {
  dismissPendingIntent, isAdminScopeCurrent, refreshPendingIntent, setRecoveryBusyFor, setRecoveryResultFor, useAdminScope,
} from '../stores/admin'
import { describeAdminIntent } from '../lib/adminIntent'
import { recoverAdminIntent } from '../lib/adminRecovery'
import { shanghaiParts } from '../lib/timeQuery'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const scope = useAdminScope()
const menuOpen = ref(false)
const loggingOut = ref(false)
const logoutError = ref('')
const abandonOpen = ref(false)
const abandonError = ref('')
const now = ref(new Date())
let timer: number | undefined

const titles: Record<string, string> = {
  'admin-workbench': '工作台',
  'admin-rooms': '空间管理',
  'admin-room-detail': '空间管理',
  'admin-reservations': '预约管理',
  'admin-statistics': '运营分析',
  'admin-users': '学生管理',
  'admin-violations': '违约记录',
  'admin-audit-logs': '审计日志',
}
const pageTitle = computed(() => titles[String(route.name ?? '')] ?? '工作台')
const avatarText = computed(() => user.value?.real_name?.trim().slice(0, 1) || '管')
const dateLabel = computed(() => {
  const parts = shanghaiParts(now.value)
  const week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][
    new Date(`${parts.date}T12:00:00+08:00`).getUTCDay()
  ]
  return `${parts.date.replace(/-/g, '.')}　${week}　${String(parts.hour).padStart(2, '0')}:${String(parts.minute).padStart(2, '0')}`
})

const navItems = [
  { name: 'admin-workbench', path: '/admin', label: '工作台', icon: 'grid' },
  { name: 'admin-rooms', path: '/admin/rooms', label: '空间管理', icon: 'building', groupBefore: false },
  { name: 'admin-reservations', path: '/admin/reservations', label: '预约管理', icon: 'calendar' },
  { name: 'admin-statistics', path: '/admin/statistics', label: '运营分析', icon: 'stats' },
  { name: 'admin-users', path: '/admin/users', label: '学生管理', icon: 'users', groupBefore: true },
  { name: 'admin-violations', path: '/admin/violations', label: '违约记录', icon: 'warn' },
  { name: 'admin-audit-logs', path: '/admin/audit-logs', label: '审计日志', icon: 'log' },
]

const icons: Record<string, string> = {
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  building: 'M4 21V5l10-3v19M3 21h18V9l-7-2M8 7h2m-2 4h2m-2 4h2m6-2h1m-1 4h1',
  calendar: 'M4 5h16v16H4z M8 3v4m8-4v4M4 10h16M8 15l3 3 5-5',
  stats: 'M5 20V13M12 20V4M19 20V9',
  users: 'M15 21v-2a6 6 0 0 0-12 0v2M9 11a4 4 0 1 0 0-8 4 4 0 1 0 0 8 M16 4q7 4 0 8m1 3q5 1 4 6',
  warn: 'M12 3L2 20h20ZM12 9v4m0 3v.1',
  log: 'M4 4h16v17H4z M8 2v4m8-4v4M8 11h8m-8 4h6',
  menu: 'M3 6h18M3 12h18M3 18h18',
}

function isActive(item: { name: string; path: string }): boolean {
  if (item.path === '/admin') return route.path === '/admin'
  if (item.path === '/admin/rooms') return route.path === '/admin/rooms' || route.path.startsWith('/admin/rooms/')
  return route.path.startsWith(item.path)
}

async function handleLogout() {
  if (loggingOut.value) return
  loggingOut.value = true
  logoutError.value = ''
  try {
    await logoutAccount()
    await router.replace({ name: 'login' })
  } catch {
    logoutError.value = '退出失败，请检查网络后重试。'
  } finally {
    loggingOut.value = false
  }
}

async function runRecovery() {
  const intent = scope.pendingIntent
  if (!intent || scope.recoveryBusy) return
  const currentUserId = user.value?.id ?? null
  if (!isAdminScopeCurrent(intent, currentUserId)) {
    refreshPendingIntent()
    return
  }
  setRecoveryBusyFor(intent, true, currentUserId)
  try {
    const verdict = await recoverAdminIntent(intent)
    setRecoveryResultFor(intent, verdict.status, verdict.message, user.value?.id ?? null)
  } finally {
    setRecoveryBusyFor(intent, false, user.value?.id ?? null)
  }
}

function clearIntentHint() {
  const intent = scope.pendingIntent
  if (!intent) return
  const currentUserId = user.value?.id ?? null
  if (!dismissPendingIntent(intent.id, currentUserId)) {
    setRecoveryResultFor(intent, 'pending', '清除提示失败，请保留当前记录并人工核对。', currentUserId)
  }
}

function openAbandonDialog() {
  abandonError.value = ''
  abandonOpen.value = true
}

function confirmAbandon() {
  const intent = scope.pendingIntent
  if (!intent) {
    abandonOpen.value = false
    return
  }
  const currentUserId = user.value?.id ?? null
  if (!dismissPendingIntent(intent.id, currentUserId)) {
    abandonError.value = '放弃失败，请保留当前记录并人工核对。'
    return
  }
  abandonOpen.value = false
}

watch(() => route.fullPath, () => { menuOpen.value = false })
watch(() => scope.userId, (id) => {
  if (id !== null) refreshPendingIntent()
})

onMounted(() => {
  refreshPendingIntent()
  timer = window.setInterval(() => { now.value = new Date() }, 30000)
})
onBeforeUnmount(() => {
  if (timer !== undefined) window.clearInterval(timer)
})
</script>

<template>
  <div class="admin-shell">
    <div v-if="menuOpen" class="admin-backdrop" aria-hidden="true" @click="menuOpen = false"></div>
    <aside class="admin-sidebar" :class="{ 'is-open': menuOpen }" aria-label="管理端导航">
      <BrandMark to="/admin" />
      <p class="admin-side-title">静座　/　管理中心</p>
      <nav class="admin-nav">
        <template v-for="item in navItems" :key="item.name">
          <p v-if="item.groupBefore" class="admin-side-title admin-side-title--sub">用户与治理</p>
          <RouterLink
            :to="item.path"
            class="admin-nav__item"
            :class="{ 'is-active': isActive(item) }"
            :aria-current="isActive(item) ? 'page' : undefined"
          >
            <svg class="ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
              <path :d="icons[item.icon]" />
            </svg>
            <span>{{ item.label }}</span>
          </RouterLink>
        </template>
      </nav>
      <div class="admin-sidebar__foot">
        <button type="button" class="admin-logout" :disabled="loggingOut" @click="handleLogout">
          {{ loggingOut ? '退出中…' : '退出登录' }}
        </button>
        <p v-if="logoutError" class="admin-error-text" role="alert">{{ logoutError }}</p>
        <div class="admin-profile">
          <span class="admin-avatar" aria-hidden="true">{{ avatarText }}</span>
          <div>
            <b>{{ user?.real_name || '管理员' }}</b>
            <small>空间管理员</small>
          </div>
        </div>
      </div>
    </aside>
    <div class="admin-main">
      <header class="admin-header">
        <div class="admin-header__left">
          <button type="button" class="admin-menu-btn" aria-label="打开菜单" :aria-expanded="menuOpen" @click="menuOpen = !menuOpen">
            <svg class="ico" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">
              <path :d="icons.menu" />
            </svg>
          </button>
          <span class="admin-crumb-muted">校园自习空间　 / </span>
          <b>{{ pageTitle }}</b>
        </div>
        <div class="admin-header__right">
          <span class="admin-clock">{{ dateLabel }}</span>
          <span class="admin-pill admin-pill--calm">管理中心</span>
        </div>
      </header>
      <div v-if="scope.pendingIntent" class="admin-intent-banner" role="status">
        <div>
          <b>待核对操作：{{ describeAdminIntent(scope.pendingIntent) }}</b>
          <p v-if="scope.recoveryMessage" class="admin-intent-result">{{ scope.recoveryMessage }}</p>
          <p v-else>上次写入结果未确认。请使用只读查询核对；系统不会自动重新发送写请求。</p>
        </div>
        <div class="admin-intent-actions">
          <button type="button" class="admin-btn admin-btn--primary" :disabled="scope.recoveryBusy" @click="runRecovery">
            {{ scope.recoveryBusy ? '核对中…' : '只读核对' }}
          </button>
          <button v-if="scope.recoveryStatus === 'confirmed'" type="button" class="admin-btn" @click="clearIntentHint">完成核对并清除</button>
          <button type="button" class="admin-btn admin-btn--link" :disabled="scope.recoveryBusy" @click="openAbandonDialog">放弃待核对</button>
        </div>
      </div>
      <main class="admin-body">
        <RouterView />
      </main>
    </div>

    <AppDialog
      :open="abandonOpen"
      title="放弃待核对操作"
      eyebrow="谨慎操作"
      danger
      confirm-label="确认放弃核对"
      cancel-label="继续核对"
      @close="abandonOpen = false"
      @confirm="confirmAbandon"
    >
      <p class="admin-notice admin-notice--danger">放弃后，系统不再保留这次提交的核对记录，也不再追查本次提交是否成功；不会自动补发写入请求。</p>
      <p class="admin-sub">如果请求实际已经成功，业务数据与审计记录仍会保留。请确认你已通过业务列表或审计日志人工核对结果，或确认不再追溯本次操作。</p>
      <p v-if="abandonError" class="admin-error-text" role="alert">{{ abandonError }}</p>
    </AppDialog>
  </div>
</template>

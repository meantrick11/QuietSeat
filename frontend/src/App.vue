<script setup lang="ts">
import { watch } from 'vue'
import { RouterView } from 'vue-router'
import BrandMark from './components/BrandMark.vue'
import { useAuth } from './stores/auth'
import { syncReservationAccount } from './stores/reservations'
import { syncAdminAccount } from './stores/admin'

const { state } = useAuth()

watch(
  () => [state.status, state.user?.id] as const,
  ([status, userId]) => {
    if (status === 'authenticated' && typeof userId === 'number') {
      syncReservationAccount(userId)
      syncAdminAccount(userId)
    } else if (status === 'anonymous') {
      syncReservationAccount(null)
      syncAdminAccount(null)
    }
  },
  { immediate: true },
)
</script>

<template>
  <div v-if="state.status === 'unknown' || state.status === 'loading'" class="app-boot" role="status" aria-live="polite">
    <BrandMark />
    <p><span class="spinner" aria-hidden="true"></span> 正在恢复登录状态…</p>
  </div>
  <RouterView v-else />
</template>

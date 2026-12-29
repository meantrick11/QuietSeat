<script setup lang="ts">
import { RouterView } from 'vue-router'
import BrandMark from './components/BrandMark.vue'
import { useAuth } from './stores/auth'

const { state } = useAuth()
</script>

<template>
  <div v-if="state.status === 'unknown' || state.status === 'loading'" class="app-boot" role="status" aria-live="polite">
    <BrandMark />
    <p><span class="spinner" aria-hidden="true"></span> 正在恢复登录状态…</p>
  </div>
  <RouterView v-else />
</template>

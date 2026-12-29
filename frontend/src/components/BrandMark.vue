<script setup lang="ts">
import { RouterLink } from 'vue-router'

defineProps<{ to?: string }>()
</script>

<template>
  <RouterLink v-if="to" :to="to" class="brand-mark" aria-label="QuietSeat 静座 首页">
    <svg class="brand-mark__icon" viewBox="0 0 40 40" aria-hidden="true">
      <rect width="40" height="40" rx="12" fill="currentColor" />
      <path d="M9 12Q14 11 18 15V29Q14 25 9 26ZM21 15Q25 11 31 12V26Q25 25 21 29Z" fill="#ffffff" />
    </svg>
    <span>QuietSeat</span>
  </RouterLink>
  <div v-else class="brand-mark">
    <svg class="brand-mark__icon" viewBox="0 0 40 40" aria-hidden="true">
      <rect width="40" height="40" rx="12" fill="currentColor" />
      <path d="M9 12Q14 11 18 15V29Q14 25 9 26ZM21 15Q25 11 31 12V26Q25 25 21 29Z" fill="#ffffff" />
    </svg>
    <span>QuietSeat</span>
  </div>
</template>

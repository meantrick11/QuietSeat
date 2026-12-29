<script setup lang="ts">
import AppHeader from '../components/AppHeader.vue'
import BottomNav from '../components/BottomNav.vue'
</script>

<template>
  <div class="student-shell">
    <AppHeader />
    <main class="student-main">
      <slot />
    </main>
    <BottomNav />
  </div>
</template>

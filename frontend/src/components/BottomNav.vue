<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import AppIcon from './AppIcon.vue'
import { lastExploreQuery } from '../stores/lastExplore'

const route = useRoute()
const exploreLink = computed(() => ({ path: '/explore', query: lastExploreQuery.value ?? {} }))
const exploreActive = computed(() => route.name === 'explore' || route.name === 'room')
const reservationsActive = computed(() => route.name === 'reservations' || route.name === 'reservation-detail')
</script>

<template>
  <nav class="bottom-nav" aria-label="移动端主导航">
    <RouterLink
      to="/home"
      class="bottom-nav__item"
      :class="{ 'is-active': route.name === 'home' }"
      :aria-current="route.name === 'home' ? 'page' : undefined"
    >
      <AppIcon name="home" :size="19" />
      <span>首页</span>
    </RouterLink>
    <RouterLink
      :to="exploreLink"
      class="bottom-nav__item"
      :class="{ 'is-active': exploreActive }"
      :aria-current="exploreActive ? 'page' : undefined"
    >
      <AppIcon name="compass" :size="19" />
      <span>探索空间</span>
    </RouterLink>
    <RouterLink
      to="/reservations"
      class="bottom-nav__item"
      :class="{ 'is-active': reservationsActive }"
      :aria-current="reservationsActive ? 'page' : undefined"
    >
      <AppIcon name="calendar" :size="19" />
      <span>我的预约</span>
    </RouterLink>
    <RouterLink
      to="/statistics"
      class="bottom-nav__item"
      :class="{ 'is-active': route.name === 'statistics' }"
      :aria-current="route.name === 'statistics' ? 'page' : undefined"
    >
      <AppIcon name="stats" :size="19" />
      <span>学习足迹</span>
    </RouterLink>
  </nav>
</template>

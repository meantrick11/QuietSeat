<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import AppIcon from './AppIcon.vue'
import BrandMark from './BrandMark.vue'
import { lastExploreQuery } from '../stores/lastExplore'
import { logoutAccount, useAuth } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const { user } = useAuth()
const loggingOut = ref(false)
const logoutError = ref('')

const homeLink = { path: '/home' }
const exploreLink = computed(() => ({ path: '/explore', query: lastExploreQuery.value ?? {} }))
const avatarText = computed(() => user.value?.real_name?.trim().slice(0, 1) || '静')

function isActive(name: string): boolean {
  if (name === 'explore') return route.name === 'explore' || route.name === 'room'
  if (name === 'reservations') return route.name === 'reservations' || route.name === 'reservation-detail'
  return route.name === name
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
</script>

<template>
  <header class="app-header">
    <div class="app-header__inner">
      <BrandMark to="/home" />
      <nav class="app-nav" aria-label="主导航">
        <RouterLink
          :to="homeLink"
          class="app-nav__item"
          :class="{ 'is-active': isActive('home') }"
          :aria-current="isActive('home') ? 'page' : undefined"
        >
          <AppIcon name="home" />
          <span>首页</span>
        </RouterLink>
        <RouterLink
          :to="exploreLink"
          class="app-nav__item"
          :class="{ 'is-active': isActive('explore') }"
          :aria-current="isActive('explore') ? 'page' : undefined"
        >
          <AppIcon name="compass" />
          <span>探索空间</span>
        </RouterLink>
        <RouterLink to="/reservations" class="app-nav__item" :class="{ 'is-active': isActive('reservations') }" :aria-current="isActive('reservations') ? 'page' : undefined">
          <AppIcon name="calendar" />
          <span>我的预约</span>
        </RouterLink>
        <RouterLink to="/statistics" class="app-nav__item" :class="{ 'is-active': isActive('statistics') }" :aria-current="isActive('statistics') ? 'page' : undefined">
          <AppIcon name="stats" />
          <span>学习足迹</span>
        </RouterLink>
      </nav>
      <div class="profile">
        <span class="avatar" aria-hidden="true">{{ avatarText }}</span>
        <span class="profile__name">{{ user?.real_name || '同学' }}</span>
        <button type="button" class="link profile__logout" :disabled="loggingOut" @click="handleLogout">
          {{ loggingOut ? '退出中…' : '退出' }}
        </button>
      </div>
    </div>
    <p v-if="logoutError" class="header-error" role="alert">{{ logoutError }}</p>
  </header>
</template>

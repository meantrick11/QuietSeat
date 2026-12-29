<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import BrandMark from '../components/BrandMark.vue'
import { logoutAccount, useAuth } from '../stores/auth'

const router = useRouter()
const { user } = useAuth()
const loggingOut = ref(false)
const error = ref('')
const avatarText = computed(() => user.value?.real_name?.trim().slice(0, 1) || '管')

async function handleLogout() {
  if (loggingOut.value) return
  loggingOut.value = true
  error.value = ''
  try {
    await logoutAccount()
    await router.replace({ name: 'login' })
  } catch {
    error.value = '退出失败，请检查网络后重试。'
  } finally {
    loggingOut.value = false
  }
}
</script>

<template>
  <div class="pending-page">
    <header class="pending-header">
      <div class="pending-header__inner">
        <BrandMark />
        <div class="profile">
          <span class="avatar" aria-hidden="true">{{ avatarText }}</span>
          <span class="profile__name">{{ user?.real_name || '管理员' }}</span>
        </div>
      </div>
    </header>
    <main class="pending-main">
      <section class="pending-card" aria-label="管理员账号提示">
        <span class="eyebrow">管理员账号</span>
        <h1 class="lead">管理端即将开放</h1>
        <p class="muted">
          {{ user?.real_name || '管理员' }}，你当前登录的是管理员账号。学生端仅面向学生账号开放，
          管理端空间维护、预约查询与审计功能将在后续版本提供。
        </p>
        <p v-if="error" class="field-error" role="alert">{{ error }}</p>
        <div class="pending-card__actions">
          <button type="button" class="primary" :disabled="loggingOut" @click="handleLogout">
            <template v-if="loggingOut"><span class="spinner" aria-hidden="true"></span>退出中…</template>
            <template v-else>退出登录</template>
          </button>
        </div>
      </section>
    </main>
  </div>
</template>

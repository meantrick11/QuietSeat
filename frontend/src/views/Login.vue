<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BrandMark from '../components/BrandMark.vue'
import LoginScene from '../components/LoginScene.vue'
import { ApiError } from '../api/client'
import { noticeMessage, resolvePostLoginTarget } from '../lib/sessionGuard'
import { loginAccount, useAuth } from '../stores/auth'

const route = useRoute()
const router = useRouter()
const { state } = useAuth()

const username = ref('')
const password = ref('')
const submitting = ref(false)
const error = ref('')

const notice = computed(() => noticeMessage(state.notice))
const noticeRole = computed(() => (state.notice === 'expired' ? 'alert' : 'status'))

async function submit() {
  if (submitting.value) return
  error.value = ''
  const account = username.value.trim()
  if (!account || !password.value) {
    error.value = '请完整填写账号与密码。'
    return
  }
  submitting.value = true
  try {
    const user = await loginAccount(account, password.value)
    password.value = ''
    const target = resolvePostLoginTarget(user.role, route.query.redirect)
    await router.replace(target)
  } catch (err) {
    if (err instanceof ApiError) {
      if (err.status === 401 && err.code === 'INVALID_CREDENTIALS') {
        error.value = '账号或密码错误，请重新输入。'
      } else if (err.status === 422) {
        error.value = '请检查账号与密码格式后重试。'
      } else if (err.status === 0) {
        error.value = '请求超时，请检查网络后重试。'
      } else {
        error.value = '登录失败，请稍后重试。'
      }
    } else if (err instanceof DOMException && err.name === 'AbortError') {
      error.value = ''
    } else {
      error.value = '无法连接预约服务，请检查网络后重试。'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <section class="login-scene" aria-label="QuietSeat 静座 校园自习空间">
      <div class="login-scene__copy">
        <BrandMark />
        <p class="lead">留一席安静，<br />给今天的自己。</p>
        <p class="login-scene__subtitle">静座　/　校园自习空间预约</p>
      </div>
      <LoginScene />
    </section>

    <main class="login-form-wrap">
      <form class="credentials" novalidate @submit.prevent="submit">
        <span class="eyebrow">学生入口　/　校园账号</span>
        <h1 class="lead">欢迎回来</h1>
        <p class="credentials__subtitle">使用学校分配的账号登录，即可开始预约。</p>

        <p v-if="notice" class="form-notice" :role="noticeRole">{{ notice }}</p>

        <label class="field-label" for="login-username">账号</label>
        <input
          id="login-username"
          v-model="username"
          class="text-input"
          name="username"
          type="text"
          inputmode="text"
          autocomplete="username"
          autocapitalize="none"
          spellcheck="false"
          placeholder="请输入学号或账号"
          :disabled="submitting"
        />

        <label class="field-label" for="login-password">密码</label>
        <input
          id="login-password"
          v-model="password"
          class="text-input"
          name="password"
          type="password"
          autocomplete="current-password"
          placeholder="请输入密码"
          :disabled="submitting"
        />

        <p v-if="error" class="field-error" role="alert">{{ error }}</p>

        <button class="primary" type="submit" :disabled="submitting" :aria-busy="submitting">
          <template v-if="submitting"><span class="spinner" aria-hidden="true"></span>正在登录…</template>
          <template v-else>登录静座　→</template>
        </button>
        <p class="credentials__footnote">登录状态保存在当前浏览器会话中，请勿在公共设备保存密码。如需帮助，请联系空间管理员。</p>
      </form>
    </main>
  </div>
</template>

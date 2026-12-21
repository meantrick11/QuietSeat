<script setup lang="ts">
import { onMounted, ref } from 'vue'

const checking = ref(false)
const message = ref('正在连接预约服务…')

async function checkHealth() {
  checking.value = true
  message.value = '正在连接预约服务…'
  try {
    const response = await fetch('/api/health', { signal: AbortSignal.timeout(5000) })
    if (!response.ok) throw new Error('HTTP ' + response.status)
    const data = await response.json()
    if (data.service !== 'quietseat' || data.status !== 'ok') {
      throw new Error('健康检查响应不符合约定')
    }
    message.value = 'API 已连接，尚未检查数据库。'
  } catch (error) {
    console.error('预约服务健康检查失败', error)
    message.value = '连接失败，请检查本机 8000 端口的预约服务。'
  } finally {
    checking.value = false
  }
}

onMounted(checkHealth)
</script>

<template>
  <main>
    <strong>静隅 / QuietSeat</strong>
    <h1>校园自习空间预约系统</h1>
    <p role="status">{{ message }}</p>
    <button :disabled="checking" @click="checkHealth">重新检测</button>
  </main>
</template>

<style>
body { margin: 0; background: #f6f8f6; color: #172b25; font-family: system-ui, sans-serif; }
main { max-width: 42rem; margin: 15vh auto; padding: 2rem; }
strong { color: #176b52; letter-spacing: .08em; }
h1 { font-size: clamp(2rem, 5vw, 3.5rem); margin: 1rem 0; }
button { margin-top: 1rem; background: #176b52; color: white; border: 0;
  border-radius: .75rem; padding: .8rem 1.5rem; font: inherit; cursor: pointer; }
button:disabled { opacity: .6; cursor: wait; }
</style>

<script setup lang="ts">
withDefaults(defineProps<{
  kind: 'loading' | 'empty' | 'error'
  title?: string
  message?: string
  busyLabel?: string
}>(), {
  title: '',
  message: '',
  busyLabel: '正在加载…',
})

defineEmits<{ retry: [] }>()
</script>

<template>
  <div v-if="kind === 'loading'" class="state-card state-card--loading" role="status" aria-live="polite">
    <div class="skeleton-grid" aria-hidden="true">
      <span v-for="index in 3" :key="index" class="skeleton-card">
        <i></i>
        <b></b>
        <em></em>
      </span>
    </div>
    <p class="state-loading-text"><span class="spinner" aria-hidden="true"></span>{{ busyLabel }}</p>
  </div>
  <div
    v-else
    class="state-card empty"
    :class="{ 'state-card--error': kind === 'error' }"
    :role="kind === 'error' ? 'alert' : 'status'"
  >
    <h2>{{ title }}</h2>
    <p v-if="message" class="muted">{{ message }}</p>
    <div class="state-actions">
      <slot name="action">
        <button v-if="kind === 'error'" type="button" class="primary state-primary" @click="$emit('retry')">
          重新加载
        </button>
      </slot>
    </div>
  </div>
</template>

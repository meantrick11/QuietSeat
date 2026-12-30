<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  page: number
  pageSize: number
  total: number
  busy?: boolean
}>(), { busy: false })
const emit = defineEmits<{ 'update:page': [page: number] }>()

const totalPages = computed(() => Math.max(1, Math.ceil(props.total / Math.max(1, props.pageSize))))
const canPrev = computed(() => props.page > 1)
const canNext = computed(() => props.page < totalPages.value)
</script>

<template>
  <div class="admin-pagination" role="navigation" aria-label="分页">
    <span class="admin-pagination__total">共 {{ total }} 条 · 第 {{ page }} / {{ totalPages }} 页</span>
    <div class="admin-pagination__actions">
      <button type="button" class="admin-btn" :disabled="busy || !canPrev" @click="emit('update:page', page - 1)">上一页</button>
      <button type="button" class="admin-btn" :disabled="busy || !canNext" @click="emit('update:page', page + 1)">下一页</button>
    </div>
  </div>
</template>

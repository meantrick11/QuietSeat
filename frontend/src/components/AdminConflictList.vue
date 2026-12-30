<script setup lang="ts">
import type { AdminConflict } from '../api/client'
import type { ConflictSummary } from '../lib/adminFormat'
import { formatShanghaiTime, statusLabel } from '../lib/adminFormat'

withDefaults(defineProps<{
  summary: ConflictSummary
  disabled?: boolean
  showCancel?: boolean
}>(), { disabled: false, showCancel: true })
const emit = defineEmits<{ cancel: [conflict: AdminConflict]; viewAll: [] }>()
</script>

<template>
  <div class="admin-notice admin-notice--danger" role="alert">
    <b>与 {{ summary.total }} 条有效预约冲突，原设置保持不变。</b>
    <p v-if="summary.truncated" style="margin:6px 0 0">
      共 {{ summary.total }} 条有效预约，当前仅展示前 {{ summary.shown.length }} 条；请通过相关预约列表核对全部冲突。
    </p>
    <div class="admin-conflicts">
      <div v-for="item in summary.shown" :key="item.reservation_id" class="admin-conflict-row">
        <div>
          <b>{{ item.seat_number }}　{{ formatShanghaiTime(item.start_time) }} – {{ formatShanghaiTime(item.end_time) }}</b>
          <small class="admin-sub">预约 #{{ item.reservation_id }} · {{ statusLabel(item.status) }}</small>
        </div>
        <div class="admin-inline-actions">
          <button
            v-if="showCancel !== false && item.status === 'BOOKED'"
            type="button"
            class="admin-btn"
            :disabled="disabled"
            @click="emit('cancel', item)"
          >处理预约（管理取消）</button>
          <span v-else-if="item.status === 'CHECKED_IN'" class="admin-sub">已签到，不可强制取消，请等待结束或调整时段</span>
          <span v-else class="admin-sub">该状态不可管理取消</span>
        </div>
      </div>
    </div>
    <div class="admin-inline-actions" style="margin-top:10px">
      <button type="button" class="admin-btn admin-btn--link" :disabled="disabled" @click="emit('viewAll')">查看相关预约列表 →</button>
      <span class="admin-sub">可在相关预约列表中筛选并翻页核对全部冲突。</span>
    </div>
  </div>
</template>

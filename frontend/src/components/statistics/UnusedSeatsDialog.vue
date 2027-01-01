<script setup lang="ts">
import { computed } from 'vue'
import type { AdminUnusedSeat } from '../../api/statistics.ts'
import { groupUnusedSeats } from '../../lib/statistics.ts'
import AppDialog from '../AppDialog.vue'

const props = defineProps<{
  open: boolean
  seats: AdminUnusedSeat[]
}>()

const emit = defineEmits<{
  close: []
}>()

const groups = computed(() => groupUnusedSeats(props.seats))
</script>

<template>
  <AppDialog
    :open="open"
    title="期间未预约座位"
    eyebrow="所选区间"
    hide-confirm
    cancel-label="关闭"
    @close="emit('close')"
  >
    <p class="stat-dialog-summary">
      所选区间内共 <b>{{ seats.length }}</b> 个座位没有任何非取消预约记录。
    </p>
    <p class="stat-dialog-note">清单按空间分组，包含当前停用或维修的座位。</p>
    <p v-if="seats.length === 0" class="stat-empty-line">该期间所有座位均有预约记录。</p>
    <div v-else class="stat-unused-groups">
      <section v-for="group in groups" :key="group.room_id" class="stat-unused-group">
        <h3>{{ group.room_name }} <small>{{ group.seats.length }} 座</small></h3>
        <div class="stat-unused-chips">
          <span v-for="seat in group.seats" :key="`${group.room_id}:${seat.seat_id}`" class="stat-unused-chip">
            {{ seat.seat_number }}
          </span>
        </div>
      </section>
    </div>
  </AppDialog>
</template>

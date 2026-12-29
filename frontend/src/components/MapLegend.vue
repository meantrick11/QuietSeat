<script setup lang="ts">
defineProps<{ filtersActive: boolean }>()
</script>

<template>
  <div class="seat-legend" aria-label="座位状态图例">
    <span><i class="legend-seat legend-seat--available"></i>可选</span>
    <span><i class="legend-seat legend-seat--selected"></i>已选</span>
    <span><i class="legend-seat legend-seat--unavailable"></i>当前不可选</span>
    <span><i class="legend-seat legend-seat--maintenance"></i>维修</span>
    <span><i class="legend-seat legend-seat--disabled"></i>停用</span>
    <span><i class="legend-seat legend-seat--mine"></i>本人预约</span>
    <span v-if="filtersActive"><i class="legend-seat legend-seat--filtered"></i>不符筛选</span>
  </div>
</template>

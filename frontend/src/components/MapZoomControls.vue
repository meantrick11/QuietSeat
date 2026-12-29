<script setup lang="ts">
import { computed } from 'vue'
import { formatZoomPercent, isZoomed, zoomIn, zoomOut } from '../lib/viewport'

const props = defineProps<{ zoom: number }>()
defineEmits<{ 'zoom-in': []; 'zoom-out': []; reset: [] }>()

const percent = computed(() => formatZoomPercent(props.zoom))
const canZoomIn = computed(() => zoomIn(props.zoom) !== props.zoom)
const canZoomOut = computed(() => zoomOut(props.zoom) !== props.zoom)
const canReset = computed(() => isZoomed(props.zoom))
</script>

<template>
  <div class="map-zoom" role="group" aria-label="地图缩放控制">
    <button type="button" class="map-zoom__btn" aria-label="缩小地图" :disabled="!canZoomOut" @click="$emit('zoom-out')">−</button>
    <output class="map-zoom__value" aria-live="polite">{{ percent }}</output>
    <button type="button" class="map-zoom__btn" aria-label="放大地图" :disabled="!canZoomIn" @click="$emit('zoom-in')">＋</button>
    <button type="button" class="map-zoom__reset" aria-label="恢复完整视图" :disabled="!canReset" @click="$emit('reset')">恢复视图</button>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

type IconName = 'home' | 'compass' | 'calendar' | 'stats' | 'bolt' | 'window' | 'quiet' | 'clock'

const props = withDefaults(defineProps<{ name: IconName; size?: number }>(), { size: 18 })

const paths: Record<IconName, string> = {
  home: 'M3 10L12 3L21 10V21H15V14H9V21H3Z',
  compass: 'M12 22S4 15 4 9A8 8 0 0 1 20 9Q20 14 12 22M9 9a3 3 0 1 0 6 0a3 3 0 1 0-6 0',
  calendar: 'M4 5H20V21H4ZM8 3V7M16 3V7M4 10H20',
  stats: 'M5 20V13M12 20V4M19 20V9',
  bolt: 'M13 2L4 14H11L10 22L20 9H13Z',
  window: 'M3 3H21V21H3ZM12 3V21M3 12H21',
  quiet: 'M3 10H7L12 5V19L7 14H3ZM16 9L22 15M16 15L22 9',
  clock: 'M12 2a10 10 0 1 0 .01 0M12 6V12L16 14',
}

const path = computed(() => paths[props.name])
</script>

<template>
  <svg
    class="ico"
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.7"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <path :d="path" />
  </svg>
</template>

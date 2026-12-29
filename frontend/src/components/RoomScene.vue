<script setup lang="ts">
import { computed } from 'vue'
import { roomSceneSvg } from '../lib/illustrations'

const props = defineProps<{ name: string }>()
const art = computed(() => roomSceneSvg(props.name))
</script>

<template>
  <div class="room-art" aria-hidden="true" v-html="art"></div>
</template>

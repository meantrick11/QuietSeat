<script setup lang="ts">
import { computed } from 'vue'
import { campusHeroSvg } from '../lib/illustrations'

const art = computed(() => campusHeroSvg())
</script>

<template>
  <div class="heroBox__art" aria-hidden="true" v-html="art"></div>
</template>

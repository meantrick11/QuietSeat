<script setup lang="ts">
import { computed } from 'vue'
import { loginSceneSvg } from '../lib/illustrations'

const art = computed(() => loginSceneSvg())
</script>

<template>
  <div class="login-scene__art" aria-hidden="true" v-html="art"></div>
</template>

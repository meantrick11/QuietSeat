<script setup lang="ts">
import AppIcon from './AppIcon.vue'

export interface FacilitySelection {
  power: boolean
  window: boolean
  quiet: boolean
}

const props = defineProps<{ modelValue: FacilitySelection }>()
const emit = defineEmits<{ 'update:modelValue': [value: FacilitySelection] }>()

const items: Array<{ key: keyof FacilitySelection; label: string; icon: 'bolt' | 'window' | 'quiet' }> = [
  { key: 'power', label: '电源', icon: 'bolt' },
  { key: 'window', label: '靠窗', icon: 'window' },
  { key: 'quiet', label: '安静', icon: 'quiet' },
]

function toggle(key: keyof FacilitySelection) {
  emit('update:modelValue', { ...props.modelValue, [key]: !props.modelValue[key] })
}
</script>

<template>
  <div class="filters" role="group" aria-label="设施筛选">
    <button
      v-for="item in items"
      :key="item.key"
      type="button"
      class="filter-chip"
      :class="{ 'is-active': modelValue[item.key] }"
      :aria-pressed="modelValue[item.key]"
      @click="toggle(item.key)"
    >
      <AppIcon :name="item.icon" :size="15" />
      {{ item.label }}
    </button>
  </div>
</template>

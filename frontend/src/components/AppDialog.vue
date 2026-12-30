<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, useId, watch } from 'vue'

const props = withDefaults(defineProps<{
  open: boolean
  title: string
  eyebrow?: string
  busy?: boolean
  confirmLabel?: string
  cancelLabel?: string
  danger?: boolean
  hideConfirm?: boolean
  initialFocus?: 'auto' | 'first' | 'panel'
}>(), {
  eyebrow: '',
  busy: false,
  confirmLabel: '确认',
  cancelLabel: '返回',
  danger: false,
  hideConfirm: false,
  initialFocus: 'auto',
})

const emit = defineEmits<{ close: []; confirm: [] }>()

const titleId = `dialog-title-${useId()}`
const panel = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
let previousOverflow = ''

function focusables(): HTMLElement[] {
  if (!panel.value) return []
  return Array.from(panel.value.querySelectorAll<HTMLElement>(
    'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  )).filter((item) => item.offsetParent !== null)
}

function onDocumentKeydown(event: KeyboardEvent): void {
  if (!props.open) return
  if (event.key === 'Escape') {
    event.preventDefault()
    if (!props.busy) emit('close')
    return
  }
  if (event.key !== 'Tab') return
  const items = focusables()
  if (items.length === 0) {
    event.preventDefault()
    panel.value?.focus()
    return
  }
  const first = items[0]
  const last = items[items.length - 1]
  const active = document.activeElement as HTMLElement | null
  if (event.shiftKey) {
    if (active === first || !panel.value?.contains(active)) {
      event.preventDefault()
      last.focus()
    }
  } else if (active === last || !panel.value?.contains(active)) {
    event.preventDefault()
    first.focus()
  }
}

function close(): void {
  if (!props.busy) emit('close')
}

function confirm(): void {
  if (!props.busy && !props.hideConfirm) emit('confirm')
}

function activate(): void {
  previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
  previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  document.addEventListener('keydown', onDocumentKeydown)
  void nextTick(() => {
    const items = focusables()
    if (props.initialFocus === 'panel') panel.value?.focus()
    else if (props.initialFocus === 'first' || !props.hideConfirm) (items[0] ?? panel.value)?.focus()
    else (items[items.length - 1] ?? panel.value)?.focus()
  })
}

function deactivate(): void {
  document.removeEventListener('keydown', onDocumentKeydown)
  document.body.style.overflow = previousOverflow
  if (previousFocus && previousFocus.isConnected) previousFocus.focus()
  previousFocus = null
}

watch(() => props.open, (isOpen) => {
  if (isOpen) activate()
  else deactivate()
}, { immediate: true })

onBeforeUnmount(() => {
  document.removeEventListener('keydown', onDocumentKeydown)
  if (props.open) document.body.style.overflow = previousOverflow
})
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="app-dialog-backdrop" @click.self="close">
      <section
        ref="panel"
        class="app-dialog"
        role="dialog"
        aria-modal="true"
        :aria-labelledby="titleId"
        :aria-busy="busy"
        tabindex="-1"
      >
        <div class="app-dialog__head">
          <span v-if="eyebrow" class="eyebrow">{{ eyebrow }}</span>
          <h2 :id="titleId">{{ title }}</h2>
        </div>
        <div class="app-dialog__body">
          <slot />
        </div>
        <div class="app-dialog__actions">
          <button type="button" class="app-dialog__cancel" :disabled="busy" @click="close">
            {{ cancelLabel }}
          </button>
          <button
            v-if="!hideConfirm"
            type="button"
            class="primary app-dialog__confirm"
            :class="{ 'is-danger': danger }"
            :disabled="busy"
            :aria-busy="busy"
            @click="confirm"
          >
            <template v-if="busy"><span class="spinner" aria-hidden="true"></span>{{ confirmLabel }}</template>
            <template v-else>{{ confirmLabel }}</template>
          </button>
        </div>
      </section>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { t } from '../i18n'
import { nextTick, onUnmounted, ref, useId, watch } from 'vue'
import { X } from 'lucide-vue-next'

const props = defineProps<{ open: boolean; title: string; busy?: boolean }>()
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement | null>(null)
const labelId = useId()
const offset = ref(0)
const dragging = ref(false)
const closing = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
let gesture: { id: number; start: number; startOffset: number; samples: { y: number; time: number }[] } | undefined

watch(() => props.open, async () => {
  await nextTick()
  clearTimeout(timer)
  const panel = dialog.value
  if (!panel) return
  if (props.open) {
    closing.value = false
    offset.value = 0
    if (!panel.open) panel.showModal()
  } else if (panel.open) {
    gesture = undefined
    dragging.value = false
    closing.value = true
    timer = setTimeout(() => {
      panel.close()
      closing.value = false
      offset.value = 0
    }, matchMedia('(prefers-reduced-motion: reduce)').matches ? 130 : 230)
  }
}, { immediate: true })
onUnmounted(() => clearTimeout(timer))

function close() {
  if (!props.busy) emit('close')
}

function startDrag(event: PointerEvent) {
  if (props.busy || !event.isPrimary || event.button !== 0 ||
      matchMedia('(prefers-reduced-motion: reduce)').matches || !dialog.value) return
  const transform = getComputedStyle(dialog.value).transform
  const startOffset = transform === 'none' ? 0 : new DOMMatrixReadOnly(transform).m42
  gesture = { id: event.pointerId, start: event.clientY, startOffset,
    samples: [{ y: event.clientY, time: event.timeStamp }] }
  offset.value = startOffset
  dragging.value = true
  const handle = event.currentTarget as HTMLElement
  handle.setPointerCapture(event.pointerId)
}

function drag(event: PointerEvent) {
  if (gesture?.id !== event.pointerId) return
  const position = gesture.startOffset + event.clientY - gesture.start
  offset.value = position >= 0 ? position : position / (3 + Math.abs(position) / 40)
  gesture.samples = [...gesture.samples, { y: event.clientY, time: event.timeStamp }]
    .filter(sample => event.timeStamp - sample.time < 110)
}

function endDrag(event: PointerEvent) {
  if (gesture?.id !== event.pointerId) return
  const sample = gesture.samples[0]
  const velocity = sample ? (event.clientY - sample.y) / Math.max(event.timeStamp - sample.time, 1) : 0
  gesture = undefined
  dragging.value = false
  const threshold = Math.min(140, (dialog.value?.offsetHeight ?? 400) * 0.3)
  if (event.type === 'pointerup' && !props.busy && offset.value > 16 &&
      (offset.value >= threshold || offset.value + Math.max(0, velocity) * 160 > threshold)) close()
  else offset.value = 0
}
</script>

<template>
  <dialog ref="dialog" class="modal" :class="{ closing, dragging }" :style="{ '--drag-y': offset + 'px' }"
    :aria-labelledby="labelId" @cancel.prevent="close" @click.self="close">
    <div class="modal-inner">
      <div class="sheet-handle" aria-hidden="true" @pointerdown="startDrag" @pointermove="drag"
        @pointerup="endDrag" @pointercancel="endDrag" @lostpointercapture="endDrag"><span></span></div>
      <div class="modal-heading">
        <h2 :id="labelId" class="section-title">{{ title }}</h2>
        <button :disabled="busy" class="btn btn-icon" :aria-label="t('common.close')" type="button" @click="close"><X :size="19" /></button>
      </div>
      <slot />
    </div>
  </dialog>
</template>

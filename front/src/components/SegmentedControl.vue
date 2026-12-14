<script setup lang="ts" generic="T extends string">
import { nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { Component } from 'vue'

const props = defineProps<{
  modelValue: T
  options: readonly { id: T; label: string; icon?: Component }[]
  label: string
  links?: boolean
  iconsOnly?: boolean
}>()
const emit = defineEmits<{ 'update:modelValue': [value: T] }>()
const group = ref<HTMLElement>()
const marker = ref({ width: '0px', transform: 'translateX(0px)' })
let observer: ResizeObserver | undefined

function measure() {
  const selected = group.value?.querySelector<HTMLElement>('[data-selected="true"]')
  if (selected?.offsetWidth) {
    marker.value = { width: selected.offsetWidth + 'px', transform: 'translateX(' + selected.offsetLeft + 'px)' }
  }
}

function move(event: KeyboardEvent) {
  const keys = ['ArrowLeft', 'ArrowRight', 'Home', 'End']
  if (props.links || !keys.includes(event.key)) return
  event.preventDefault()
  const count = props.options.length
  if (!count) return
  const focused = Array.from(group.value?.querySelectorAll('button') ?? [])
  const index = focused.indexOf(document.activeElement as HTMLButtonElement)
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? count - 1
    : (index + (event.key === 'ArrowRight' ? 1 : -1) + count) % count
  const option = props.options[next]
  if (option) {
    focused[next]?.focus()
    emit('update:modelValue', option.id)
  }
}

onMounted(() => {
  if (!group.value) return
  observer = new ResizeObserver(measure)
  observer.observe(group.value)
  for (const option of group.value.children) {
    if (option.matches('[data-selected]')) observer.observe(option)
  }
  measure()
})
onUnmounted(() => observer?.disconnect())
watch(() => props.modelValue, () => nextTick(measure))
</script>

<template>
  <div ref="group" class="segmented" :role="links ? 'navigation' : 'group'" :aria-label="label" @keydown="move">
    <span class="segment-marker" :style="marker" aria-hidden="true"></span>
    <component v-for="option in options" :is="links ? 'RouterLink' : 'button'" :key="option.id"
      class="segment-option" :data-selected="modelValue === option.id" :title="iconsOnly ? option.label : undefined"
      v-bind="links ? { to: option.id, 'aria-current': modelValue === option.id ? 'page' : undefined } :
        { type: 'button', 'aria-pressed': modelValue === option.id, 'aria-label': iconsOnly ? option.label : undefined }"
      @click="!links && emit('update:modelValue', option.id)">
      <component :is="option.icon" v-if="option.icon" :size="15" aria-hidden="true" />
      <span v-if="!iconsOnly">{{ option.label }}</span>
    </component>
  </div>
</template>

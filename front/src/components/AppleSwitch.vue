<script setup lang="ts">
const model = defineModel<boolean>({ required: true })
defineProps<{ label: string; disabled?: boolean }>()
</script>

<template>
  <button class="apple-switch" type="button" role="switch" :aria-checked="model" :aria-label="label"
    :disabled="disabled" @click="model = !model">
    <span class="switch-track"><span class="switch-thumb"></span></span>
  </button>
</template>

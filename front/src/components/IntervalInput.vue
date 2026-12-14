<script setup lang="ts">
import { t } from '../i18n'
import { intervalLabel, intervalPresets } from '../format'
const minutes = defineModel<number>({ required: true })
withDefaults(defineProps<{ label: string; minimum?: number; presets?: number[] }>(), { minimum: 10 })
</script>

<template>
  <div class="field">
    <label class="field">
      <span>{{ label }}</span>
      <span class="input-unit"><input v-model.number="minutes" type="number" :min="minimum" :max="Number.MAX_SAFE_INTEGER" step="1" required /><span>{{ t('common.minutes') }}</span></span>
    </label>
    <div class="flex flex-wrap gap-1.5">
      <button v-for="value in presets ?? intervalPresets" :key="value" type="button"
        :class="['chip', { 'chip-active': minutes === value }]"
        :aria-pressed="minutes === value" @click="minutes = value">{{ intervalLabel(value) }}</button>
    </div>
  </div>
</template>

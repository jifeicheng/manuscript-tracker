<script setup lang="ts">
import { t } from '../i18n'
import { ChevronDown } from 'lucide-vue-next'
import { onUnmounted, ref, useId } from 'vue'
import { api, errorText } from '../api'
import { intervalLabel, intervalPresets } from '../format'
import { useToast } from '../stores/toast'
import type { Submission } from '../types'

const props = defineProps<{ submissionId: number; interval: number }>()
const emit = defineEmits<{ saved: [submission: Submission] }>()
const toast = useToast()
const id = useId()
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLElement>()
const minutes = ref(props.interval)
const open = ref(false)
const saving = ref(false)
const error = ref('')
const presets = ['30m', '1h', '2h', '6h', '12h', '24h']

function position() {
  if (!trigger.value || !panel.value) return
  const anchor = trigger.value.getBoundingClientRect()
  const width = panel.value.offsetWidth
  const height = panel.value.offsetHeight
  const left = Math.max(12, Math.min(anchor.left, document.documentElement.clientWidth - width - 12))
  const above = anchor.bottom + height + 18 > innerHeight && anchor.top > height + 18
  const top = above ? anchor.top - height - 7 : Math.max(10, Math.min(anchor.bottom + 7, innerHeight - height - 10))
  Object.assign(panel.value.style, { left: left + 'px', top: top + 'px',
    transformOrigin: (anchor.left - left + anchor.width / 2) + 'px ' + (above ? 'bottom' : 'top') })
}

function listen(active: boolean) {
  if (active) {
    window.addEventListener('resize', position)
    window.addEventListener('scroll', position, true)
  } else {
    window.removeEventListener('resize', position)
    window.removeEventListener('scroll', position, true)
  }
}

function shown() {
  open.value = !!panel.value?.matches(':popover-open')
  listen(open.value)
  if (open.value) position()
}

function toggle() {
  if (panel.value?.matches(':popover-open')) panel.value.hidePopover()
  else {
    minutes.value = props.interval
    error.value = ''
    panel.value?.showPopover()
    position()
  }
}

async function save() {
  saving.value = true
  error.value = ''
  try {
    const row = await api<Submission>('/submissions/' + props.submissionId, {
      method: 'PUT', body: { interval_minutes: minutes.value },
    })
    emit('saved', row)
    toast.show(t('paper.intervalSaved') + intervalLabel(row.interval_minutes))
    panel.value?.hidePopover()
    trigger.value?.focus()
  } catch (err) {
    error.value = errorText(err)
    position()
  } finally { saving.value = false }
}

onUnmounted(() => listen(false))
</script>

<template>
  <button ref="trigger" type="button" class="interval-trigger" :aria-expanded="open" :aria-controls="id"
    aria-haspopup="dialog" :title="t('paper.adjust') + intervalLabel(interval)" @click.stop="toggle">
    {{ intervalLabel(interval) }}<ChevronDown :size="12" aria-hidden="true" />
  </button>
  <div :id="id" ref="panel" class="interval-popover glass" popover="auto" role="dialog" :aria-label="t('paper.change')"
    @toggle="shown" @click.stop>
    <form class="form-stack" @submit.prevent="save">
      <strong class="text-sm">{{ t('paper.interval') }}</strong>
      <div class="flex flex-wrap gap-1">
        <button v-for="(value, index) in intervalPresets" :key="value" type="button" :aria-pressed="minutes === value"
          :class="['chip', { 'chip-active': minutes === value }]" @click="minutes = value">{{ presets[index] }}</button>
      </div>
      <label class="field"><span>{{ t('paper.custom') }}</span>
        <input v-model.number="minutes" inputmode="numeric" type="number" min="10" :max="Number.MAX_SAFE_INTEGER" step="1" required />
      </label>
      <p v-if="error" class="notice danger" role="alert">{{ error }}</p>
      <button class="btn btn-primary" type="submit" :disabled="saving">{{ saving ? t('common.saving') : t('paper.save') }}</button>
    </form>
  </div>
</template>

<script setup lang="ts">
import { t } from '../i18n'
import { AlertCircle, CheckCircle2, ChevronDown, RefreshCw, X } from 'lucide-vue-next'
import { computed, onUnmounted, ref, watch } from 'vue'
import { useSync } from '../stores/sync'

const sync = useSync()
const visible = ref(false)
const expanded = ref(false)
let timer: ReturnType<typeof setTimeout> | undefined
const heading = computed(() => {
  const status = sync.status
  if (!status) return ''
  return status.state === 'idle' ? '' : t((status.operation ?? 'sync') + '.' + status.state)
})
watch([() => sync.status?.run_id, () => sync.status?.state], () => {
  clearTimeout(timer)
  expanded.value = false
  visible.value = !!sync.status && sync.status.state !== 'idle'
  if (sync.status?.state === 'succeeded') {
    const age = sync.status.finished_at ? Date.now() - Date.parse(sync.status.finished_at) : 0
    if (age > 6000) visible.value = false
    else timer = setTimeout(() => { visible.value = false }, 3200)
  }
}, { immediate: true })
onUnmounted(() => clearTimeout(timer))
</script>

<template>
  <Transition name="toast">
    <aside v-if="sync.error || (visible && sync.status)" class="sync-float glass" :aria-label="t('sync.progress')">
      <div class="sync-line">
        <AlertCircle v-if="sync.error" :size="16" class="danger-text shrink-0" />
        <RefreshCw v-else-if="sync.running" :size="16" class="spin accent-text shrink-0" />
        <CheckCircle2 v-else-if="sync.status?.state === 'succeeded'" :size="16" class="success-text shrink-0" />
        <AlertCircle v-else :size="16" class="danger-text shrink-0" />
        <div class="min-w-0 grow" aria-live="polite">
          <strong>{{ sync.error || heading }}</strong>
          <span v-if="!sync.error && sync.status" class="sync-count">
            {{ sync.status.completed_items }} / {{ sync.status.total_items }}
            <template v-if="sync.status.operation === 'sync'"> · {{ t('sync.count', sync.status) }}</template>
          </span>
        </div>
        <button v-if="sync.status?.error" type="button" class="btn btn-icon" :aria-expanded="expanded"
          :aria-label="t('sync.reason')" @click="expanded = !expanded"><ChevronDown :size="16" :class="{ 'rotate-180': expanded }" /></button>
        <button v-if="!sync.running && !sync.error" type="button" class="btn btn-icon" :aria-label="t('sync.close')" @click="visible = false"><X :size="15" /></button>
      </div>
      <progress v-if="sync.running && sync.status" :value="sync.status.total_items ? sync.status.completed_items : undefined"
        :max="sync.status.total_items || 1" :aria-label="t('sync.progress')"></progress>
      <div v-if="sync.status?.error" class="reveal" :class="{ expanded }" :inert="!expanded">
        <div><p class="danger-text sync-error">{{ sync.status.error }}</p></div>
      </div>
    </aside>
  </Transition>
</template>

import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, ApiError, errorText } from '../api'
import type { Platform, SyncStatus } from '../types'

export const useSync = defineStore('sync', () => {
  const status = ref<SyncStatus | null>(null)
  const error = ref('')
  const starting = ref(false)
  const running = computed(() => status.value?.state === 'running')
  const busy = computed(() => starting.value || running.value)
  let timer: ReturnType<typeof setTimeout> | undefined
  let polling = false
  let generation = 0
  let requestId = 0

  async function refresh() {
    const id = ++requestId
    try {
      const value = await api<SyncStatus>('/sync/status')
      if (id !== requestId) return
      status.value = value
      error.value = ''
    } catch (err) {
      if (id === requestId) error.value = errorText(err)
    }
  }

  function schedule(delay: number) {
    clearTimeout(timer)
    if (!polling) return
    const cycle = generation
    timer = setTimeout(async () => {
      await refresh()
      if (cycle === generation) schedule(running.value ? 1000 : 5000)
    }, delay)
  }

  function startPolling() {
    polling = true
    schedule(0)
  }

  function stopPolling() {
    polling = false
    generation++
    requestId++
    clearTimeout(timer)
    status.value = null
    error.value = ''
  }

  function trackConflict(err: unknown) {
    if (err instanceof ApiError && err.sync) {
      requestId++
      status.value = err.sync
      schedule(1000)
    }
  }

  async function trigger(platform: Platform | 'all' = 'all', accountId?: number) {
    starting.value = true
    try {
      const result = await api<SyncStatus>(accountId === undefined ? '/sync' : '/accounts/' + accountId + '/sync', {
        method: 'POST',
        body: accountId === undefined ? { platform } : undefined,
      })
      requestId++
      status.value = result
      error.value = ''
      schedule(1000)
    } catch (err) {
      trackConflict(err)
      throw err
    } finally {
      starting.value = false
    }
  }

  return { status, error, running, busy, startPolling, stopPolling, refresh, trackConflict, trigger }
})

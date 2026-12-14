import { t } from '../i18n'
import { defineStore } from 'pinia'
import { computed, ref, watchEffect } from 'vue'

const modes = ['system', 'light', 'dark'] as const
type Theme = typeof modes[number]

export const useTheme = defineStore('theme', () => {
  const media = matchMedia('(prefers-color-scheme: dark)')
  const saved = localStorage.getItem('tracker.theme')
  const mode = ref<Theme>(modes.find(value => value === saved) ?? 'system')
  const systemDark = ref(media.matches)
  const dark = computed(() => mode.value === 'dark' || (mode.value === 'system' && systemDark.value))
  const label = computed(() => t('common.' + mode.value))
  media.addEventListener('change', event => { systemDark.value = event.matches })

  watchEffect(() => {
    document.documentElement.classList.toggle('dark', dark.value)
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark.value ? '#000000' : '#F5F5F7')
    localStorage.setItem('tracker.theme', mode.value)
  })

  function cycle() {
    mode.value = modes[(modes.indexOf(mode.value) + 1) % modes.length]
  }

  return { mode, dark, label, cycle }
})

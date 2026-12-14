import { defineStore } from 'pinia'
import { onScopeDispose, ref, watchEffect } from 'vue'
import { i18n, t } from '../i18n'

export const languages = ['system', 'zh-CN', 'en'] as const
export type LocaleMode = typeof languages[number]

function browserLanguage(): 'zh-CN' | 'en' {
  return /^zh(?:-|$)/i.test(navigator.language) ? 'zh-CN' : 'en'
}

export const useLocale = defineStore('locale', () => {
  const saved = localStorage.getItem('tracker.locale')
  const mode = ref<LocaleMode>(languages.find(item => item === saved) ?? 'system')
  const system = ref(browserLanguage())
  function update() { system.value = browserLanguage() }

  window.addEventListener('languagechange', update)
  onScopeDispose(() => window.removeEventListener('languagechange', update))
  watchEffect(() => {
    const language = mode.value === 'system' ? system.value : mode.value
    i18n.global.locale.value = language
    document.documentElement.lang = language
    document.title = t('common.title')
    localStorage.setItem('tracker.locale', mode.value)
  }, { flush: 'sync' })
  return { mode }
})

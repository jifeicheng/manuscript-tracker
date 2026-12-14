<script setup lang="ts">
import { Check, Globe } from 'lucide-vue-next'
import { onMounted, onUnmounted, ref, useId } from 'vue'
import { t } from '../i18n'
import { languages, useLocale, type LocaleMode } from '../stores/locale'

const locale = useLocale()
const id = useId()
const open = ref(false)
const container = ref<HTMLElement>()
const trigger = ref<HTMLButtonElement>()

function close() {
  open.value = false
  trigger.value?.focus()
}
function select(value: LocaleMode) {
  locale.mode = value
  close()
}
function outside(event: Event) {
  if (!container.value?.contains(event.target as Node)) open.value = false
}
onMounted(() => {
  document.addEventListener('pointerdown', outside)
  document.addEventListener('focusin', outside)
})
onUnmounted(() => {
  document.removeEventListener('pointerdown', outside)
  document.removeEventListener('focusin', outside)
})
</script>

<template>
  <div ref="container" class="language" @keydown.esc="close">
    <button ref="trigger" class="btn btn-icon" type="button" :aria-expanded="open" :aria-controls="id"
      :title="t('common.language')" :aria-label="t('common.language')" @click="open = !open">
      <Globe :size="18" />
    </button>
    <Transition name="toast">
      <div v-show="open" :id="id" class="language-menu glass" role="group" :aria-label="t('common.language')">
        <button v-for="value in languages" :key="value" type="button" :aria-pressed="locale.mode === value"
          :lang="value === 'system' ? undefined : value" @click="select(value)">
          {{ value === 'system' ? t('common.system') : value === 'en' ? 'English' : '简体中文' }}
          <Check v-if="locale.mode === value" :size="16" />
        </button>
      </div>
    </Transition>
  </div>
</template>

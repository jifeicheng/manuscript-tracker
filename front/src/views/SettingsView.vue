<script setup lang="ts">
import { t } from '../i18n'
import { onMounted, reactive, ref } from 'vue'
import { api, errorText } from '../api'
import IntervalInput from '../components/IntervalInput.vue'
import { useToast } from '../stores/toast'
import { useAuth } from '../stores/auth'
import type { Session, Settings, User } from '../types'

const auth = useAuth()
const toast = useToast()
const settings = reactive<Settings>({ default_interval_minutes: 120, account_discovery_interval_minutes: 360, proxy_url: '' })
const profile = reactive({ email: auth.user?.email || '' })
const passwords = reactive({ old_password: '', new_password: '', confirm: '' })
const loading = ref(true)
const ready = ref(false)
const feedback = reactive({
  settings: { busy: false, error: '' },
  profile: { busy: false, error: '' },
  password: { busy: false, error: '' },
})

async function load() {
  loading.value = true
  feedback.settings.error = ''
  try {
    Object.assign(settings, await api<Settings>('/settings'))
    ready.value = true
  } catch (err) { feedback.settings.error = errorText(err) }
  finally { loading.value = false }
}

async function save(kind: keyof typeof feedback) {
  const result = feedback[kind]
  result.busy = true
  result.error = ''
  try {
    if (kind === 'settings') {
      const { default_interval_minutes, account_discovery_interval_minutes, proxy_url } = settings
      await api<Settings>('/settings', {
        method: 'PUT', body: { default_interval_minutes, account_discovery_interval_minutes, proxy_url },
      })
      toast.show(t('settings.saved'))
    } else if (kind === 'profile') {
      auth.user = await api<User>('/auth/profile', { method: 'PUT', body: profile })
      profile.email = auth.user.email
      toast.show(t('settings.emailSaved'))
    } else {
      const { old_password, new_password, confirm } = passwords
      if (new_password !== confirm) throw new Error(t('settings.mismatch'))
      const session = await api<Session>('/auth/password', { method: 'PUT', body: { old_password, new_password } })
      auth.accept(session)
      Object.assign(passwords, { old_password: '', new_password: '', confirm: '' })
      toast.show(t('settings.passwordSaved'))
    }
  } catch (err) { result.error = errorText(err) }
  finally { result.busy = false }
}
onMounted(load)
</script>

<template>
  <div class="page-heading">
    <h1 class="page-title">{{ t('common.settings') }}</h1>
  </div>
  <div class="settings-grid">
    <section class="settings-section">
      <h2 class="section-caption">{{ t('settings.network') }}</h2>
      <p v-if="loading" class="muted mt-4">{{ t('settings.loading') }}</p>
      <p v-if="feedback.settings.error" class="notice danger mt-4" role="alert">
        {{ feedback.settings.error }}<button v-if="!ready" class="btn btn-small" type="button" @click="load">{{ t('common.retry') }}</button>
      </p>
      <form v-if="ready" class="panel grouped-form" @submit.prevent="save('settings')">
        <IntervalInput v-model="settings.default_interval_minutes" :label="t('settings.interval')" />
        <IntervalInput v-model="settings.account_discovery_interval_minutes" :label="t('settings.discovery')" :minimum="30" :presets="[60, 120, 360, 720, 1440]" />
        <label class="field"><span>{{ t('settings.proxy') }}</span><input v-model="settings.proxy_url" placeholder="socks5h://127.0.0.1:1080" />
          <small class="muted">{{ t('settings.hint') }}</small>
        </label>
        <div><button class="btn btn-primary" type="submit" :disabled="feedback.settings.busy">{{ t('settings.save') }}</button></div>
      </form>
    </section>
    <div class="space-y-5">
      <section class="settings-section">
        <h2 class="section-caption">{{ t('settings.admin') }}</h2>
        <form class="panel grouped-form" @submit.prevent="save('profile')">
          <label class="field"><span>{{ t('settings.recipient') }}</span><input v-model="profile.email" type="email" autocomplete="email" required /></label>
          <p v-if="feedback.profile.error" class="notice danger" role="alert">{{ feedback.profile.error }}</p>
          <div><button class="btn" type="submit" :disabled="feedback.profile.busy">{{ t('settings.update') }}</button></div>
        </form>
      </section>
      <section class="settings-section">
        <h2 class="section-caption">{{ t('settings.change') }}</h2>
        <form class="panel grouped-form" @submit.prevent="save('password')">
          <label class="field"><span>{{ t('settings.current') }}</span><input v-model="passwords.old_password" type="password" autocomplete="current-password" required /></label>
          <label class="field"><span>{{ t('settings.new') }}</span><input v-model="passwords.new_password" type="password" autocomplete="new-password" minlength="8" required /></label>
          <label class="field"><span>{{ t('settings.confirm') }}</span><input v-model="passwords.confirm" type="password" autocomplete="new-password" minlength="8" required /></label>
          <p v-if="feedback.password.error" class="notice danger" role="alert">{{ feedback.password.error }}</p>
          <div><button class="btn" type="submit" :disabled="feedback.password.busy">{{ t('settings.submit') }}</button></div>
        </form>
      </section>
    </div>
  </div>
</template>

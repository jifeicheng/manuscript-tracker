<script setup lang="ts">
import { t } from '../i18n'
import LanguageSwitcher from '../components/LanguageSwitcher.vue'
import { BookOpen } from 'lucide-vue-next'
import { onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api, errorText } from '../api'
import { useAuth } from '../stores/auth'
import type { Session } from '../types'

const props = defineProps<{ setup: boolean }>()
const auth = useAuth()
const router = useRouter()
const form = reactive({ username: '', email: '', password: '' })
const busy = ref(false)
const error = ref('')
const online = ref(true)

async function connect() {
  if (auth.initialized !== null) return
  busy.value = true
  try {
    await auth.setupStatus()
    online.value = true
    error.value = ''
    if (!auth.initialized) await router.replace('/setup')
  } catch (err) {
    online.value = false
    error.value = errorText(err)
  } finally {
    busy.value = false
  }
}

async function submit() {
  busy.value = true
  error.value = ''
  try {
    const { username, password, email } = form
    auth.accept(await api<Session>(props.setup ? '/setup' : '/auth/login', {
      method: 'POST', body: props.setup ? { username, password, email } : { username, password }, public: true,
    }))
    await router.replace('/')
  } catch (err) {
    error.value = errorText(err)
    if (props.setup) {
      try { await auth.setupStatus() } catch { return }
      if (auth.initialized) await router.replace('/login')
    }
  } finally {
    busy.value = false
  }
}

watch(() => props.setup, () => { form.password = ''; error.value = '' })
onMounted(connect)
</script>

<template>
  <main class="auth-background">
    <LanguageSwitcher class="auth-language" />
    <section class="auth-card">
      <div class="auth-mark" :aria-label="t('common.brand')"><BookOpen :size="28" :stroke-width="1.55" /></div>
      <h1 class="page-title">{{ setup ? t('auth.setup') : t('auth.login') }}</h1>
      <p class="muted mt-2">{{ setup ? t('auth.setupHint') : t('auth.loginHint') }}</p>
      <div v-if="error" class="notice danger mt-5" role="alert">{{ error }}</div>
      <form v-if="online" class="form-stack mt-7" @submit.prevent="submit">
        <label class="field"><span>{{ t('auth.user') }}</span><input v-model="form.username" autocomplete="username" required maxlength="64" /></label>
        <label v-if="setup" class="field"><span>{{ t('auth.email') }}</span><input v-model="form.email" type="email" autocomplete="email" required /></label>
        <label class="field"><span>{{ t('auth.password') }}</span><input v-model="form.password" type="password" :minlength="setup ? 8 : undefined"
          :autocomplete="setup ? 'new-password' : 'current-password'" required />
          <small v-if="setup" class="muted">{{ t('auth.min') }}</small>
        </label>
        <button type="submit" class="btn btn-primary mt-1 w-full" :disabled="busy">
          {{ busy ? t('common.busy') : setup ? t('auth.create') : t('auth.submit') }}
        </button>
      </form>
      <button v-else class="btn mt-5" type="button" :disabled="busy" @click="connect">{{ t('auth.retry') }}</button>
    </section>
  </main>
</template>

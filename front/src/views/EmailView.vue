<script setup lang="ts">
import { i18n, t } from '../i18n'
import { ChevronDown, Send } from 'lucide-vue-next'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, errorText } from '../api'
import { dateLabel, platformName } from '../format'
import AppleSwitch from '../components/AppleSwitch.vue'
import { useToast } from '../stores/toast'
import { useAuth } from '../stores/auth'
import type { MailResult, NotificationLog, SmtpConfig } from '../types'

const defaultSender = i18n.global.messages.value['zh-CN'].mail.senderDefault
const auth = useAuth()
const toast = useToast()
const providers = computed(() => ({
  netease: { label: t('mail.netease'), host: 'smtp.163.com', ssl: true, port: 465, info: t('mail.neteaseHint') },
  qq: { label: t('mail.qq'), host: 'smtp.qq.com', ssl: true, port: 465, info: t('mail.qqHint') },
  Gmail: { label: 'Gmail', host: 'smtp.gmail.com', ssl: false, port: 587, info: t('mail.gmailHint') },
  Outlook: { label: 'Outlook', host: 'smtp-mail.outlook.com', ssl: false, port: 587, info: t('mail.outlookHint') },
}))
type Provider = keyof typeof providers.value
const chosen = ref<Provider | null>(null)
const saved = ref<SmtpConfig | null>(null)
const form = reactive({ smtp_host: '', smtp_port: 465, smtp_user: '', smtp_pass: '', smtp_ssl: true,
  sender_name: '', notification_language: 'zh-CN' as SmtpConfig['notification_language'], default_recipients: '', is_enabled: false })
const recipient = ref(auth.user?.email ?? '')
const loading = ref(true)
const logs = ref<NotificationLog[]>([])
const logError = ref('')
const logOpen = ref<number | null>(null)
const saveError = ref('')
const testError = ref('')
const saving = ref(false)
const testing = ref(false)

function setForm(config: SmtpConfig) {
  saved.value = config
  const { has_password: _hasPassword, updated_at: _updatedAt, ...values } = config as SmtpConfig & { updated_at?: string }
  Object.assign(form, values, { smtp_pass: '' })
  if (values.sender_name === defaultSender) form.sender_name = ''
}

function fill(provider: Provider) {
  chosen.value = provider
  const selected = providers.value[provider]
  Object.assign(form, { smtp_host: selected.host, smtp_port: selected.port, smtp_ssl: selected.ssl })
}

function encryptionChange(event: Event) {
  form.smtp_ssl = (event.target as HTMLSelectElement).value === 'ssl'
  form.smtp_port = form.smtp_ssl ? 465 : 587
}

async function loadConfig() {
  loading.value = true
  saveError.value = ''
  try { setForm(await api<SmtpConfig>('/smtp')) } catch (err) { saveError.value = errorText(err) }
  finally { loading.value = false }
}

async function loadLogs() {
  try {
    logs.value = await api<NotificationLog[]>('/notification-logs')
    logError.value = ''
  } catch (err) { logError.value = errorText(err) }
}

async function save() {
  saving.value = true
  saveError.value = ''
  try {
    setForm(await api<SmtpConfig>('/smtp', { method: 'PUT', body: { ...form, sender_name: form.sender_name || defaultSender } }))
    toast.show(t('mail.saved'))
  } catch (err) { saveError.value = errorText(err) }
  finally { saving.value = false }
}

async function sendTest() {
  testing.value = true
  testError.value = ''
  try {
    const result = await api<MailResult>('/smtp/test', { method: 'POST', body: { recipient: recipient.value } })
    if (result.success) toast.show(result.message)
    else testError.value = result.message
  } catch (err) { testError.value = errorText(err) }
  finally {
    testing.value = false
    await loadLogs()
  }
}

onMounted(() => Promise.all([loadConfig(), loadLogs()]))
watch(i18n.global.locale, () => loadLogs())
</script>

<template>
  <div class="page-heading">
    <h1 class="page-title">{{ t('common.email') }}</h1>
    <span v-if="saved" :class="['badge', saved.is_enabled ? 'success' : 'neutral']">{{ saved.is_enabled ? t('mail.enabled') : t('mail.disabled') }}</span>
  </div>

  <div class="settings-grid">
    <section class="settings-section">
      <h2 class="section-caption">{{ t('mail.config') }}</h2>
      <p v-if="loading" class="panel content-panel muted" role="status">{{ t('mail.loading') }}</p>
      <p v-if="saveError" class="notice danger mb-3" role="alert">
        {{ saveError }}<button v-if="!saved" class="btn btn-small" type="button" @click="loadConfig">{{ t('common.retry') }}</button>
      </p>
      <form v-if="saved" class="panel grouped-form" @submit.prevent="save">
        <div class="field">
          <span>{{ t('mail.presets') }}</span>
          <div class="flex flex-wrap gap-2">
            <button v-for="(_, provider) in providers" :key="provider" type="button" :aria-pressed="chosen === provider"
              :class="['chip', { 'chip-active': chosen === provider }]" @click="fill(provider)">{{ providers[provider].label }}</button>
          </div>
          <small v-if="chosen" class="muted">{{ providers[chosen].info }}</small>
        </div>
        <label class="field"><span>{{ t('mail.host') }}</span><input v-model="form.smtp_host" placeholder="smtp.example.com" :required="form.is_enabled" /></label>
        <label class="field"><span>{{ t('mail.port') }}</span><input v-model.number="form.smtp_port" type="number" min="1" max="65535" required /></label>
        <label class="field"><span>{{ t('mail.email') }}</span><input v-model="form.smtp_user" type="email" autocomplete="username" :required="form.is_enabled" /></label>
        <label class="field"><span>{{ t('mail.security') }}</span><select :value="form.smtp_ssl ? 'ssl' : 'starttls'" @change="encryptionChange">
          <option value="ssl">SSL / TLS</option><option value="starttls">STARTTLS</option>
        </select></label>
        <label class="field"><span>{{ t('mail.password') }}</span><input v-model="form.smtp_pass" type="password"
          autocomplete="new-password" :placeholder="saved.has_password ? t('mail.keep') : t('mail.hint')" /></label>
        <label class="field"><span>{{ t('mail.sender') }}</span><input v-model="form.sender_name" :placeholder="i18n.global.messages.value[form.notification_language].mail.senderDefault" maxlength="80" /></label>
        <label class="field"><span>{{ t('mail.recipients') }}</span><input v-model="form.default_recipients" :placeholder="t('common.addresses')" />
          <small class="muted">{{ t('mail.priority') }}</small>
        </label>
        <label class="field"><span>{{ t('mail.language') }}</span>
          <select v-model="form.notification_language">
            <option value="zh-CN">简体中文</option><option value="en">English</option>
          </select>
          <small class="muted">{{ t('mail.languageHint') }}</small>
        </label>
        <div class="switch-row"><span>{{ t('mail.enable') }}</span><AppleSwitch v-model="form.is_enabled" :label="t('mail.enable')" /></div>
        <div><button type="submit" class="btn btn-primary" :disabled="saving">{{ saving ? t('common.saving') : t('mail.save') }}</button></div>
      </form>
    </section>
    <section class="settings-section">
      <h2 class="section-caption">{{ t('mail.test') }}</h2>
      <form class="panel grouped-form" @submit.prevent="sendTest">
        <p class="muted text-sm">{{ t('mail.testHint') }}</p>
        <label class="field"><span>{{ t('mail.recipient') }}</span><input v-model="recipient" type="email" required /></label>
        <div><button type="submit" class="btn btn-primary" :disabled="testing || saving || !saved"><Send :size="15" />{{ testing ? t('mail.sending') : t('mail.send') }}</button></div>
        <p v-if="testError" class="notice danger" role="alert">{{ testError }}</p>
      </form>
    </section>
  </div>

  <section class="settings-section mt-6">
    <div class="section-caption-bar">
      <h2 class="section-caption">{{ t('mail.audit') }}</h2>
      <button type="button" class="btn btn-small" @click="loadLogs">{{ t('mail.refresh') }}</button>
    </div>
    <p v-if="logError" class="notice danger" role="alert">{{ logError }}</p>
    <p v-else-if="!logs.length" class="panel content-panel muted">{{ t('mail.empty') }}</p>
    <div v-else class="panel mail-table">
      <table class="data-table">
        <thead><tr><th>{{ t('mail.time') }}</th><th>{{ t('mail.subject') }}</th><th>{{ t('mail.to') }}</th><th>{{ t('mail.status') }}</th><th><span class="sr-only">{{ t('mail.expand') }}</span></th></tr></thead>
        <tbody>
          <template v-for="log in logs" :key="log.id">
            <tr class="click-row" @click="logOpen = logOpen === log.id ? null : log.id">
              <td class="mail-time">{{ dateLabel(log.sent_at) }}</td>
              <td class="mail-subject">{{ log.subject }}<small v-if="log.platform" class="muted block">{{ platformName[log.platform] }}</small></td>
              <td class="mail-recipient">{{ log.recipients || '—' }}</td>
              <td class="mail-result"><span :class="['badge', log.status === 'SUCCESS' ? 'success' : 'danger']">{{ log.status === 'SUCCESS' ? t('mail.success') : t('mail.fail') }}</span></td>
              <td class="mail-expand"><button class="btn btn-icon" type="button" :aria-label="t('mail.details') + ' ' + log.subject"
                :aria-expanded="logOpen === log.id" @click.stop="logOpen = logOpen === log.id ? null : log.id">
                <ChevronDown :size="16" :class="{ 'rotate-180': logOpen === log.id }" /></button></td>
            </tr>
            <tr class="mail-detail-row"><td colspan="5">
              <div class="reveal" :class="{ expanded: logOpen === log.id }" :inert="logOpen !== log.id">
                <div><div class="mail-detail">
                  <p class="font-semibold">{{ t('mail.summary') }}</p><p class="mt-1">{{ log.content_summary }}</p>
                  <p v-if="log.error_message" class="danger-text mt-2">{{ log.error_message }}</p>
                </div></div>
              </div>
            </td></tr>
          </template>
        </tbody>
      </table>
    </div>
  </section>
</template>

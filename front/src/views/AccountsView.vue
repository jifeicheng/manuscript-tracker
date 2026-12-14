<script setup lang="ts">
import { i18n, t } from '../i18n'
import { KeyRound, Pencil, RefreshCw, Trash2, UserPlus, UsersRound } from 'lucide-vue-next'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, errorText } from '../api'
import Modal from '../components/Modal.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import { useToast } from '../stores/toast'
import { dateLabel } from '../format'
import { useSync } from '../stores/sync'
import type { Account, SpringerAuthMethod } from '../types'

const sync = useSync()
const toast = useToast()
const accounts = ref<Account[]>([])
const loading = ref(true)
const error = ref('')
const showForm = ref(false)
const editing = ref<Account | null>(null)
const pendingDelete = ref<Account | null>(null)
const formError = ref('')
const saving = ref(false)
const deleting = ref(false)
const refreshing = ref<number | null>(null)
const authMethod = ref<Exclude<SpringerAuthMethod, 'orcid'>>('password')
const loginOptions = computed(() => [{ id: 'password', label: t('accounts.passwordLogin') }, { id: 'orcid_http', label: t('accounts.orcid') }] as const)

function changeMethod(value: typeof authMethod.value) {
  authMethod.value = value
  form.password = form.orcid_username = formError.value = ''
}

const form = reactive({ alias: '', email: '', password: '', orcid_username: '', proxy_url: '', notify_emails: '' })

function badge(row: Account) {
  if (row.status === 'AUTH_FAILED') return { tone: 'danger', label: t('accounts.failed') }
  if (row.status === 'ERROR') return { tone: 'warning', label: t('accounts.error') }
  if (!row.last_sync_at) return { tone: 'neutral', label: t('accounts.pending') }
  return { tone: 'success', label: t('accounts.healthy') }
}

function displayProxy(value: string) {
  if (!value) return t('accounts.default')
  try {
    const url = new URL(value)
    return url.protocol + '//' + url.host
  } catch { return t('accounts.invalid') }
}

async function load() {
  try {
    accounts.value = await api<Account[]>('/accounts')
  } catch (err) { error.value = errorText(err) }
  finally { loading.value = false }
}

function edit(row?: Account) {
  editing.value = row ?? null
  const method = row ? row.auth_method : 'password'
  authMethod.value = method === 'orcid' ? 'orcid_http' : method
  formError.value = ''
  Object.assign(form, { alias: row?.alias ?? '', email: row?.email ?? '', password: '', orcid_username: '',
    proxy_url: row?.proxy_url ?? '', notify_emails: row?.notify_emails ?? '' })
  showForm.value = true
}

async function save() {
  saving.value = true
  formError.value = ''
  error.value = ''
  try {
    const { alias, email, proxy_url, notify_emails } = form
    const login = authMethod.value === 'orcid_http' ? { orcid_username: form.orcid_username } : {}
    await api<Account>(editing.value ? '/accounts/' + editing.value.id : '/accounts', {
      method: editing.value ? 'PUT' : 'POST',
      body: { alias, email, proxy_url, notify_emails, auth_method: authMethod.value, password: form.password, ...login },
    })
    showForm.value = false
    form.password = ''
    toast.show(t('accounts.saved'))
    await load()
  } catch (err) {
    sync.trackConflict(err)
    formError.value = errorText(err)
  } finally { saving.value = false }
}

const authLabels = computed<Record<SpringerAuthMethod, string>>(() => ({
  password: t('accounts.passwordLogin'),
  orcid: t('accounts.missing'),
  orcid_http: t('accounts.orcid'),
}))

async function refresh(row: Account) {
  if (row.auth_method === 'orcid') {
    edit(row)
    return
  }
  refreshing.value = row.id
  error.value = ''
  try {
    await api<Account>('/accounts/' + row.id + '/refresh-session', { method: 'POST' })
    toast.show(t('accounts.refreshed'))
  } catch (err) {
    sync.trackConflict(err)
    error.value = errorText(err)
  } finally {
    await load()
    refreshing.value = null
  }
}

async function trigger(row?: Account) {
  error.value = ''
  try { await sync.trigger('springer', row?.id) } catch (err) { error.value = errorText(err) }
}

async function remove() {
  if (!pendingDelete.value) return
  deleting.value = true
  formError.value = ''
  error.value = ''
  try {
    await api('/accounts/' + pendingDelete.value.id, { method: 'DELETE' })
    pendingDelete.value = null
    toast.show(t('accounts.deleted'))
    await load()
  } catch (err) { formError.value = errorText(err) }
  finally { deleting.value = false }
}

watch(() => sync.status, (value, before) => {
  if (value && !['idle', 'running'].includes(value.state) &&
      (value.run_id !== before?.run_id || before.state === 'running')) void load()
})
onMounted(load)
watch(i18n.global.locale, () => load())
</script>

<template>
  <div class="page-heading">
    <h1 class="page-title">{{ t('common.accounts') }}</h1>
    <div class="flex flex-wrap gap-2">
      <button type="button" class="btn" :disabled="sync.busy || refreshing !== null || !accounts.length" @click="trigger()">
        <RefreshCw :size="16" :class="{ spin: sync.running }" />{{ t('accounts.syncAll') }}
      </button>
      <button type="button" class="btn btn-primary" @click="edit()"><UserPlus :size="17" />{{ t('accounts.add') }}</button>
    </div>
  </div>
  <p v-if="error" class="notice danger my-4" role="alert">{{ error }}</p>
  <p v-if="loading" class="panel empty" role="status">{{ t('accounts.loading') }}</p>
  <div v-else-if="!accounts.length" class="panel empty">
    <span class="empty-icon"><UsersRound :size="24" /></span>
    <h2 class="mt-4 font-semibold">{{ t('accounts.none') }}</h2>
    <p class="muted mt-1.5">{{ t('accounts.hint') }}</p>
    <button type="button" class="btn btn-primary mt-5" @click="edit()"><UserPlus :size="16" />{{ t('accounts.connect') }}</button>
  </div>
  <div v-else class="items-grid">
    <article v-for="row in accounts" :key="row.id" class="panel content-panel">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0"><h2 class="section-title break-words">{{ row.alias }}</h2><p class="muted break-all text-sm">{{ row.email }}</p></div>
        <span :class="['badge', badge(row).tone]">{{ badge(row).label }}</span>
      </div>
      <dl class="account-data mt-5">
        <div><dt>{{ t('accounts.method') }}</dt><dd>{{ authLabels[row.auth_method] }}</dd></div>
        <div><dt>{{ t('accounts.proxy') }}</dt><dd>{{ displayProxy(row.proxy_url) }}</dd></div>
        <div><dt>{{ t('accounts.recipients') }}</dt><dd>{{ row.notify_emails || t('accounts.global') }}</dd></div>
        <div><dt>{{ t('accounts.last') }}</dt><dd>{{ dateLabel(row.last_sync_at, t('accounts.never')) }}</dd></div>
        <div><dt>{{ t('accounts.discovery') }}</dt><dd>{{ dateLabel(row.last_discovery_at, t('accounts.notScanned')) }}</dd></div>
      </dl>
      <p v-if="row.last_error" class="notice warning mt-4 break-words" role="status">{{ row.last_error }}</p>
      <div class="card-actions">
        <button type="button" class="btn btn-small" :disabled="sync.busy || refreshing !== null" @click="trigger(row)"><RefreshCw :size="14" />{{ t('accounts.sync') }}</button>
        <button type="button" class="btn btn-small btn-quiet" :disabled="sync.busy || refreshing !== null" @click="refresh(row)">
          <KeyRound :size="14" />{{ refreshing === row.id ? t('accounts.refreshing') : row.auth_method === 'orcid' ? t('accounts.credentials') : t('accounts.refresh') }}
        </button>
        <button type="button" class="btn btn-small btn-quiet" @click="edit(row)"><Pencil :size="14" />{{ t('accounts.edit') }}</button>
        <button type="button" class="btn btn-small btn-quiet danger-text ml-auto" @click="pendingDelete = row; formError = ''"><Trash2 :size="14" />{{ t('accounts.remove') }}</button>
      </div>
    </article>
  </div>

  <Modal :open="showForm" :busy="saving" :title="editing ? t('accounts.change') : t('accounts.add')" @close="showForm = false">
    <form class="form-stack mt-5" @submit.prevent="save">
      <label class="field"><span>{{ t('accounts.alias') }}</span><input v-model="form.alias" maxlength="100" required /></label>
      <label class="field"><span>{{ t('accounts.email') }}</span><input v-model="form.email" type="email" required /></label>
      <label v-if="editing && editing.email !== form.email.trim().toLowerCase()" class="notice warning">
        {{ t('accounts.warning') }}
      </label>
      <div class="field"><span>{{ t('accounts.method') }}</span>
        <SegmentedControl :model-value="authMethod" :options="loginOptions" :label="t('accounts.method')" @update:model-value="changeMethod" />
      </div>
      <label v-if="authMethod === 'password'" class="field"><span>{{ t('accounts.password') }}</span>
        <input v-model="form.password" type="password" autocomplete="new-password"
          :required="editing?.auth_method !== 'password'" :placeholder="editing?.auth_method === 'password' ? t('accounts.keep') : ''" />
      </label>
      <template v-else-if="authMethod === 'orcid_http'">
        <label class="field"><span>{{ t('accounts.id') }}</span>
          <input v-model="form.orcid_username" autocomplete="off" :required="editing?.auth_method !== 'orcid_http'"
            :placeholder="editing?.auth_method === 'orcid_http' ? t('accounts.keepId') : t('accounts.idHint')" />
        </label>
        <label class="field"><span>{{ t('accounts.secret') }}</span>
          <input v-model="form.password" type="password" autocomplete="new-password"
            :required="editing?.auth_method !== 'orcid_http'" :placeholder="editing?.auth_method === 'orcid_http' ? t('accounts.keep') : ''" />
        </label>
        <div class="notice">
          <div>
            <p><strong>{{ t('accounts.before') }}</strong></p>
            <ol class="mt-2 list-decimal space-y-1 pl-5">
              <li>{{ t('accounts.open') }} <a class="accent-text underline" href="https://submission.springernature.com/your-submissions"
                target="_blank" rel="noopener noreferrer">{{ t('accounts.link') }}</a>{{ t('accounts.select') }}</li>
              <li>{{ t('accounts.allow') }}</li>
              <li>{{ t('accounts.return') }}</li>
            </ol>
            <p class="mt-2">{{ t('accounts.renew') }}</p>
          </div>
        </div>
      </template>
      <label class="field"><span>{{ t('accounts.customProxy') }}</span><input v-model="form.proxy_url" :placeholder="t('accounts.proxyHint')" /></label>
      <label class="field"><span>{{ t('accounts.customEmail') }}</span><input v-model="form.notify_emails" :placeholder="t('common.addresses')" /></label>
      <p v-if="formError" class="notice danger" role="alert">{{ formError }}</p>
      <div class="modal-actions">
        <button type="button" class="btn" :disabled="saving" @click="showForm = false">{{ t('common.cancel') }}</button>
        <button type="submit" class="btn btn-primary" :disabled="saving || sync.busy || refreshing !== null">
          <RefreshCw v-if="saving" :size="16" class="spin" />{{ saving ? t('common.busy') : t('accounts.save') }}
        </button>
      </div>
    </form>
  </Modal>

  <Modal :open="pendingDelete !== null" :busy="deleting" :title="t('accounts.delete')" @close="pendingDelete = null">
    <p class="muted mt-4 break-words">{{ t('accounts.deleteHint', { name: pendingDelete?.alias }) }}</p>
    <p v-if="formError" class="notice danger mt-4" role="alert">{{ formError }}</p>
    <div class="modal-actions mt-6">
      <button class="btn" type="button" :disabled="deleting" @click="pendingDelete = null">{{ t('common.cancel') }}</button>
      <button class="btn btn-danger" type="button" :disabled="deleting" @click="remove">{{ t('common.confirm') }}</button>
    </div>
  </Modal>
</template>

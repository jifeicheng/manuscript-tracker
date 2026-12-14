<script setup lang="ts">
import { i18n, t } from '../i18n'
import { BookOpen, Grid2X2, List, Mail, Plus, RefreshCw, Search, X } from 'lucide-vue-next'
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { api, errorText } from '../api'
import IntervalInput from '../components/IntervalInput.vue'
import Modal from '../components/Modal.vue'
import SubmissionCard from '../components/SubmissionCard.vue'
import AppleSwitch from '../components/AppleSwitch.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import { useToast } from '../stores/toast'
import { dateLabel, relativeTimeLabel, statusTone } from '../format'
import { useSync } from '../stores/sync'
import type { Platform, Settings, SmtpConfig, Submission } from '../types'

const sync = useSync()
const toast = useToast()
const submissions = ref<Submission[]>([])
const smtpEnabled = ref<boolean | null>(null)
const defaultInterval = ref(120)
const platform = ref<Platform | 'all'>('all')
const monitoring = ref<'all' | 'active' | 'paused'>('all')
const query = ref('')
const search = ref<HTMLInputElement>()
const progressFilter = ref<'review' | 'accepted' | null>(null)
const sorting = ref<'active' | 'updated' | 'checked' | 'next'>('active')
const view = ref<'cards' | 'list'>(localStorage.getItem('tracker.submissionView') === 'list' ? 'list' : 'cards')
const now = ref(Date.now())
let clock: ReturnType<typeof setInterval> | undefined
const layouts = computed(() => [{ id: 'cards', label: t('overview.cards'), icon: Grid2X2 }, { id: 'list', label: t('overview.list'), icon: List }] as const)
const loading = ref(true)
const loadError = ref('')
const error = ref('')
const addOpen = ref(false)
const pendingDelete = ref<Submission | null>(null)
const adding = ref(false)
const deleting = ref(false)
const runningAction = ref<{ id: number; kind: 'check' | 'toggle' } | null>(null)
const formError = ref('')
const form = reactive({ uuid_input: '', title: '', notify_emails: '', interval_minutes: 120, check_immediately: true })
const extractedUuid = computed(() => form.uuid_input.match(/(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f])/i)?.[0].toLowerCase() ?? '')
const tabs = computed(() => [{ id: 'all', label: t('overview.all') }, { id: 'elsevier', label: 'Elsevier' }, { id: 'springer', label: 'Springer' }] as const)
const counts = computed(() => ({
  review: submissions.value.filter(row => statusTone(row) === 'warning').length,
  accepted: submissions.value.filter(row => statusTone(row) === 'success').length,
}))
const latest = computed(() => submissions.value.reduce<string | null>((max, row) =>
  row.last_checked_at && (!max || row.last_checked_at > max) ? row.last_checked_at : max, null))
const visible = computed(() => {
  const q = query.value.trim().toLowerCase()
  const filtered = submissions.value.filter(row => (platform.value === 'all' || row.platform === platform.value) &&
    (monitoring.value === 'all' || row.is_active === (monitoring.value === 'active')) &&
    (!progressFilter.value || statusTone(row) === (progressFilter.value === 'review' ? 'warning' : 'success')) &&
    (!q || [row.title, row.official_title, row.journal_title, row.official_journal_title, row.account_alias,
      row.submission_uuid, row.status_title, row.current_stage].some(field => field.toLowerCase().includes(q))))
  return filtered.sort((left, right) => {
    switch (sorting.value) {
      case 'updated': return right.updated_at.localeCompare(left.updated_at)
      case 'checked': return (right.last_checked_at ?? '').localeCompare(left.last_checked_at ?? '')
      case 'next': {
        const leftDue = left.is_active && left.next_check_at ? Date.parse(left.next_check_at) : Number.MAX_VALUE
        const rightDue = right.is_active && right.next_check_at ? Date.parse(right.next_check_at) : Number.MAX_VALUE
        return leftDue - rightDue
      }
      default: return Number(right.is_active) - Number(left.is_active)
    }
  })
})

function toggleProgress(filter: 'review' | 'accepted') {
  progressFilter.value = progressFilter.value === filter ? null : filter
}

function clearSearch() {
  query.value = ''
  search.value?.focus()
}

function updateSubmission(saved: Submission) {
  submissions.value = submissions.value.map(row => row.id === saved.id ? saved : row)
  void load()
}

watch(view, value => localStorage.setItem('tracker.submissionView', value))

let loadVersion = 0
async function load() {
  const version = ++loadVersion
  try {
    const rows = await api<Submission[]>('/submissions')
    if (version === loadVersion) {
      submissions.value = rows
      loadError.value = ''
    }
  } catch (err) {
    if (version === loadVersion) loadError.value = errorText(err)
  } finally {
    if (version === loadVersion) loading.value = false
  }
}

function openAdd() {
  Object.assign(form, { uuid_input: '', title: '', notify_emails: '', interval_minutes: defaultInterval.value, check_immediately: true })
  formError.value = ''
  addOpen.value = true
}

async function add() {
  adding.value = true
  formError.value = ''
  error.value = ''
  try {
    const saved = await api<Submission>('/submissions/elsevier', { method: 'POST', body: form })
    addOpen.value = false
    if (saved.last_error) error.value = t('overview.addedFailed') + saved.last_error
    else toast.show(t('overview.added'))
    await load()
  } catch (err) {
    sync.trackConflict(err)
    formError.value = errorText(err)
  } finally {
    adding.value = false
  }
}

async function run(submission: Submission, kind: 'check' | 'toggle') {
  runningAction.value = { id: submission.id, kind }
  error.value = ''
  try {
    const saved = await api<Submission>('/submissions/' + submission.id + '/' + kind, {
      method: kind === 'check' ? 'POST' : 'PATCH',
    })
    toast.show(kind === 'check' ? t('paper.checked') : saved.is_active ? t('overview.resumed') : t('overview.paused'))
  } catch (err) {
    sync.trackConflict(err)
    error.value = errorText(err)
  } finally {
    await load()
    runningAction.value = null
  }
}

async function remove() {
  if (!pendingDelete.value) return
  deleting.value = true
  formError.value = ''
  try {
    await api('/submissions/' + pendingDelete.value.id, { method: 'DELETE' })
    pendingDelete.value = null
    toast.show(t('overview.deleted'))
    await load()
  } catch (err) {
    formError.value = errorText(err)
  } finally {
    deleting.value = false
  }
}

async function trigger() {
  error.value = ''
  try { await sync.trigger() } catch (err) { error.value = errorText(err) }
}

async function copy(uuid: string) {
  error.value = ''
  try {
    await navigator.clipboard.writeText(uuid)
    toast.show(t('paper.copied'))
  } catch {
    error.value = t('overview.copyFail')
  }
}

watch(() => sync.status, (status, before) => {
  if (status && status.operation === 'sync' && !['running', 'idle'].includes(status.state) &&
      (status.run_id !== before?.run_id || before.state === 'running')) void load()
})

onMounted(async () => {
  clock = setInterval(() => { now.value = Date.now() }, 30000)
  await Promise.all([
    load(),
    api<SmtpConfig>('/smtp').then((config) => { smtpEnabled.value = config.is_enabled }).catch((err) => { error.value = errorText(err) }),
    api<Settings>('/settings').then((settings) => { defaultInterval.value = settings.default_interval_minutes }).catch((err) => { error.value = errorText(err) }),
  ])
})
onUnmounted(() => clearInterval(clock))
watch(i18n.global.locale, () => load())
</script>

<template>
  <div class="overview-head">
    <div class="page-heading">
      <h1 class="page-title">{{ t('common.overview') }}</h1>
      <div class="heading-actions">
        <button type="button" class="btn" :disabled="sync.busy || runningAction?.kind === 'check'" @click="trigger">
          <RefreshCw :size="15" :class="{ spin: sync.running }" />{{ t('overview.sync') }}
        </button>
        <button type="button" class="btn btn-primary" @click="openAdd"><Plus :size="17" />{{ t('overview.add') }}</button>
      </div>
    </div>
    <div class="overview-strip" :aria-label="t('overview.stats')">
      <span>{{ t('overview.all') }} <b>{{ submissions.length }}</b></span>
      <button type="button" :aria-pressed="progressFilter === 'review'" @click="toggleProgress('review')">{{ t('overview.review') }} <b>{{ counts.review }}</b></button>
      <button type="button" :aria-pressed="progressFilter === 'accepted'" @click="toggleProgress('accepted')">{{ t('overview.accepted') }} <b>{{ counts.accepted }}</b></button>
      <span :title="dateLabel(latest)">{{ t('overview.last') }} <b>{{ relativeTimeLabel(latest, t('paper.never'), now) }}</b></span>
    </div>
  </div>

  <div v-if="smtpEnabled === false" class="notice warning overview-notice">
    <Mail :size="17" aria-hidden="true" />
    <span>{{ t('overview.disabled') }}</span>
    <RouterLink class="notice-link ml-auto" to="/email">{{ t('overview.setup') }}</RouterLink>
  </div>

  <div v-if="loadError || error" class="notice danger mb-4" role="alert">
    <span>{{ loadError || error }}</span>
    <button v-if="loadError" class="btn btn-small ml-auto" type="button" @click="load">{{ t('common.retry') }}</button>
  </div>

  <section :aria-label="t('overview.submissions')">
    <div class="list-toolbar">
      <div class="toolbar-platform">
        <SegmentedControl v-model="platform" :options="tabs" :label="t('overview.platform')" />
        <span class="muted text-xs">{{ t('overview.count', visible.length) }}</span>
      </div>
      <div class="list-controls">
        <div class="search-field">
          <Search :size="16" aria-hidden="true" />
          <input ref="search" v-model="query" type="search" :aria-label="t('overview.search')" :placeholder="t('overview.hint')" @keydown.esc="clearSearch" />
          <button v-if="query" class="search-clear" type="button" :aria-label="t('overview.clear')" @click="clearSearch"><X :size="13" /></button>
        </div>
        <select v-model="monitoring" class="menu-select" :aria-label="t('overview.filter')">
          <option value="all">{{ t('overview.any') }}</option><option value="active">{{ t('overview.active') }}</option><option value="paused">{{ t('overview.inactive') }}</option>
        </select>
        <select v-model="sorting" class="menu-select" :aria-label="t('overview.order')">
          <option value="active">{{ t('overview.first') }}</option><option value="updated">{{ t('overview.updated') }}</option>
          <option value="checked">{{ t('overview.last') }}</option><option value="next">{{ t('overview.next') }}</option>
        </select>
        <SegmentedControl v-model="view" :options="layouts" :label="t('overview.view')" icons-only />
      </div>
    </div>

    <p v-if="loading" class="panel empty" role="status">{{ t('overview.loading') }}</p>
    <div v-else-if="!visible.length" class="panel empty">
      <span class="empty-icon"><BookOpen :size="25" :stroke-width="1.5" /></span>
      <h2 class="mt-3 font-semibold">{{ submissions.length ? t('overview.none') : t('overview.empty') }}</h2>
      <p v-if="submissions.length" class="muted mt-1">{{ t('overview.try') }}</p>
      <div v-else class="mt-5 flex flex-wrap justify-center gap-2">
        <button type="button" class="btn btn-small btn-primary" @click="openAdd"><Plus :size="16" />{{ t('overview.add') }}</button>
        <RouterLink class="btn btn-small" to="/accounts">{{ t('overview.manage') }}</RouterLink>
      </div>
    </div>
    <div v-else :class="view === 'cards' ? 'items-grid' : 'panel paper-list'">
      <SubmissionCard v-for="submission in visible" :key="submission.id" :submission="submission" :compact="view === 'list'" :now="now"
        :busy="runningAction !== null" :checking="runningAction?.id === submission.id && runningAction.kind === 'check'"
        :disabled="sync.busy" @check="run(submission, 'check')" @toggle="run(submission, 'toggle')" @saved="updateSubmission"
        @remove="pendingDelete = submission; formError = ''" @copy="copy(submission.submission_uuid)" />
    </div>
  </section>

  <Modal :open="addOpen" :busy="adding" :title="t('overview.add')" @close="addOpen = false">
    <form class="form-stack mt-5" @submit.prevent="add">
      <label class="field"><span>{{ t('overview.link') }}</span><input v-model="form.uuid_input" placeholder="https://track.authorhub.elsevier.com/?uuid=…" required />
        <small v-if="extractedUuid" class="success-text break-all">{{ t('overview.found') }} {{ extractedUuid }}</small>
        <small v-else-if="form.uuid_input.trim()" class="danger-text">{{ t('overview.invalid') }}</small>
      </label>
      <label class="field"><span>{{ t('overview.title') }}</span><input v-model="form.title" :placeholder="t('paper.titleHint')" /></label>
      <label class="field"><span>{{ t('overview.recipients') }}</span><input v-model="form.notify_emails" :placeholder="t('common.addresses')" /></label>
      <IntervalInput v-model="form.interval_minutes" :label="t('overview.interval')" />
      <div class="switch-row"><span>{{ t('overview.immediate') }}</span><AppleSwitch v-model="form.check_immediately" :label="t('overview.immediate')" /></div>
      <p v-if="formError" class="notice danger" role="alert">{{ formError }}</p>
      <div class="modal-actions"><button type="button" class="btn" :disabled="adding" @click="addOpen = false">{{ t('common.cancel') }}</button>
        <button type="submit" class="btn btn-primary" :disabled="adding || !extractedUuid">
          {{ adding ? t('overview.adding') : t('overview.submit') }}
        </button></div>
    </form>
  </Modal>

  <Modal :open="pendingDelete !== null" :busy="deleting" :title="t('overview.delete')" @close="pendingDelete = null">
    <p class="muted mt-4 break-words">{{ t('overview.warning', { name: pendingDelete?.title || pendingDelete?.submission_uuid }) }}</p>
    <p v-if="formError" class="notice danger mt-4" role="alert">{{ formError }}</p>
    <div class="modal-actions mt-6">
      <button class="btn" type="button" :disabled="deleting" @click="pendingDelete = null">{{ t('common.cancel') }}</button>
      <button class="btn btn-danger" type="button" :disabled="deleting" @click="remove">{{ t('common.confirm') }}</button>
    </div>
  </Modal>
</template>

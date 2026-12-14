<script setup lang="ts">
import { i18n, t } from '../i18n'
import { ChevronLeft, Copy, ExternalLink, Mail, RefreshCw } from 'lucide-vue-next'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { api, errorText } from '../api'
import AppleSwitch from '../components/AppleSwitch.vue'
import SegmentedControl from '../components/SegmentedControl.vue'
import { useToast } from '../stores/toast'
import IntervalInput from '../components/IntervalInput.vue'
import { dateLabel, intervalLabel, metrics, platformName, relativeTimeLabel, statusTone } from '../format'
import { useSync } from '../stores/sync'
import type { MailResult, Submission, SubmissionDetail } from '../types'

const props = defineProps<{ id: string }>()
const sync = useSync()
const toast = useToast()
const row = ref<SubmissionDetail | null>(null)
const endpoint = '/submissions/' + props.id
const loading = ref(true)
const error = ref('')
const action = ref<'check' | 'save' | 'mail' | ''>('')
const activeTab = ref<'history' | 'logs'>('history')
const tabs = computed(() => [
  { id: 'history', label: row.value?.platform === 'elsevier' ? t('detail.timeline') : t('detail.official') },
  { id: 'logs', label: t('detail.logs') },
] as const)
const form = reactive({ title: '', journal_title: '', notify_emails: '', interval_minutes: 120, is_active: true })

function updateForm(value: Submission) {
  Object.assign(form, { title: value.custom_title, journal_title: value.custom_journal_title,
    notify_emails: value.notify_emails, interval_minutes: value.interval_minutes, is_active: value.is_active })
}

async function load(resetForm = false) {
  try {
    row.value = await api<SubmissionDetail>(endpoint)
    if (resetForm) updateForm(row.value)
  } catch (err) {
    error.value = errorText(err)
  } finally {
    loading.value = false
  }
}

async function submit(kind: 'check' | 'save' | 'mail') {
  action.value = kind
  error.value = ''
  try {
    if (kind === 'save') {
      updateForm(await api<Submission>(endpoint, { method: 'PUT', body: form }))
      toast.show(t('detail.saved'))
    } else if (kind === 'mail') {
      const result = await api<MailResult>(endpoint + '/test-notify', { method: 'POST' })
      if (!result.success) throw new Error(result.message)
      toast.show(result.message)
    } else {
      await api(endpoint + '/check', { method: 'POST' })
      toast.show(t('paper.checked'))
    }
  } catch (err) {
    sync.trackConflict(err)
    error.value = errorText(err)
  } finally {
    if (kind !== 'mail') await load()
    action.value = ''
  }
}

async function copyUuid(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    toast.show(t('paper.copied'))
  } catch {
    error.value = t('detail.copyFail')
  }
}

function formattedJson(raw: string) {
  try { return JSON.stringify(JSON.parse(raw), null, 2) } catch { return raw }
}

onMounted(() => load(true))
watch(i18n.global.locale, () => load())
</script>

<template>
  <RouterLink to="/" class="back-link"><ChevronLeft :size="17" />{{ t('common.overview') }}</RouterLink>
  <p v-if="loading" class="panel empty mt-4" role="status">{{ t('detail.loading') }}</p>
  <div v-if="error" class="notice danger my-4" role="alert">{{ error }}</div>
  <template v-if="row">
    <section class="panel document-head mt-4">
      <div class="document-top">
        <span :class="['platform-name', row.platform]">{{ platformName[row.platform] }}</span>
        <span :class="['badge', statusTone(row)]"
          :lang="(row.status_title || row.current_stage) ? 'en' : undefined">{{ row.status_title || row.current_stage || t('paper.waiting') }}</span>
        <span v-if="!row.is_active" class="badge neutral">{{ t('paper.paused') }}</span>
      </div>
      <h1 class="page-title document-title">{{ row.title || t('paper.unknown') }}</h1>
      <div class="document-meta muted">
        <span>{{ row.journal_title || t('paper.journal') }}<template v-if="row.version"> · {{ row.version }}</template><template v-if="row.account_alias"> · {{ row.account_alias }}</template></span>
        <button class="uuid-button" type="button" :aria-label="t('paper.copy')" @click="copyUuid(row.submission_uuid)">
          <span>{{ row.submission_uuid }}</span><Copy :size="13" />
        </button>
      </div>
      <dl class="metrics large-metrics">
        <div v-for="metric in metrics(row)" :key="metric.label"><dd>{{ metric.value || '—' }}</dd><dt>{{ metric.label }}</dt></div>
      </dl>
      <dl class="document-stage">
        <div><dt class="muted text-xs">{{ t('detail.stage') }}</dt><dd lang="en">{{ row.current_stage || '—' }}</dd></div>
        <div v-if="row.platform === 'springer' || row.step_description"><dt class="muted text-xs">{{ t('detail.info') }}</dt><dd lang="en">{{ row.step_description || '—' }}</dd></div>
      </dl>
      <p class="muted mt-4 flex flex-wrap gap-x-4 gap-y-1 text-xs">
        <span>{{ intervalLabel(row.interval_minutes) }}</span>
        <span :title="dateLabel(row.last_checked_at)">{{ t('detail.last') }} {{ relativeTimeLabel(row.last_checked_at, t('paper.never')) }}</span>
        <span :title="dateLabel(row.next_check_at)">{{ t('overview.next') }} {{ row.is_active ? relativeTimeLabel(row.next_check_at, t('paper.scheduled')) : t('paper.paused') }}</span>
      </p>
      <p v-if="row.last_error" class="danger-text mt-3 break-words text-sm">{{ row.last_error }}</p>
      <div class="mt-5 flex flex-wrap gap-2">
        <button type="button" class="btn btn-primary" :disabled="!!action || sync.busy" @click="submit('check')">
          <RefreshCw :size="16" :class="{ spin: action === 'check' }" />{{ action === 'check' ? t('detail.checking') : t('paper.check') }}
        </button>
        <button type="button" class="btn" :disabled="!!action" @click="submit('mail')">
          <Mail :size="16" />{{ action === 'mail' ? t('common.sending') : t('detail.test') }}
        </button>
        <a v-if="row.detail_url" class="btn" :href="row.detail_url" target="_blank" rel="noopener noreferrer"><ExternalLink :size="16" />{{ t('detail.tracking') }}</a>
      </div>
    </section>
    <section class="settings-section mt-6">
      <h2 class="section-caption">{{ t('detail.config') }}</h2>
      <form class="panel grouped-form" @submit.prevent="submit('save')">
        <div class="form-stack">
          <label class="field"><span>{{ t('detail.title') }}</span><input v-model="form.title" :placeholder="row.official_title || t('paper.titleHint')" /></label>
          <label class="field"><span>{{ t('detail.journal') }}</span><input v-model="form.journal_title" :placeholder="row.official_journal_title || t('detail.journalHint')" /></label>
          <label class="field"><span>{{ t('detail.recipients') }}</span><input v-model="form.notify_emails" :placeholder="t('common.addresses')" /></label>
          <IntervalInput v-model="form.interval_minutes" :label="t('detail.interval')" />
        </div>
        <div class="switch-row"><span>{{ t('detail.enable') }}</span><AppleSwitch v-model="form.is_active" :label="t('detail.enable')" /></div>
        <div><button class="btn btn-primary" type="submit" :disabled="!!action">{{ action === 'save' ? t('common.saving') : t('detail.save') }}</button></div>
      </form>
    </section>
    <section class="panel content-panel mt-6">
      <SegmentedControl v-model="activeTab" :options="tabs" :label="t('detail.records')" />
      <template v-if="activeTab === 'history'">
        <h3 v-if="row.platform === 'elsevier'" class="mt-5 font-semibold">{{ t('detail.events') }}</h3>
        <p v-if="!row.histories.length" class="muted mt-5">{{ t('detail.empty') }}</p>
        <ol v-else class="timeline mt-6">
          <li v-for="event in row.histories" :key="event.id"><strong lang="en">{{ event.event_text }}</strong><span class="muted">{{ event.event_date || t('detail.undated') }}</span></li>
        </ol>
        <div v-if="row.platform === 'elsevier'" class="mt-6 border-t border-[var(--border)] pt-5">
          <h3 class="font-semibold">{{ t('detail.changes') }}</h3>
          <p class="muted mt-1 text-sm">{{ t('detail.hint') }}</p>
          <p v-if="!row.status_history.length" class="muted mt-4">{{ t('detail.noChanges') }}</p>
          <ol v-else class="timeline mt-5">
            <li v-for="entry in row.status_history" :key="entry.id">
              <strong lang="en">{{ entry.status_title }}</strong>
              <time :datetime="entry.detected_at" class="muted text-xs">{{ dateLabel(entry.detected_at) }}</time>
              <p v-if="entry.review_metrics" class="timeline-metrics">
                <span v-for="metric in metrics(entry.review_metrics)" :key="metric.label">{{ metric.label }} {{ metric.value || '—' }}</span>
              </p>
            </li>
          </ol>
        </div>
      </template>
      <template v-else>
        <p v-if="!row.check_logs.length" class="muted mt-5">{{ t('detail.noLogs') }}</p>
        <div v-else class="mt-5 space-y-2">
          <details v-for="log in row.check_logs" :key="log.id" :class="['log-item', { changed: log.is_changed }]">
            <summary>
              <span class="muted">{{ dateLabel(log.checked_at) }}</span>
              <span :class="['badge', !log.is_success ? 'danger' : log.is_changed ? 'violet' : 'neutral']">
                {{ !log.is_success ? t('detail.failed') : log.is_changed ? t('detail.changed') : t('detail.success') }}
              </span>
              <span class="break-words">{{ log.change_summary }}</span>
            </summary>
            <div class="log-body">
              <p v-if="log.error_message" class="danger-text mt-3">{{ log.error_message }}</p>
              <p class="muted mb-2 mt-3 text-xs">{{ t('detail.raw') }}</p>
              <pre class="code-block">{{ formattedJson(log.raw_json) }}</pre>
            </div>
          </details>
        </div>
      </template>
    </section>
  </template>
</template>

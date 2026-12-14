<script setup lang="ts">
import { t } from '../i18n'
import { ChevronRight, Copy, ExternalLink, RefreshCw, Trash2 } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import AppleSwitch from './AppleSwitch.vue'
import QuickIntervalPopover from './QuickIntervalPopover.vue'
import { dateLabel, metrics, platformName, relativeTimeLabel, statusTone } from '../format'
import type { Submission } from '../types'

const props = defineProps<{
  submission: Submission; busy: boolean; checking: boolean; disabled: boolean; compact: boolean; now: number
}>()
defineEmits<{ check: []; toggle: []; remove: []; copy: []; saved: [submission: Submission] }>()
const router = useRouter()

function openRow(event: MouseEvent) {
  if (!props.compact || (event.target instanceof Element && event.target.closest('a, button, [popover]')) ||
      window.getSelection()?.toString()) return
  void router.push({ name: 'submission', params: { id: props.submission.id } })
}
</script>

<template>
  <article :class="['submission-card', { 'submission-row': compact, panel: !compact, paused: !submission.is_active }]" @click="openRow">
    <div class="paper-platform">
      <span :class="['platform-name', submission.platform]">{{ platformName[submission.platform] }}</span>
      <span v-if="submission.account_alias" class="muted truncate" :title="submission.account_alias">{{ submission.account_alias }}</span>
    </div>
    <div class="paper-status">
      <span :class="['badge badge-status', statusTone(submission)]"
        :lang="(submission.status_title || submission.current_stage) ? 'en' : undefined">{{ submission.status_title || submission.current_stage || t('paper.waiting') }}</span>
      <span v-if="!submission.is_active" class="muted text-xs">{{ t('paper.paused') }}</span>
    </div>
    <div class="paper-main">
      <h3 class="paper-title"><RouterLink class="title-link" :to="{ name: 'submission', params: { id: submission.id } }">{{ submission.title || t('paper.unknown') }}</RouterLink></h3>
      <div class="paper-meta">
        <span>{{ submission.journal_title || t('paper.journal') }}<template v-if="submission.version"> · {{ submission.version }}</template></span>
        <button type="button" class="uuid-button" :aria-label="t('paper.copy')" :title="submission.submission_uuid" @click="$emit('copy')">
          <span>{{ submission.submission_uuid.slice(0, 8) }}</span><Copy :size="11" aria-hidden="true" />
        </button>
      </div>
    </div>
    <div class="paper-metrics">
      <dl v-if="!compact" class="metrics">
        <div v-for="metric in metrics(submission)" :key="metric.label"><dd>{{ metric.value || '—' }}</dd><dt>{{ metric.label }}</dt></div>
      </dl>
      <p v-else class="inline-metrics">
        <span>{{ t('paper.invite') }} <b>{{ submission.reviewers_invited || '—' }}</b></span>
        <span>{{ t('paper.accept') }} <b>{{ submission.reviewers_accepted || '—' }}</b></span>
        <span>{{ t('paper.report') }} <b>{{ submission.reports_received || '—' }}</b></span>
      </p>
    </div>
    <div class="paper-schedule">
      <QuickIntervalPopover :submission-id="submission.id" :interval="submission.interval_minutes" @saved="$emit('saved', $event)" />
      <div class="schedule-times">
        <span :title="dateLabel(submission.last_checked_at)">{{ t('paper.last') }} {{ relativeTimeLabel(submission.last_checked_at, t('paper.never'), now) }}</span>
        <span v-if="submission.is_active" :title="dateLabel(submission.next_check_at)">
          {{ t('paper.next') }} {{ relativeTimeLabel(submission.next_check_at, t('paper.scheduled'), now) }}
        </span>
      </div>
    </div>
    <div class="paper-actions">
      <AppleSwitch :model-value="submission.is_active" :label="submission.is_active ? t('paper.pause') : t('paper.resume')"
        :disabled="busy" @update:model-value="$emit('toggle')" />
      <button type="button" class="btn btn-icon" :disabled="busy || disabled" :aria-label="t('paper.check')" :title="t('paper.check')" @click="$emit('check')">
        <RefreshCw :size="16" :class="{ spin: checking }" />
      </button>
      <a v-if="submission.detail_url" class="btn btn-icon" :href="submission.detail_url" target="_blank"
        rel="noopener noreferrer" :aria-label="t('paper.open')" :title="t('paper.open')"><ExternalLink :size="15" /></a>
      <button v-if="submission.platform === 'elsevier'" type="button" class="btn btn-icon delete-button"
        :aria-label="t('paper.delete')" :title="t('paper.delete')" :disabled="busy" @click="$emit('remove')"><Trash2 :size="15" /></button>
      <RouterLink class="btn btn-icon" :to="{ name: 'submission', params: { id: submission.id } }" :aria-label="t('paper.details')" :title="t('paper.details')">
        <ChevronRight :size="17" />
      </RouterLink>
    </div>
    <p v-if="submission.last_error" class="paper-error danger-text" role="status">{{ submission.last_error }}</p>
  </article>
</template>

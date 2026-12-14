import { i18n, t } from './i18n'
import type { Platform, ReviewMetrics, Submission } from './types'

export const platformName: Record<Platform, string> = { elsevier: 'Elsevier', springer: 'Springer Nature' }

export const intervalPresets = [30, 60, 120, 360, 720, 1440]

export function intervalLabel(minutes: number) {
  return minutes % 60 === 0 ? t('time.hours', minutes / 60) : t('time.minutes', minutes)
}

export function dateLabel(value: string | null, fallback = '—') {
  return value ? new Date(value).toLocaleString(i18n.global.locale.value, {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }) : fallback
}

export function statusTone(submission: Submission) {
  const status = submission.status_title.toLowerCase()
  const stage = submission.current_stage.toLowerCase()
  if (/reject|declin|withdraw|拒稿|撤稿/.test(status) || /reject|withdraw/.test(stage)) return 'danger'
  if (/accept|production|publish|录用|出版/.test(status) || /^(accepted|publication|published|production)/.test(stage)) return 'success'
  if (/revis|修订|返修/.test(status) || /revis/.test(stage)) return 'violet'
  if (/required reviews completed/.test(status)) return 'neutral'
  if (/peer review|under review|同行评审|审稿中/.test(status) || /reviewer|reviewreport|peerreview|underreview/.test(stage)) return 'warning'
  return 'neutral'
}

export function metrics(review: ReviewMetrics) {
  return [
    { label: t('paper.invited'), value: review.reviewers_invited },
    { label: t('paper.accepted'), value: review.reviewers_accepted },
    { label: t('paper.reports'), value: review.reports_received },
  ]
}

export function relativeTimeLabel(value: string | null, fallback = '—', current = Date.now()) {
  if (!value) return fallback
  const seconds = (Date.parse(value) - current) / 1000
  if (!Number.isFinite(seconds)) return fallback
  if (Math.abs(seconds) < 60) return seconds > 0 ? t('time.soon') : t('time.now')
  const minutes = Math.floor(Math.abs(seconds) / 60)
  const hours = Math.floor(minutes / 60)
  if (seconds > 0 && hours && hours < 24 && minutes % 60) {
    return t('time.mixed', { hours, minutes: minutes % 60 })
  }
  const amount = hours >= 24 ? Math.floor(hours / 24) : hours || minutes
  return new Intl.RelativeTimeFormat(i18n.global.locale.value).format(
    seconds < 0 ? -amount : amount, hours >= 24 ? 'day' : hours ? 'hour' : 'minute',
  )
}

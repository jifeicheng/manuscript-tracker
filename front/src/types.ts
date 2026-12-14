export type Platform = 'elsevier' | 'springer'

export interface User {
  id: number
  username: string
  email: string
  created_at: string
}

export interface Session {
  token: string
  user: User
  message?: string
}

export interface ReviewMetrics {
  reviewers_invited: string
  reviewers_accepted: string
  reports_received: string
}

export interface Submission extends ReviewMetrics {
  id: number
  platform: Platform
  account_id: number | null
  account_alias: string
  submission_uuid: string
  title: string
  custom_title: string
  official_title: string
  journal_title: string
  custom_journal_title: string
  official_journal_title: string
  version: string
  journal_id: string
  status_title: string
  current_stage: string
  step_description: string
  detail_url: string
  notify_emails: string
  interval_minutes: number
  is_active: boolean
  last_checked_at: string | null
  next_check_at: string | null
  last_error: string
  created_at: string
  updated_at: string
}

export interface History {
  id: number
  event_text: string
  event_date: string
  detected_at: string
}

export interface CheckLog extends ReviewMetrics {
  id: number
  checked_at: string
  status_title: string
  is_changed: boolean
  change_summary: string
  is_success: boolean
  error_message: string
  raw_json: string
}

export interface StatusHistoryEntry {
  id: number
  status_title: string
  detected_at: string
  review_metrics?: ReviewMetrics
}

export interface SubmissionDetail extends Submission {
  histories: History[]
  status_history: StatusHistoryEntry[]
  check_logs: CheckLog[]
  raw_snapshot_json: string | null
}

export type SpringerAuthMethod = 'password' | 'orcid' | 'orcid_http'

export interface Account {
  id: number
  alias: string
  email: string
  proxy_url: string
  notify_emails: string
  status: 'ACTIVE' | 'AUTH_FAILED' | 'ERROR'
  auth_method: SpringerAuthMethod
  revision: number
  last_sync_at: string | null
  last_discovery_at: string | null
  last_error: string
}

export interface SmtpConfig {
  notification_language: 'zh-CN' | 'en'
  smtp_host: string
  smtp_port: number
  smtp_user: string
  smtp_ssl: boolean
  sender_name: string
  default_recipients: string
  is_enabled: boolean
  has_password: boolean
}

export interface NotificationLog {
  id: number
  submission_id: number | null
  platform: Platform | null
  recipients: string
  subject: string
  content_summary: string
  status: 'SUCCESS' | 'FAILED'
  error_message: string
  sent_at: string
}

export interface SyncStatus {
  run_id: number
  state: 'idle' | 'running' | 'succeeded' | 'partial' | 'failed'
  operation: 'sync' | 'login' | null
  started_at: string | null
  finished_at: string | null
  total_items: number
  completed_items: number
  checked: number
  updated: number
  error: string
  details: { submission_id: number | null; account_id: number | null; alias: string; checked: number; updated: number; error: string }[]
}

export interface Settings {
  default_interval_minutes: number
  account_discovery_interval_minutes: number
  proxy_url: string
}

export interface MailResult {
  success: boolean
  message: string
}


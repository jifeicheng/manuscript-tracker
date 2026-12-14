from sqlalchemy import (
    Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, text,
)
from sqlalchemy.orm import mapped_column as col

from .database import Base, now


class AdminUser(Base):
    __tablename__ = "admin_users"
    __table_args__ = (CheckConstraint("id = 1"),)
    id = col(Integer, primary_key=True)
    username = col(String(64), unique=True, nullable=False)
    email = col(String(254), nullable=False)
    password_hash = col(Text, nullable=False)
    jwt_secret = col(String(64), nullable=False)
    created_at = col(DateTime, default=now, nullable=False)
    updated_at = col(DateTime, default=now, onupdate=now, nullable=False)


ORCID_PASSWORD_PREFIX = "orcid-http:v1:"


class SpringerAccount(Base):
    __tablename__ = "springer_accounts"
    __table_args__ = (CheckConstraint("status IN ('ACTIVE', 'AUTH_FAILED', 'ERROR')"), {"sqlite_autoincrement": True})
    id = col(Integer, primary_key=True)
    alias = col(String(100), nullable=False)
    email = col(String(254), unique=True, nullable=False)
    encrypted_password = col(Text, nullable=False)
    session_cookies_json = col(Text, default="", nullable=False)
    proxy_url = col(Text, default="", nullable=False)
    notify_emails = col(Text, default="", nullable=False)
    status = col(String(16), default="ACTIVE", nullable=False)
    revision = col(Integer, default=1, nullable=False)
    last_sync_at = col(DateTime)
    last_discovery_at = col(DateTime)
    last_error = col(Text, default="", nullable=False)
    created_at = col(DateTime, default=now, nullable=False)
    updated_at = col(DateTime, default=now, onupdate=now, nullable=False)

    @property
    def auth_method(self):
        if (self.encrypted_password or "").startswith(ORCID_PASSWORD_PREFIX):
            return "orcid_http"
        # Accounts connected by the old import flow can still use a cached session.
        return "password" if self.encrypted_password else "orcid"


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        CheckConstraint("(platform = 'springer' AND account_id IS NOT NULL) OR "
                        "(platform = 'elsevier' AND account_id IS NULL)"),
        CheckConstraint("interval_minutes >= 10"),
        Index("uq_submissions_springer", "account_id", "submission_uuid", unique=True,
              sqlite_where=text("platform = 'springer'")),
        Index("uq_submissions_elsevier", "submission_uuid", unique=True,
              sqlite_where=text("platform = 'elsevier'")),
        Index("ix_submissions_due", "platform", "is_active", "next_check_at"),
        {"sqlite_autoincrement": True},
    )
    id = col(Integer, primary_key=True)
    platform = col(String(8), nullable=False)
    account_id = col(ForeignKey("springer_accounts.id", ondelete="CASCADE"), index=True)
    submission_uuid = col(String(64), nullable=False)
    title = col(Text, default="", nullable=False)
    journal_title = col(Text, default="", nullable=False)
    journal_id = col(String(64), default="", nullable=False)
    version = col(String(32), default="", nullable=False)
    status_title = col(Text, default="", nullable=False)
    current_stage = col(Text, default="", nullable=False)
    step_description = col(Text, default="", nullable=False)
    reviewers_invited = col(String(64), default="", nullable=False)
    reviewers_accepted = col(String(64), default="", nullable=False)
    reports_received = col(String(64), default="", nullable=False)
    detail_url = col(Text, default="", nullable=False)
    notify_emails = col(Text, default="", nullable=False)
    # Explicit user overrides survive subsequent official metadata updates.
    custom_title = col(Text, default="", nullable=False)
    custom_journal_title = col(Text, default="", nullable=False)
    interval_minutes = col(Integer, default=120, nullable=False)
    is_active = col(Boolean, default=True, nullable=False)
    next_check_at = col(DateTime, index=True)
    last_events_count = col(Integer, default=0, nullable=False)
    raw_snapshot_json = col(Text)
    last_error = col(Text, default="", nullable=False)
    last_checked_at = col(DateTime)
    created_at = col(DateTime, default=now, nullable=False)
    updated_at = col(DateTime, default=now, nullable=False)


class SubmissionHistory(Base):
    __tablename__ = "submission_histories"
    __table_args__ = (UniqueConstraint("submission_id", "event_fingerprint"),)
    id = col(Integer, primary_key=True)
    submission_id = col(ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    event_fingerprint = col(String(32), nullable=False)
    event_text = col(Text, nullable=False)
    event_date = col(String(64), default="", nullable=False)
    detected_at = col(DateTime, default=now, nullable=False)


class CheckLog(Base):
    __tablename__ = "check_logs"
    __table_args__ = (Index("ix_check_logs_submission_checked", "submission_id", "checked_at"),)
    id = col(Integer, primary_key=True)
    submission_id = col(ForeignKey("submissions.id", ondelete="CASCADE"), nullable=False)
    checked_at = col(DateTime, default=now, nullable=False)
    status_title = col(Text, default="", nullable=False)
    reviewers_invited = col(String(64), default="", nullable=False)
    reviewers_accepted = col(String(64), default="", nullable=False)
    reports_received = col(String(64), default="", nullable=False)
    is_changed = col(Boolean, default=False, nullable=False)
    change_summary = col(Text, default="", nullable=False)
    is_success = col(Boolean, default=True, nullable=False)
    error_message = col(Text, default="", nullable=False)
    raw_json = col(Text, default="{}", nullable=False)


class SmtpConfig(Base):
    __tablename__ = "smtp_config"
    __table_args__ = (CheckConstraint("id = 1"),)
    id = col(Integer, primary_key=True)
    smtp_host = col(String(253), default="", nullable=False)
    smtp_port = col(Integer, default=465, nullable=False)
    smtp_user = col(String(254), default="", nullable=False)
    encrypted_smtp_pass = col(Text, default="", nullable=False)
    smtp_ssl = col(Boolean, default=True, nullable=False)
    sender_name = col(String(80), default="学术稿件状态监控", nullable=False)
    default_recipients = col(Text, default="", nullable=False)
    is_enabled = col(Boolean, default=False, nullable=False)
    updated_at = col(DateTime, default=now, onupdate=now, nullable=False)


class NotificationLog(Base):
    __tablename__ = "notification_logs"
    __table_args__ = (CheckConstraint("status IN ('SUCCESS', 'FAILED')"),)
    id = col(Integer, primary_key=True)
    submission_id = col(ForeignKey("submissions.id", ondelete="SET NULL"), index=True)
    platform = col(String(8))
    recipients = col(Text, nullable=False)
    subject = col(Text, nullable=False)
    content_summary = col(Text, nullable=False)
    status = col(String(8), nullable=False)
    error_message = col(Text, default="", nullable=False)
    sent_at = col(DateTime, default=now, nullable=False)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key = col(String(64), primary_key=True)
    value = col(Text, nullable=False)

import ssl
from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

from app.models import AdminUser, CheckLog, NotificationLog, SmtpConfig, SpringerAccount, Submission, SubmissionHistory
from app.services.diff_engine import compare
from app.services.mailer import resolve_recipients
from app.services.sync_engine import Result


def test_diff_baseline_metadata_progress_and_atomic_audit(app, monkeypatch):
    db, engine = app.extensions["db"], app.extensions["sync"]
    with db.write() as s:
        row = Submission(platform="elsevier", submission_uuid="example")
        s.add(row)
    notifications = []

    def notify(submission_id, delta):
        with db.read() as s:
            assert s.get(Submission, submission_id).status_title == "In review"
            assert len(list(s.scalars(select(CheckLog)))) == 3
            assert len(list(s.scalars(select(SubmissionHistory)))) == 2
        notifications.append(delta)

    monkeypatch.setattr(engine.mailer, "notify", notify)
    baseline = {"status_title": "Submitted", "step_description": "Submission received.",
                "reviewers_invited": "more than 10", "reports_received": "0",
                "histories": [("Submission received", "01 May 2026")], "events_count": 1}
    engine.commit_snapshot(row.id, baseline, Result())
    with db.read() as s:
        old = s.get(Submission, row.id)
    engine.commit_snapshot(row.id, {"reviewers_invited": "", "raw": {"optional": None}}, Result())
    with db.read() as s:
        unchanged = s.get(Submission, row.id)
        assert unchanged.updated_at == old.updated_at and unchanged.last_checked_at >= old.last_checked_at
        assert unchanged.reviewers_invited == "more than 10"
        assert unchanged.raw_snapshot_json != old.raw_snapshot_json
    assert notifications == []
    next_snapshot = {"status_title": "In review", "current_stage": "ReviewerInvited", "reports_received": "1",
                     "histories": [("Reviewer invited", "02 May 2026")] * 2, "events_count": 2}
    engine.commit_snapshot(row.id, next_snapshot, Result())
    engine.commit_snapshot(row.id, next_snapshot, Result())
    assert len(notifications) == 1 and len(notifications[0].histories) == 1
    assert len(notifications[0].changes) == 3
    assert compare(unchanged, {"events_count": 3}, ()).progress_changed


def test_recipients_in_precedence_order():
    sub = Submission(notify_emails="A@example.com，a@example.com；B@example.com")
    acc = SpringerAccount(notify_emails="account@example.com")
    smtp = SmtpConfig(default_recipients="default@example.com")
    admin = AdminUser(email="admin@example.com")
    assert resolve_recipients(sub, acc, smtp, admin) == ["A@example.com", "B@example.com"]
    sub.notify_emails = ""
    assert resolve_recipients(sub, acc, smtp, admin) == ["account@example.com"]
    acc.notify_emails = ""
    assert resolve_recipients(sub, acc, smtp, admin) == ["default@example.com"]
    smtp.default_recipients = ""
    assert resolve_recipients(sub, acc, smtp, admin) == ["admin@example.com"]


@pytest.mark.parametrize("use_ssl", [True, False])
def test_smtp_tls_and_audit(app, auth, monkeypatch, use_ssl):
    ssl_cls, smtp_cls = MagicMock(), MagicMock()
    monkeypatch.setattr("app.services.mailer.smtplib.SMTP_SSL", ssl_cls)
    monkeypatch.setattr("app.services.mailer.smtplib.SMTP", smtp_cls)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    monkeypatch.setattr("app.services.mailer.ssl.create_default_context", lambda: context)
    selected = ssl_cls if use_ssl else smtp_cls
    server = selected.return_value.__enter__.return_value
    server.sendmail.return_value = {}
    client = app.test_client()
    port = 465 if use_ssl else 587
    response = client.put("/api/smtp", headers=auth, json={
        "smtp_host": "mail.example.com", "smtp_port": port, "smtp_user": "sender@example.com",
        "smtp_pass": "secret", "smtp_ssl": use_ssl, "is_enabled": False,
    })
    assert response.json["has_password"]
    assert client.post("/api/smtp/test", headers=auth, json={"recipient": "to@example.com"}).json["success"]
    assert selected.call_args.args == ("mail.example.com", port)
    assert selected.call_args.kwargs["timeout"] == 15
    tls_context = selected.call_args.kwargs["context"] if use_ssl else server.starttls.call_args.kwargs["context"]
    assert tls_context.get_ca_certs()
    assert tls_context.verify_mode == ssl.CERT_REQUIRED and tls_context.check_hostname
    server.login.assert_called_once_with("sender@example.com", "secret")
    assert server.starttls.called is (not use_ssl)
    assert server.ehlo.call_count == (0 if use_ssl else 2)
    assert server.sendmail.call_args.args[1] == ["to@example.com"]
    raw_message = server.sendmail.call_args.args[2]
    assert "\nDate: " in raw_message
    assert "\nMessage-ID: <" in raw_message
    server.sendmail.side_effect = OSError("private transport details")
    assert not client.post("/api/smtp/test", headers=auth, json={"recipient": "to@example.com"}).json["success"]
    logs = client.get("/api/notification-logs", headers=auth).json
    assert [log["status"] for log in logs] == ["FAILED", "SUCCESS"]
    assert "private transport details" not in logs[0]["error_message"]


def test_smtp_failure_keeps_snapshot_and_audits(app, auth, monkeypatch):
    def unreachable(*args, **kwargs):
        raise OSError("fixture no SMTP")
    monkeypatch.setattr("app.services.mailer.smtplib.SMTP_SSL", unreachable)
    db, engine = app.extensions["db"], app.extensions["sync"]
    with db.write() as s:
        config = s.get(SmtpConfig, 1)
        config.smtp_host, config.smtp_user, config.is_enabled = "smtp.example.com", "sender@example.com", True
        row = Submission(platform="elsevier", submission_uuid="example")
        s.add(row)
    engine.commit_snapshot(row.id, {"status_title": "Submitted"}, Result())
    engine.commit_snapshot(row.id, {"status_title": "In Review"}, Result())
    with db.read() as s:
        assert s.get(Submission, row.id).status_title == "In Review"
        assert s.scalar(select(NotificationLog)).status == "FAILED"

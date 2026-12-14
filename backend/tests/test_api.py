from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from app import create_app
from app.crawlers.elsevier import parse_elsevier_response
from app.database import now
from app.models import CheckLog, SmtpConfig, Submission, SubmissionHistory, SystemSetting

UUID = "00000000-0000-4000-8000-000000000001"


def test_setup_login_auth_and_admin_updates(app, admin_data):
    client = app.test_client()
    assert client.get("/api/setup/status").json == {"initialized": False}
    assert client.get("/api/submissions").status_code == 401
    setup = client.post("/api/setup", json=admin_data)
    assert setup.status_code == 201
    assert client.post("/api/setup", json=admin_data).status_code == 409
    login = client.post("/api/auth/login", json={key: admin_data[key] for key in ("username", "password")})
    assert login.status_code == 200
    headers = {"Authorization": "Bearer " + login.json["token"]}
    assert client.get("/api/auth/me", headers=headers).json["email"] == admin_data["email"]
    assert client.put("/api/auth/profile", headers=headers, json={"email": "new@example.com"}).json["email"] == "new@example.com"
    assert client.put("/api/auth/password", headers=headers, json={"old_password": "wrong",
                                                                  "new_password": "other-password"}).status_code == 400
    response = client.put("/api/auth/password", headers=headers, json={"old_password": admin_data["password"],
                                                                      "new_password": "other-password"})
    assert response.status_code == 200
    assert client.get("/api/auth/me", headers=headers).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + response.json["token"]}).status_code == 200


def test_submission_interval_toggle_filter_and_immediate_check(app, auth):
    c = app.test_client()
    db, engine = app.extensions["db"], app.extensions["sync"]
    engine.elsevier_fetch = lambda uuid, proxy: {"title": "Official title", "status_title": "Under Review",
                                               "reviewers_invited": "2+", "raw": {"status": 3}}
    assert c.put("/api/settings", headers=auth, json={"default_interval_minutes": 90}).status_code == 200
    url = f"https://track.authorhub.elsevier.com/?uuid={UUID}"
    response = c.post("/api/submissions/elsevier", headers=auth, json={"uuid_input": url,
                      "check_immediately": True, "title": "My note"})
    assert response.status_code == 201
    sub = response.json
    assert sub["interval_minutes"] == 90 and sub["title"] == "My note" and sub["official_title"] == "Official title"
    assert c.post("/api/submissions/elsevier", headers=auth, json={"uuid_input": UUID}).status_code == 409
    assert len(c.get("/api/submissions?platform=elsevier&q=my%20note", headers=auth).json) == 1
    assert c.get("/api/submissions?q=%25", headers=auth).json == []
    base = f"/api/submissions/{sub['id']}"
    response = c.put(base, headers=auth, json={"interval_minutes": 30})
    assert datetime.fromisoformat(response.json["next_check_at"]) - datetime.fromisoformat(
        response.json["last_checked_at"]) == timedelta(minutes=30)
    assert c.patch(base + "/toggle", headers=auth).json["is_active"] is False
    assert c.post(base + "/check", headers=auth).status_code == 200
    with db.write() as s:
        s.get(Submission, sub["id"]).last_checked_at = now() - timedelta(days=1)
    before = now()
    resumed = c.patch(base + "/toggle", headers=auth).json
    assert resumed["is_active"] and datetime.fromisoformat(resumed["next_check_at"].rstrip("Z")) >= before
    detail = c.get(base, headers=auth).json
    assert len(detail["check_logs"]) == 2 and detail["check_logs"][0]["raw_json"] == '{"status": 3}'
    assert c.delete(base, headers=auth).status_code == 200


def test_smtp_settings_validation_and_sqlite_configuration(app, auth):
    c = app.test_client()
    db = app.extensions["db"]
    with db.engine.connect() as connection:
        for pragma, expected in [("journal_mode", "wal"), ("foreign_keys", 1), ("busy_timeout", 5000)]:
            assert connection.scalar(text(f"PRAGMA {pragma}")) == expected
    settings = c.get("/api/settings", headers=auth).json
    assert settings == {"default_interval_minutes": 120, "account_discovery_interval_minutes": 360, "proxy_url": "",
                        "notification_language": "zh-CN"}
    for invalid in ({"default_interval_minutes": 9}, {"default_interval_minutes": True},
                    {"account_discovery_interval_minutes": 29}, {"aes_secret_key": "hex:ignored"},
                    {"proxy_url": "file:///tmp/proxy"}, {"proxy_url": "socks5h://example.com?bad=1"}):
        assert c.put("/api/settings", headers=auth, json=invalid).status_code == 400
    assert c.put("/api/settings", headers=auth, json={"proxy_url": "socks5h://localhost:1080"}).status_code == 200
    smtp = "/api/smtp"
    assert c.put(smtp, headers=auth, json={"is_enabled": True}).status_code == 400
    conf = {"smtp_host": "mail.example.com", "smtp_port": 465, "smtp_user": "sender@example.com",
            "smtp_pass": "password123", "smtp_ssl": True, "sender_name": "Tracker",
            "default_recipients": "admin@example.com；admin@example.com", "is_enabled": True}
    result = c.put(smtp, headers=auth, json=conf).json
    assert result["has_password"] and result["default_recipients"] == "admin@example.com"
    assert "smtp_pass" not in result and "encrypted_smtp_pass" not in result
    assert c.put(smtp, headers=auth, json={"smtp_pass": ""}).json["has_password"]


def test_corrupt_aes_key_blocks_startup_without_overwrite(app):
    db = app.extensions["db"]
    with db.write() as s:
        row = s.get(SystemSetting, "aes_secret_key")
        row.value = "hex:invalid"
    with pytest.raises(RuntimeError, match="密钥格式损坏"):
        create_app({"DB_PATH": db.engine.url.database, "START_SCHEDULER": False})
    with db.read() as s:
        assert s.get(SystemSetting, "aes_secret_key").value == "hex:invalid"


def test_official_date_order_then_created_at(app, auth):
    db = app.extensions["db"]
    with db.write() as s:
        rows = [Submission(platform="elsevier", submission_uuid=str(index), created_at=now() + timedelta(days=index))
                for index in range(4)]
        s.add_all(rows)
        s.flush()
        s.add(SubmissionHistory(submission_id=rows[0].id, event_fingerprint="a",
                                event_text="Submission received", event_date="01 May 2026"))
        s.add(SubmissionHistory(submission_id=rows[1].id, event_fingerprint="b",
                                event_text="Submission received", event_date="2026-07-01"))
    result = app.test_client().get("/api/submissions", headers=auth).json
    assert [row["id"] for row in result] == [rows[i].id for i in (1, 0, 3, 2)]


def test_elsevier_current_stage_and_status_history(app, auth, monkeypatch):
    client = app.test_client()
    db, engine = app.extensions["db"], app.extensions["sync"]
    notifications = []
    monkeypatch.setattr(engine.mailer, "notify", lambda _id, diff: notifications.append(diff.summary))
    with db.write() as session:
        paper = Submission(platform="elsevier", submission_uuid=UUID, status_title="29",
                           raw_snapshot_json='{"Status":29}')
        session.add(paper)
        session.flush()
        start = now() - timedelta(days=3)
        session.add_all([
            CheckLog(submission_id=paper.id, checked_at=start, status_title="3"),
            CheckLog(submission_id=paper.id, checked_at=start, status_title="8", is_success=False),
            CheckLog(submission_id=paper.id, checked_at=start, status_title="29"),
        ])
        session.add_all(CheckLog(submission_id=paper.id, checked_at=start + timedelta(minutes=i + 1),
                                 status_title="29") for i in range(55))
        session.add(SubmissionHistory(submission_id=paper.id, event_fingerprint="official",
                                      event_text="Submission received", event_date="2026-12-01"))

    endpoint = f"/api/submissions/{paper.id}"
    assert client.get(endpoint, headers=auth).json["current_stage"] == "Decision in Process"
    engine.elsevier_fetch = lambda *_: parse_elsevier_response({"Status": 29})
    assert client.post(endpoint + "/check", headers=auth).status_code == 200
    assert not notifications
    for status in (2, "29"):
        engine.elsevier_fetch = lambda *_: parse_elsevier_response({"Status": status})
        assert client.post(endpoint + "/check", headers=auth).status_code == 200

    detail = client.get(endpoint, headers=auth).json
    assert detail["status_title"] == detail["current_stage"] == "Decision in Process"
    assert len(detail["check_logs"]) == 50
    assert [event["status_title"] for event in detail["status_history"]] == [
        "Decision in Process", "With Editor", "Decision in Process", "Under Review",
    ]
    assert detail["status_history"][-1]["detected_at"].startswith(start.date().isoformat())
    assert [event["event_text"] for event in detail["histories"]] == ["Submission received"]
    assert notifications == [
        "稿件状态：Decision in Process → With Editor", "稿件状态：With Editor → Decision in Process",
    ]


def test_elsevier_history_records_review_metrics_changes(app, auth):
    with app.extensions["db"].write() as session:
        paper = Submission(platform="elsevier", submission_uuid=UUID)
        session.add(paper)
        session.flush()
        start = now() - timedelta(days=1)
        checks = [
            ("With Editor", "", "", "", True),
            ("3", "more than 10", "", "0", True),
            ("UR", "more than 10", "", "0", True),
            ("Under Review", "more than 10", "2+", "0", True),
            ("Under Review", "99", "99", "99", False),
            ("Under Review", "more than 10", "2+", "1", True),
            ("29", "more than 10", "2+", "1", True),
            ("Decision in Process", "more than 10", "2+", "2", True),
        ]
        session.add_all(CheckLog(
            submission_id=paper.id, checked_at=start + timedelta(minutes=index), status_title=status,
            reviewers_invited=invited, reviewers_accepted=accepted, reports_received=reports, is_success=success,
        ) for index, (status, invited, accepted, reports, success) in enumerate(checks))

    detail = app.test_client().get(f"/api/submissions/{paper.id}", headers=auth).json
    history = detail["status_history"]
    assert [entry["status_title"] for entry in history] == [
        "Decision in Process", "Under Review", "Under Review", "Under Review", "With Editor",
    ]
    assert [entry.get("review_metrics") for entry in history] == [
        None,
        {"reviewers_invited": "more than 10", "reviewers_accepted": "2+", "reports_received": "1"},
        {"reviewers_invited": "more than 10", "reviewers_accepted": "2+", "reports_received": "0"},
        {"reviewers_invited": "more than 10", "reviewers_accepted": "", "reports_received": "0"},
        None,
    ]


def test_external_aes_key_required_again_if_database_has_encrypted_values(tmp_path, monkeypatch):
    monkeypatch.setenv("AES_SECRET_KEY", "a" * 32)
    config = {"DB_PATH": tmp_path / "external-key.db", "START_SCHEDULER": False}
    app = create_app(config)
    with app.extensions["db"].write() as session:
        session.get(SmtpConfig, 1).encrypted_smtp_pass = app.extensions["cipher"].encrypt("secret")
    monkeypatch.delenv("AES_SECRET_KEY")
    with pytest.raises(RuntimeError, match="恢复原 AES_SECRET_KEY"):
        create_app(config)
    monkeypatch.setenv("AES_SECRET_KEY", "a" * 32)
    second = create_app(config)
    with second.extensions["db"].read() as session:
        encrypted = session.get(SmtpConfig, 1).encrypted_smtp_pass
    assert second.extensions["cipher"].decrypt(encrypted) == "secret"

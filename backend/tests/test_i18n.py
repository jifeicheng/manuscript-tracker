from email import message_from_string, policy
from unittest.mock import MagicMock

import pytest

from app.models import CheckLog, Submission
from app.services.sync_engine import Result


def test_language_negotiation_and_validation(app, auth):
    client = app.test_client()
    response = client.get("/api/submissions", headers={"Accept-Language": "en-US,en;q=0.9,zh;q=0.1"})
    assert response.status_code == 401
    assert response.json == {"error": "Please sign in."}
    assert "Accept-Language" in response.vary
    assert response.content_language.to_header() == "en"
    for language in ("zh-TW", "zh-CN", "fr", ""):
        assert client.get("/api/submissions", headers={"Accept-Language": language}).json["error"] == "请先登录"
    headers = {**auth, "Accept-Language": "en"}
    response = client.put("/api/settings", headers=headers, json={"default_interval_minutes": 8})
    assert response.status_code == 400 and "Default interval must be an integer" in response.json["error"]
    assert client.put("/api/settings", headers=headers, json={"aes_secret_key": ""}).status_code == 400


@pytest.mark.parametrize("url", ["/api/settings", "/api/smtp"])
def test_notification_setting_is_shared_and_atomic(app, auth, url):
    client = app.test_client()
    for value in ("system", "de", 1, [], None):
        assert client.put(url, headers=auth, json={"notification_language": value}).status_code == 400
    assert client.put(url, headers=auth, json={"notification_language": "en"}).status_code == 200
    assert client.put("/api/smtp", headers=auth, json={
        "notification_language": "zh-CN", "smtp_port": -1,
    }).status_code == 400
    for endpoint in ("/api/settings", "/api/smtp"):
        assert client.get(endpoint, headers=auth).json["notification_language"] == "en"


def test_localization_does_not_mutate_snapshots_or_user_text(app, auth):
    client = app.test_client()
    with app.extensions["db"].write() as db:
        sub = Submission(platform="elsevier", submission_uuid="fixture", title="稿件不存在",
                         last_error="Elsevier 网络请求失败", status_title="Under Review")
        db.add(sub)
        db.flush()
        db.add(CheckLog(submission_id=sub.id, change_summary="稿件状态：With Editor → Under Review；收到审稿报告数：0 → 1",
                        raw_json='{"message":"稿件不存在"}'))
    path = f"/api/submissions/{sub.id}"
    en = client.get(path, headers={**auth, "Accept-Language": "en"}).json
    zh = client.get(path, headers=auth).json
    assert en["title"] == zh["title"] == "稿件不存在"
    assert en["status_title"] == zh["status_title"] == "Under Review"
    assert en["last_error"] == "Could not connect to Elsevier."
    assert zh["last_error"] == "Elsevier 网络请求失败"
    assert en["check_logs"][0]["change_summary"] == "Submission status: With Editor → Under Review; Reports received: 0 → 1"
    assert en["check_logs"][0]["raw_json"] == zh["check_logs"][0]["raw_json"]


def test_mail_language_independent_of_request_and_scheduler(app, auth, monkeypatch):
    client = app.test_client()
    smtp = MagicMock()
    monkeypatch.setattr("app.services.mailer.smtplib.SMTP_SSL", smtp)
    send = smtp.return_value.__enter__.return_value.sendmail
    send.return_value = {}
    client.put("/api/smtp", headers=auth, json={
        "notification_language": "en", "smtp_host": "mail.example.org", "smtp_user": "sender@example.org",
        "is_enabled": True,
    })
    response = client.post("/api/smtp/test", headers=auth, json={"recipient": "editor@example.org"})
    assert response.json["message"] == "邮件已发送"
    with app.extensions["db"].write() as db:
        row = Submission(platform="elsevier", submission_uuid="fixture", title="A & B")
        db.add(row)
    engine = app.extensions["sync"]
    engine.commit_snapshot(row.id, {"reports_received": "1"}, Result())
    assert send.call_count == 1
    engine.commit_snapshot(row.id, {"reports_received": "2", "histories": [("Peer review", "2026-01-01")]}, Result())
    client.post(f"/api/submissions/{row.id}/test-notify", headers=auth)
    client.put("/api/settings", headers=auth, json={"notification_language": "zh-CN"})
    result = client.post("/api/smtp/test", headers={**auth, "Accept-Language": "en"}, json={"recipient": "editor@example.org"})
    assert result.json["message"] == "Email sent."
    messages = [message_from_string(call.args[2], policy=policy.default) for call in send.call_args_list]
    bodies = [mail.get_body(preferencelist=("html",)).get_content() for mail in messages]
    assert 'lang="en"' in bodies[0] and "SMTP test" in messages[0]["Subject"]
    assert "Reports received: 1 → 2" in bodies[1] and "New timeline events" in bodies[1]
    assert "A &amp; B" in bodies[1] and "Review update" in messages[1]["Subject"]
    assert "Current snapshot" in bodies[2] and "Official timeline" in bodies[2]
    assert 'lang="zh-CN"' in bodies[3] and "连通性测试" in bodies[3]

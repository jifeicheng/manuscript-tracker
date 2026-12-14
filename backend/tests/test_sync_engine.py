from datetime import timedelta
from threading import Event

import pytest
from sqlalchemy import select

from app.config import AppError
from app.crawlers.springer import AuthenticationError, SessionExpiredError, UnexpectedPageError
from app.database import now
from app.models import CheckLog, SpringerAccount, Submission
from app.services.sync_engine import Result


def test_password_auth_failure_skips_heartbeat_only(app):
    db, engine = app.extensions["db"], app.extensions["sync"]
    with db.write() as session:
        row = SpringerAccount(alias="Blocked", email="blocked@example.com", encrypted_password="test",
                              status="AUTH_FAILED")
        session.add(row)
    assert engine.plan("springer", due_only=True) == []
    assert engine.plan("springer", due_only=False) == [(None, row.id)]


def test_error_account_respects_heartbeat_cooldown(app):
    db, engine = app.extensions["db"], app.extensions["sync"]
    with db.write() as session:
        row = SpringerAccount(alias="Retry", email="retry@example.com", encrypted_password="test",
                              status="ERROR", last_error="network", updated_at=now() - timedelta(minutes=31))
        session.add(row)
    assert engine.plan("springer", due_only=True) == [(None, row.id)]
    engine.update_account(row, error=AppError("network"))
    assert engine.plan("springer", due_only=True) == []
    assert engine.plan("springer", due_only=False) == [(None, row.id)]
    with db.write() as session:
        session.get(SpringerAccount, row.id).updated_at = now() - timedelta(minutes=31)
    assert engine.plan("springer", due_only=True) == [(None, row.id)]


def card(uuid):
    return {"submission_uuid": uuid, "title": uuid, "detail_url": f"https://submission.springernature.com/submission-details/{uuid}"}


class Springer:
    def __init__(self):
        self.cards = []
        self.details = []
        self.logins = []
        self.list_count = 0
        self.list_error = None
        self.login_error = None
        self.expire_once = False

    def login(self, email, password):
        self.logins.append((email, password))
        if self.login_error:
            raise self.login_error

    def close(self):
        pass

    def export_cookies_json(self):
        return '{"version":1,"cookies":[]}'

    def import_cookies_json(self, _):
        pass

    def fetch_submissions(self):
        self.list_count += 1
        if self.list_error:
            raise self.list_error
        return self.cards

    def fetch_submission_details(self, uuid):
        self.details.append(uuid)
        if self.expire_once:
            self.expire_once = False
            raise SessionExpiredError()
        return {"current_stage": "ReviewerInvited"}


def create_account(app, crawler, **values):
    engine = app.extensions["sync"]
    engine.springer_factory = lambda _: crawler
    return engine.save_account(None, {"alias": "Account", "email": "springer@example.com",
                                      "notify_emails": "", "proxy_url": "", **values}, "secret")


def test_heartbeat_per_submission_and_discovery(app):
    db, engine = app.extensions["db"], app.extensions["sync"]
    mock = Springer()
    acc = create_account(app, mock)
    mock.cards = [card(uuid) for uuid in ("due", "later", "paused", "new")]
    future = now() + timedelta(days=1)
    with db.write() as s:
        rows = [
            Submission(platform="springer", account_id=acc.id, submission_uuid="due", interval_minutes=60),
            Submission(platform="springer", account_id=acc.id, submission_uuid="later", next_check_at=future),
            Submission(platform="springer", account_id=acc.id, submission_uuid="paused", is_active=False),
            Submission(platform="elsevier", submission_uuid="ok", interval_minutes=10),
            Submission(platform="elsevier", submission_uuid="fail", interval_minutes=120),
            Submission(platform="elsevier", submission_uuid="later", next_check_at=future),
            Submission(platform="elsevier", submission_uuid="paused", is_active=False),
        ]
        s.add_all(rows)
    calls = []

    def elsevier_fetch(uuid, _):
        calls.append(uuid)
        if uuid == "fail":
            raise AppError("Fixture fetch failure")
        return {"status_title": "Review"}

    engine.elsevier_fetch = elsevier_fetch
    engine.heartbeat()
    assert mock.details == ["due", "new"] and mock.list_count == 1 and len(mock.logins) == 1
    assert calls == ["ok", "fail"]
    assert engine.status()["state"] == "partial"
    with db.read() as s:
        targets = [s.get(Submission, row.id) for row in rows]
        assert targets[0].next_check_at - targets[0].last_checked_at == timedelta(minutes=60)
        assert targets[3].next_check_at - targets[3].last_checked_at == timedelta(minutes=10)
        assert targets[4].next_check_at - targets[4].last_checked_at == timedelta(minutes=30)
        assert all(targets[index].last_checked_at is None for index in (1, 2, 5, 6))
        assert s.get(SpringerAccount, acc.id).last_discovery_at is not None
        assert s.scalar(select(Submission).where(Submission.submission_uuid == "new")).interval_minutes == 120
        assert not s.scalar(select(CheckLog).where(CheckLog.submission_id == rows[4].id)).is_success
    engine.check_one(rows[2].id)
    assert mock.details[-1] == "paused"
    with db.read() as s:
        assert not s.get(Submission, rows[2].id).is_active
        assert s.get(Submission, rows[1].id).next_check_at == future
        assert s.get(Submission, rows[1].id).last_checked_at is None


def test_discovery_only_and_account_sync(app):
    mock = Springer()
    acc = create_account(app, mock)
    db, engine = app.extensions["db"], app.extensions["sync"]
    mock.cards = [card("new"), card("waiting")]
    with db.write() as session:
        waiting = Submission(platform="springer", account_id=acc.id, submission_uuid="waiting",
                             next_check_at=now() + timedelta(days=1), interval_minutes=30)
        session.add(waiting)
    engine.heartbeat()
    assert mock.details == ["new"]
    engine.trigger("springer", acc.id)
    with engine.lock:
        assert engine.lock.wait_for(lambda: engine.status_data["state"] != "running", timeout=3)
    assert set(mock.details[1:]) == {"waiting", "new"}
    with db.read() as s:
        row = s.get(Submission, waiting.id)
        assert row.next_check_at - row.last_checked_at == timedelta(minutes=30)


def test_cached_page_failure_does_not_reauthenticate_and_detail_expiry_does(app):
    db, engine = app.extensions["db"], app.extensions["sync"]
    mock = Springer()
    acc = create_account(app, mock)
    mock.list_error = UnexpectedPageError()
    engine.run_plan([(None, acc.id)])
    with db.read() as s:
        stored = s.get(SpringerAccount, acc.id)
        assert stored.status == "ERROR" and stored.session_cookies_json == acc.session_cookies_json
    assert len(mock.logins) == 1
    mock.list_error = None
    mock.expire_once = True
    mock.cards = [card("one"), card("two")]
    engine.run_plan([(None, acc.id)])
    assert mock.details == ["one", "one", "two"] and len(mock.logins) == 2
    with db.read() as s:
        synced = s.get(SpringerAccount, acc.id).last_sync_at
    mock.login_error = UnexpectedPageError()
    with pytest.raises(UnexpectedPageError):
        engine.refresh(acc.id)
    with db.read() as s:
        assert s.get(SpringerAccount, acc.id).last_sync_at == synced
        cookies = s.get(SpringerAccount, acc.id).session_cookies_json
        assert cookies.startswith("v1:")
    mock.login_error = None
    engine.refresh(acc.id)
    with db.read() as s:
        assert s.get(SpringerAccount, acc.id).last_sync_at == synced
        assert s.get(SpringerAccount, acc.id).session_cookies_json != cookies


def test_account_save_rollback_and_revision(app):
    db, engine = app.extensions["db"], app.extensions["sync"]
    mock = Springer()
    acc = create_account(app, mock)
    with db.write() as s:
        row = Submission(platform="springer", account_id=acc.id, submission_uuid="fixture")
        s.add(row)
    mock.login_error = AuthenticationError()
    values = {"alias": "Edited", "email": "changed@example.com", "proxy_url": "", "notify_emails": ""}
    with pytest.raises(AuthenticationError):
        engine.save_account(acc.id, values, "")
    with pytest.raises(AuthenticationError):
        engine.save_account(None, values, "new password")
    with db.read() as s:
        assert len(list(s.scalars(select(SpringerAccount)))) == 1
        original = s.get(SpringerAccount, acc.id)
        assert original.alias == acc.alias and original.session_cookies_json == acc.session_cookies_json
        assert s.get(Submission, row.id) is not None
    mock.login_error = None
    engine.save_account(acc.id, {**values, "email": acc.email}, "")
    assert mock.logins[-1] == (acc.email, "secret")
    with pytest.raises(AppError, match="配置已更改"):
        engine.commit_snapshot(row.id, {"current_stage": "Stale"}, Result(), acc)
    with pytest.raises(AppError, match="配置已更改"):
        engine.update_account(acc, cookies="v1:stale")
    with db.read() as s:
        assert s.get(SpringerAccount, acc.id).revision == acc.revision + 1
        assert s.get(Submission, row.id).current_stage == ""
    engine.save_account(acc.id, values, "")
    with db.read() as s:
        assert s.get(Submission, row.id) is None


def test_single_flight_http_conflict_and_heartbeat_skip(app, auth):
    client = app.test_client()
    sub = client.post("/api/submissions/elsevier", headers=auth, json={
        "uuid_input": "00000000-0000-4000-8000-000000000001",
    }).json
    engine = app.extensions["sync"]
    started, release = Event(), Event()

    def slow_fetch(*_):
        started.set()
        assert release.wait(5)
        return {"status_title": "Review"}

    engine.elsevier_fetch = slow_fetch
    try:
        first = client.post("/api/sync", headers=auth)
        assert first.status_code == 202 and started.wait(3)
        engine.heartbeat()
        for path in ("/api/sync", f"/api/submissions/{sub['id']}/check"):
            response = client.post(path, headers=auth)
            assert response.status_code == 409
            assert response.json["sync"]["run_id"] == first.json["run_id"]
            assert response.json["sync"]["state"] == "running"
    finally:
        release.set()
    with engine.lock:
        assert engine.lock.wait_for(lambda: engine.status_data["state"] != "running", timeout=3)
    assert client.get("/api/sync/status", headers=auth).json["state"] == "succeeded"


def test_accounts_http_hides_session_and_cascades_deletion(app, auth):
    db = app.extensions["db"]
    mock = Springer()
    client = app.test_client()
    app.extensions["sync"].springer_factory = lambda _: mock
    data = {"alias": "Fixture", "email": "author@example.com", "password": "pass", "notify_emails": "test@example.com"}
    saved = client.post("/api/accounts", headers=auth, json=data)
    assert saved.status_code == 201
    account = saved.json
    assert not {"encrypted_password", "session_cookies_json", "password"} & account.keys()
    assert client.post("/api/accounts", headers=auth, json=data).status_code == 409
    assert len(mock.logins) == 1
    route = f"/api/accounts/{account['id']}"
    edited = client.put(route, headers=auth, json={"alias": "Updated", "email": account["email"]})
    assert edited.status_code == 200 and edited.json["notify_emails"] == "test@example.com"
    assert edited.json["revision"] == 2
    with db.write() as session:
        row = Submission(platform="springer", account_id=account["id"], submission_uuid="one")
        session.add(row)
    assert client.delete(f"/api/submissions/{row.id}", headers=auth).status_code == 400
    assert client.delete(route, headers=auth).status_code == 200
    with db.read() as session:
        assert session.get(Submission, row.id) is None

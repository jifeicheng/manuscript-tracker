import json
from urllib.parse import parse_qs, urlencode

import httpx
import pytest

from app.crawlers.orcid import (
    ORCID, ORCID_AUTH, SPRINGER_CALLBACK, SPRINGER_ENTRY, SPRINGER_ORCID_CLIENT_ID,
    OrcidInteractionRequired, login_orcid,
)
from app.crawlers.springer import BASE_URL, SpringerClient, SpringerError
from app.models import ORCID_PASSWORD_PREFIX, SpringerAccount, Submission
from app.services.sync_engine import Result

GATEWAY = "https://idp-personal-authenticator.springernature.com/gateway"
FIXTURE_STATE = "trace-state"
FIXTURE_PASSWORD = "fixture+&密码"


class OrcidReplay:
    def __init__(self):
        self.requests = []
        self.session = ""
        self.attempts = 0
        self.approvals = 0
        self.two_factor = False
        self.confirm_consent = False
        self.consent_payload = None
        self.consent_status = 200
        self.approve_status = 200
        self.approve_body = None
        self.approve_location = None
        self.xsrf_after_login = "csrf%2Brotated"
        self.callback_state = FIXTURE_STATE
        self.scope = "/read-limited"
        self.redirect_credentials = False

    def client(self):
        return SpringerClient(transport=httpx.MockTransport(self.reply))

    def reply(self, request):
        self.requests.append(request)
        url = str(request.url)
        if url == BASE_URL + "/your-submissions":
            if self.session and f"sn={self.session}" in request.headers.get("Cookie", ""):
                return httpx.Response(200, text='<main class="c-submissions-list"></main>')
            if "sn=" in request.headers.get("Cookie", ""):
                return httpx.Response(401)
            return httpx.Response(303, headers={"Location": GATEWAY})
        if url == GATEWAY:
            return httpx.Response(200, text=f'<a href="{SPRINGER_ENTRY}?state=entry">ORCID</a>')
        if url.startswith(SPRINGER_ENTRY + "?"):
            query = urlencode({
                "client_id": SPRINGER_ORCID_CLIENT_ID, "response_type": "code", "scope": self.scope,
                "redirect_uri": SPRINGER_CALLBACK, "state": FIXTURE_STATE,
            })
            return httpx.Response(302, headers={"Location": f"{ORCID}/oauth/authorize?{query}"})
        if url.startswith(ORCID + "/oauth/authorize?"):
            return httpx.Response(200, text="<app-root></app-root>")
        if url == ORCID_AUTH + "/userStatus.json":
            return httpx.Response(200, json={"loggedIn": False}, headers={
                "Set-Cookie": "AUTH-XSRF-TOKEN=csrf%2Bfixture; Domain=.orcid.org; Path=/; Secure",
            })
        if url == ORCID_AUTH + "/login":
            self.attempts += 1
            assert request.method == "POST"
            assert request.headers["Origin"] == ORCID
            assert request.headers["x-xsrf-token"] == "csrf+fixture"
            assert FIXTURE_STATE in request.headers["orcid-original-request"]
            assert parse_qs(request.content.decode()) == {
                "username": ["orcid@example.com"], "password": [FIXTURE_PASSWORD], "oauthRequest": ["true"],
            }
            if self.redirect_credentials:
                return httpx.Response(307, headers={"Location": SPRINGER_CALLBACK})
            if self.two_factor:
                return httpx.Response(200, json={"success": False, "verificationCodeRequired": True})
            return httpx.Response(200, json={"success": True}, headers=[
                ("Set-Cookie", "ORCID_SESSION=orcid-private; Path=/; Secure; HttpOnly"),
                ("Set-Cookie", f"AUTH-XSRF-TOKEN={self.xsrf_after_login}; Domain=.orcid.org; Path=/; Secure"),
            ])
        if url == ORCID_AUTH + "/oauth2/authorize":
            self.approvals += 1
            assert request.method == "POST"
            assert request.headers["Origin"] == ORCID
            assert "ORCID_SESSION=orcid-private" in request.headers.get("Cookie", "")
            assert request.headers["x-xsrf-token"] == "csrf+rotated"
            assert parse_qs(request.content.decode()) == {
                "client_id": [SPRINGER_ORCID_CLIENT_ID],
                "state": ["orcid-consent-state"],
                "scope": ["/read-limited"],
            }
            location = self.approve_location
            if location is None and self.approve_body is None:
                location = SPRINGER_CALLBACK + "?" + urlencode({
                    "state": self.callback_state, "code": "one-time-trace-code",
                })
            headers = {"Location": location} if location is not None else {}
            if self.approve_body is not None:
                return httpx.Response(self.approve_status, json=self.approve_body, headers=headers)
            return httpx.Response(self.approve_status, headers=headers)
        if url.startswith(ORCID_AUTH + "/oauth2/authorize?"):
            assert request.method == "GET"
            assert "ORCID_SESSION=orcid-private" in request.headers.get("Cookie", "")
            assert request.url.params["state"] == FIXTURE_STATE
            if self.consent_status != 200:
                return httpx.Response(self.consent_status, json=self.consent_payload or {"error": "access_denied"})
            if self.consent_payload is not None:
                return httpx.Response(200, json=self.consent_payload)
            if self.confirm_consent:
                return httpx.Response(200, json={"skip_authorization": False, "scopes": "/read-limited"})
            return httpx.Response(200, json={
                "skip_authorization": True, "redirect_url": SPRINGER_CALLBACK + "?" + urlencode({
                    "state": self.callback_state, "code": "one-time-trace-code",
                }),
            })
        if url.startswith(SPRINGER_CALLBACK + "?"):
            assert request.method == "GET" and not request.content
            assert "orcid-private" not in request.headers.get("Cookie", "")
            assert "orcid-original-request" not in request.headers
            # The SSO callback exchanges the code at Springer. The submission
            # origin then owns the cookie used by the existing poller.
            return httpx.Response(302, headers={"Location": BASE_URL + "/federated-session"})
        if url == BASE_URL + "/federated-session":
            self.session = f"s{self.attempts}"
            return httpx.Response(302, headers={"Location": "/your-submissions",
                                                "Set-Cookie": f"sn={self.session}; Path=/; Secure; HttpOnly"})
        raise AssertionError(f"Unexpected replay request {request.url.path}")


def test_orcid_http_replay_preserves_only_springer_polling_cookie():
    replay = OrcidReplay()
    client = replay.client()
    try:
        login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert client.fetch_submissions() == []
        cookies = client.export_cookies_json()
        assert '"name": "sn"' in cookies
        assert "AUTH-XSRF-TOKEN" not in cookies and "orcid-private" not in cookies
        assert not client.allowed_url(SPRINGER_ENTRY) and not client.allowed_url(SPRINGER_CALLBACK)
        assert replay.attempts == 1
    finally:
        client.close()


@pytest.mark.parametrize(("field", "value", "message", "attempts", "error"), [
    ("two_factor", True, "双重验证", 1, OrcidInteractionRequired),
    ("confirm_consent", True, "确认授权", 1, OrcidInteractionRequired),
    ("callback_state", "mismatch", "状态不匹配", 1, SpringerError),
    ("scope", "/activities/update", "无法验证", 0, SpringerError),
    ("redirect_credentials", True, "登录响应", 1, SpringerError),
])
def test_orcid_http_stops_at_interaction_or_invalid_federation(field, value, message, attempts, error):
    replay = OrcidReplay()
    setattr(replay, field, value)
    client = replay.client()
    try:
        with pytest.raises(error, match=message) as raised:
            login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert FIXTURE_PASSWORD not in str(raised.value)
        assert replay.attempts == attempts
        assert all(str(req.url).partition("?")[0] != SPRINGER_CALLBACK for req in replay.requests)
        assert "AUTH-XSRF-TOKEN" not in client.export_cookies_json()
    finally:
        client.close()


@pytest.mark.parametrize("approve_status", [200, 302])
def test_orcid_http_auto_approves_springer_consent(approve_status):
    replay = OrcidReplay()
    replay.approve_status = approve_status
    replay.consent_payload = {
        "skip_authorization": False,
        "clientId": SPRINGER_ORCID_CLIENT_ID,
        "scopes": "/read-limited",
        "state": "orcid-consent-state",
    }
    client = replay.client()
    try:
        login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert client.fetch_submissions() == []
        cookies = client.export_cookies_json()
        assert '"name": "sn"' in cookies
        assert "AUTH-XSRF-TOKEN" not in cookies and "orcid-private" not in cookies
        assert replay.attempts == 1 and replay.approvals == 1
    finally:
        client.close()


@pytest.mark.parametrize("consent_payload", [
    {
        "skip_authorization": False,
        "client_id": SPRINGER_ORCID_CLIENT_ID,
        "scope": [{"value": "/read-limited"}],
        "oauthState": "orcid-consent-state",
    },
    {
        "skip_authorization": False,
        "clientId": SPRINGER_ORCID_CLIENT_ID,
        "scopes": ["/read-limited"],
        "state": "orcid-consent-state",
    },
    {
        "clientId": SPRINGER_ORCID_CLIENT_ID,
        "scopes": "/read-limited",
        "state": "orcid-consent-state",
    },
])
def test_orcid_http_auto_approves_consent_field_aliases(consent_payload):
    replay = OrcidReplay()
    replay.consent_payload = consent_payload
    client = replay.client()
    try:
        login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert replay.approvals == 1
        assert client.fetch_submissions() == []
    finally:
        client.close()


@pytest.mark.parametrize("skip_value", ["true", "TRUE", " true "])
def test_orcid_http_accepts_string_skip_authorization(skip_value):
    replay = OrcidReplay()
    replay.consent_payload = {
        "skip_authorization": skip_value,
        "redirect_url": SPRINGER_CALLBACK + "?" + urlencode({
            "state": FIXTURE_STATE, "code": "one-time-trace-code",
        }),
    }
    client = replay.client()
    try:
        login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert client.fetch_submissions() == []
        cookies = client.export_cookies_json()
        assert '"name": "sn"' in cookies
        assert "AUTH-XSRF-TOKEN" not in cookies and "orcid-private" not in cookies
        assert replay.approvals == 0
    finally:
        client.close()


def test_orcid_http_string_false_skip_authorization_does_not_skip():
    replay = OrcidReplay()
    replay.consent_payload = {
        "skip_authorization": "false",
        "clientId": SPRINGER_ORCID_CLIENT_ID,
        "scopes": "/read-limited",
        "state": "orcid-consent-state",
    }
    client = replay.client()
    try:
        login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert replay.approvals == 1
        assert client.fetch_submissions() == []
    finally:
        client.close()

    replay_missing = OrcidReplay()
    replay_missing.consent_payload = {
        "skip_authorization": "false",
        "redirect_url": "https://orcid.org/signin",
        "secret": "do-not-leak",
    }
    client_missing = replay_missing.client()
    try:
        with pytest.raises(OrcidInteractionRequired) as raised:
            login_orcid(client_missing, "orcid@example.com", FIXTURE_PASSWORD)
        msg = str(raised.value)
        assert "skip_authorization='false'" in msg
        assert "do-not-leak" not in msg
        assert "https://orcid.org/signin" not in msg
        assert replay_missing.approvals == 0
    finally:
        client_missing.close()


@pytest.mark.parametrize("redirect_url", [
    "",
    "https://evil.example/cb?code=1&state=" + FIXTURE_STATE,
])
def test_orcid_http_rejects_invalid_skip_authorization_redirect(redirect_url):
    replay = OrcidReplay()
    replay.consent_payload = {
        "skip_authorization": "true",
        "redirect_url": redirect_url,
    }
    client = replay.client()
    try:
        with pytest.raises(SpringerError, match="回调"):
            login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert replay.approvals == 0
    finally:
        client.close()


def test_orcid_http_missing_consent_fields_reports_safe_diagnostics():
    replay = OrcidReplay()
    replay.consent_payload = {
        "skip_authorization": False,
        "clientName": "Springer Nature",
        "secretToken": "do-not-leak-me",
    }
    client = replay.client()
    try:
        with pytest.raises(OrcidInteractionRequired) as raised:
            login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        msg = str(raised.value)
        assert "缺少 clientId/scopes/state" in msg
        assert "clientName" in msg and "skip_authorization" in msg
        assert "do-not-leak-me" not in msg
        assert replay.approvals == 0
    finally:
        client.close()


@pytest.mark.parametrize(("setup", "expected_approvals", "error", "message"), [
    ({"consent_payload": {"skip_authorization": False, "clientId": "APP-OTHER", "scopes": "/read-limited", "state": "s"}},
     0, SpringerError, "无法验证"),
    ({"consent_payload": {"skip_authorization": False, "clientId": SPRINGER_ORCID_CLIENT_ID,
                          "scopes": "/read-limited /activities/update", "state": "s"}},
     0, SpringerError, "无法验证"),
    ({"consent_status": 403, "consent_payload": {"error": "access_denied"}},
     0, OrcidInteractionRequired, "access_denied"),
    ({"consent_payload": {"error": "invalid_scope"}},
     0, OrcidInteractionRequired, "invalid_scope"),
    ({"consent_payload": {"skip_authorization": False, "clientId": SPRINGER_ORCID_CLIENT_ID,
                          "scopes": "/read-limited", "state": "orcid-consent-state"},
      "approve_status": 403, "approve_body": {"error": "access_denied"}},
     1, OrcidInteractionRequired, "access_denied"),
    ({"consent_payload": {"skip_authorization": False, "clientId": SPRINGER_ORCID_CLIENT_ID,
                          "scopes": "/read-limited", "state": "orcid-consent-state"},
      "approve_status": 200, "approve_body": {"error": "server_error"}},
     1, OrcidInteractionRequired, "server_error"),
    ({"consent_payload": {"skip_authorization": False, "clientId": SPRINGER_ORCID_CLIENT_ID,
                          "scopes": "/read-limited", "state": "orcid-consent-state"},
      "approve_location": "https://evil.example/cb?code=1&state=" + FIXTURE_STATE},
     1, SpringerError, "回调"),
    ({"consent_payload": {"skip_authorization": False, "clientId": SPRINGER_ORCID_CLIENT_ID,
                          "scopes": "/read-limited", "state": "orcid-consent-state"},
      "callback_state": "mismatch"},
     1, SpringerError, "状态不匹配"),
])
def test_orcid_http_rejects_untrusted_consent_or_approval_errors(setup, expected_approvals, error, message):
    replay = OrcidReplay()
    for key, value in setup.items():
        setattr(replay, key, value)
    client = replay.client()
    try:
        with pytest.raises(error, match=message):
            login_orcid(client, "orcid@example.com", FIXTURE_PASSWORD)
        assert replay.approvals == expected_approvals
        assert all(str(req.url).partition("?")[0] != SPRINGER_CALLBACK for req in replay.requests)
    finally:
        client.close()


def test_orcid_http_api_saves_and_relogs_after_expiry(app, auth):
    replay = OrcidReplay()
    client = app.test_client()
    engine = app.extensions["sync"]
    db = app.extensions["db"]
    engine.springer_factory = lambda _: replay.client()
    fields = {"alias": "HTTP ORCID fixture", "email": "submission@example.com", "auth_method": "orcid_http"}
    create = client.post("/api/accounts", headers=auth, json={
        **fields, "orcid_username": "orcid@example.com", "password": FIXTURE_PASSWORD,
    })
    assert create.status_code == 201, create.json
    account_id = create.json["id"]
    assert create.json["auth_method"] == "orcid_http"
    assert "password" not in create.json and "orcid_username" not in create.json
    with db.read() as session:
        stored = session.get(SpringerAccount, account_id)
        assert stored.encrypted_password.startswith(ORCID_PASSWORD_PREFIX)
        assert "orcid@example.com" not in stored.encrypted_password and FIXTURE_PASSWORD not in stored.encrypted_password
        assert engine.orcid_credentials(stored)["password"] == FIXTURE_PASSWORD

    engine.check_springer(account_id, Result())
    assert replay.attempts == 1
    replay.session = ""
    engine.check_springer(account_id, Result())
    assert replay.attempts == 2
    with db.read() as session:
        enrolled = session.get(SpringerAccount, account_id)
        assert enrolled.last_sync_at and enrolled.status == "ACTIVE"

    replay.two_factor = True
    replay.session = ""
    engine.check_springer(account_id, Result())
    with db.read() as session:
        blocked = session.get(SpringerAccount, account_id)
        assert blocked.status == "AUTH_FAILED" and "双重验证" in blocked.last_error
    assert engine.plan("springer", due_only=True) == []

    replay.two_factor = False
    response = client.post(f"/api/accounts/{account_id}/refresh-session", headers=auth)
    assert response.status_code == 200 and response.json["auth_method"] == "orcid_http"
    with db.read() as session:
        renewed = session.get(SpringerAccount, account_id)
        assert renewed.encrypted_password == enrolled.encrypted_password and renewed.status == "ACTIVE"


def test_existing_orcid_account_can_add_credentials_without_losing_submissions(app, auth):
    replay = OrcidReplay()
    client = app.test_client()
    engine = app.extensions["sync"]
    db = app.extensions["db"]
    engine.springer_factory = lambda _: replay.client()
    fields = {"alias": "Existing author", "email": "submission@example.com"}
    replay.session = "previous-session"
    cookies = {"version": 1, "cookies": [{
        "url": BASE_URL + "/", "name": "sn", "value": replay.session, "domain": "",
        "path": "/", "expires": None, "secure": True, "http_only": True,
    }]}
    encrypted = "v1:" + app.extensions["cipher"].encrypt(json.dumps(cookies))
    with db.write() as session:
        account = SpringerAccount(**fields, encrypted_password="", session_cookies_json=encrypted)
        session.add(account)

    account_url = f"/api/accounts/{account.id}"
    result = Result()
    engine.check_springer(account.id, result)
    assert not result.errors and replay.attempts == 0
    assert client.post(account_url + "/refresh-session", headers=auth).status_code == 400

    replay.session = ""
    engine.check_springer(account.id, Result())
    with db.write() as session:
        stored = session.get(SpringerAccount, account.id)
        assert stored.status == "AUTH_FAILED" and "填写 ORCID" in stored.last_error
        paper = Submission(platform="springer", account_id=account.id, submission_uuid="example")
        session.add(paper)

    creds = {**fields, "auth_method": "orcid_http", "orcid_username": "orcid@example.com",
             "password": FIXTURE_PASSWORD}
    replay.two_factor = True
    assert client.put(account_url, headers=auth, json=creds).status_code == 400
    replay.two_factor = False
    response = client.put(account_url, headers=auth, json=creds)
    assert response.status_code == 200 and response.json["auth_method"] == "orcid_http"
    assert response.json["revision"] == 2
    with db.read() as session:
        assert session.get(Submission, paper.id).account_id == account.id
        assert session.get(SpringerAccount, account.id).status == "ACTIVE"


def test_browser_pairing_endpoints_were_removed(app, auth):
    client = app.test_client()
    assert client.post("/api/accounts/orcid/pairings", headers=auth, json={}).status_code == 404
    assert client.post("/api/accounts/orcid/authorize", headers=auth, json={}).status_code == 404
    assert client.post("/api/accounts", headers=auth, json={
        "alias": "Obsolete flow", "email": "submission@example.com", "auth_method": "orcid",
    }).status_code == 400

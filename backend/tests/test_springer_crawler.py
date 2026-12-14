import json
import time
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.crawlers.springer import (
    AuthenticationError, SessionExpiredError, SpringerClient, SpringerError,
    UnexpectedPageError, parse_submission_detail, parse_submissions_list,
)

FIXTURES = Path(__file__).parent / "fixtures" / "springer"


def fixture(name):
    return (FIXTURES / (name + ".html")).read_text()


def test_har_cards_details_and_javascript():
    cards = parse_submissions_list(fixture("submissions"))
    assert len(cards) == 4
    assert cards[0]["version"] == "v.1.0"
    assert cards[0]["journal_title"] == "User Modeling and User-Adapted Interaction"
    assert cards[0]["status_title"] == "Your submission is in peer review"
    detail = parse_submission_detail(fixture("detail"))
    assert len(detail["histories"]) == 8
    assert detail["histories"][0] == ("Submission received", "08 May 2026")
    assert [detail[key] for key in ("reviewers_invited", "reviewers_accepted", "reports_received")] == ["more than 10", "4", "1"]
    html = r"""SN.context.journalTitle = 'J\u00f6urnal\'s \x41 \uD83D\uDE00'; <h1 data-current-step-description>Review</h1>"""
    assert parse_submission_detail(html)["journal_title"] == "Jöurnal's A 😀"


@pytest.mark.parametrize("body", ["", "<html>Service unavailable</html>", '<form id="form-email-submit"></form>'])
def test_unknown_pages_are_not_empty_snapshots(body):
    with pytest.raises(UnexpectedPageError):
        parse_submissions_list(body)
    with pytest.raises(UnexpectedPageError):
        parse_submission_detail(body)
    assert parse_submissions_list('<div class="c-submissions-list">No submissions</div>') == []


def test_local_http_two_step_sso_and_cached_replay(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    posted = []
    hops = []

    class Handler(BaseHTTPRequestHandler):
        def result(self, body="", status=200, **headers):
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name.replace("_", "-"), value)
            self.end_headers()
            self.wfile.write(body.encode())

        def do_POST(self):
            parts = urlsplit(self.path)
            form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode(), keep_blank_values=True)
            posted.append((parts.path, parse_qs(parts.query), form, self.headers["Origin"], self.headers["Referer"]))
            self.result(status=302, Location="/gateway/password" if parts.path == "/gateway" else "/hop/0")

        def do_GET(self):
            path = urlsplit(self.path).path
            if path == "/your-submissions":
                if "session=authenticated" in self.headers.get("Cookie", ""):
                    self.result(fixture("submissions"))
                else:
                    self.result(status=303, Location="/gateway?state=fixture-state")
            elif path == "/gateway":
                page = fixture("gateway").replace("</form>", '<input name="disabled" disabled>'
                                                   '<input name="noise_button" type="submit"></form>')
                self.result('<form><input name="noise" value="ignore"></form>' + page)
            elif path == "/gateway/password":
                self.result(fixture("password"))
            elif path.startswith("/hop/"):
                step = int(path.split("/")[-1])
                hops.append(step)
                if step < 17:
                    self.result(status=302, Location=f"/hop/{step + 1}")
                else:
                    self.result(status=302, Location="/your-submissions",
                                Set_Cookie="session=authenticated; Path=/; HttpOnly")
            elif path.startswith("/submission-details/"):
                self.result(fixture("detail"))
            else:
                self.result(status=404)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        first, restored = SpringerClient(base_url=base), SpringerClient(base_url=base)
        try:
            with pytest.raises(SessionExpiredError):
                first.fetch_submissions()
            first.login("reader@example.com", "a password + 中文 &")
            restored.import_cookies_json(first.export_cookies_json())
            cards = restored.fetch_submissions()
            assert len(cards) == 4 and cards[0]["detail_url"].startswith(base)
            assert len(restored.fetch_submission_details(cards[0]["submission_uuid"])["histories"]) == 8
            with pytest.raises(UnexpectedPageError, match="标识"):
                restored.fetch_submission_details(cards[1]["submission_uuid"])
        finally:
            first.close()
            restored.close()
            server.shutdown()
            thread.join()

    assert hops == list(range(18))
    email, password = posted
    assert email[0] == "/gateway" and email[1]["state"] == ["fixture-state"]
    assert email[2]["user_id"] == ["reader@example.com"] and email[2]["_csrf"] == ["fixture-_csrf"]
    assert email[2]["targetRedirectUri"] and not {"noise", "disabled", "noise_button"} & email[2].keys()
    assert email[3] == base and email[4] == base + "/gateway?state=fixture-state"
    assert password[0] == "/gateway/password" and password[1]["attributes"] == ["fixture-attributes"]
    assert password[2]["passwd"] == ["a password + 中文 &"] and password[2]["attributes"] == ["fixture-attributes"]


def test_cookie_scope_attributes_precedence_and_atomic_import():
    source, restored = SpringerClient(), SpringerClient()
    try:
        base = source.base_url
        path = base + "/submission-details/example?code=secret"
        source.jar.receive(path, [
            "p=one; Path=/submission-details; Secure; HttpOnly; Max-Age=3600; Expires=Wed, 01 Jan 2020 00:00:00 GMT",
            "root=two; Path=/; Domain=.springernature.com",
            "reject=three; Path=/; Domain=.com",
            "dead=four; Max-Age=0",
        ])
        raw = source.export_cookies_json()
        assert "secret" not in raw and "reject" not in raw and "dead" not in raw
        restored.import_cookies_json(raw)
        items = json.loads(raw)["cookies"]
        scoped = next(item for item in items if item["name"] == "p")
        assert scoped["secure"] and scoped["http_only"] and scoped["expires"] > time.time()
        assert restored.jar.request_header(path) == "p=one; root=two"
        assert restored.jar.request_header(base + "/submission-details-other") == "root=two"
        assert restored.jar.request_header("https://idp.springernature.com/") == "root=two"
        assert restored.jar.request_header("http://submission.springernature.com/submission-details") == "root=two"
        restored.jar.receive(path, ["p=old; Path=/submission-details; Max-Age=-1"])
        assert "p=" not in restored.jar.request_header(path)
        items.append({**scoped, "url": "https://untrusted.example/"})
        before = restored.export_cookies_json()
        with pytest.raises(SpringerError):
            restored.import_cookies_json(json.dumps({"version": 1, "cookies": items}))
        assert restored.export_cookies_json() == before
    finally:
        source.close()
        restored.close()


def test_cross_origin_credential_redirect_and_oauth_error_redaction():
    requests = []

    def transport(request):
        requests.append(request)
        if request.method == "GET":
            return httpx.Response(200, text=fixture("gateway"))
        return httpx.Response(307, headers={"Location": "https://idp.springernature.com/federate?code=secret"})

    client = SpringerClient(transport=httpx.MockTransport(transport))
    try:
        with pytest.raises(SpringerError, match="跨域转发"):
            client.login("reader@example.com", "fixture-password")
        assert len(requests) == 2
        assert requests[1].url.host == "submission.springernature.com"
        assert not client.allowed_url("https://idp.springernature.com:444")
        assert not client.allowed_url("http://idp.nature.com")
        assert not client.allowed_url("https://anyone@idp.springer.com")
    finally:
        client.close()

    def fail(request):
        raise httpx.ConnectError(str(request.url), request=request)

    client = SpringerClient(transport=httpx.MockTransport(fail))
    try:
        with pytest.raises(SpringerError, match="网络请求失败") as error:
            client.request("GET", client.base_url + "/callback?code=secret&state=also-secret")
        assert "secret" not in str(error.value)
    finally:
        client.close()


@pytest.mark.parametrize(("status", "body", "error"), [
    (401, "", SessionExpiredError),
    (200, "a" * ((8 << 20) + 1), SpringerError),
    (200, "<p role='alert'>Invalid credentials</p>", AuthenticationError),
])
def test_typed_responses_and_body_limit(status, body, error):
    client = SpringerClient(transport=httpx.MockTransport(lambda _: httpx.Response(status, text=body)))
    try:
        with pytest.raises(error):
            client.login("reader@example.com", "fixture-password") if error is AuthenticationError else client.fetch_submissions()
    finally:
        client.close()


def test_redirect_limit_and_cross_origin_form_action():
    seen = []

    def rotate(request):
        seen.append(request)
        return httpx.Response(302, headers={"Location": f"/hop/{len(seen)}"})

    client = SpringerClient(transport=httpx.MockTransport(rotate))
    try:
        with pytest.raises(SpringerError, match="重定向次数"):
            client.fetch_submissions()
        assert len(seen) == 36  # initial request plus the 35 allowed hops
    finally:
        client.close()

    seen.clear()

    def form(request):
        seen.append(request)
        return httpx.Response(200, text='<form action="https://idp.springernature.com/receive">'
                             '<input name="_csrf" value="csrf"><input name="user_id"></form>')

    client = SpringerClient(transport=httpx.MockTransport(form))
    try:
        with pytest.raises(UnexpectedPageError, match="表单目标"):
            client.login("reader@example.com", "fixture-password")
        assert len(seen) == 1 and seen[0].method == "GET"
    finally:
        client.close()

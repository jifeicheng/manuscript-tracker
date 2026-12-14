"""Springer-initiated ORCID login using the provider's HTTP flow."""

import json
import re
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from .springer import AuthenticationError, LIST_PATH, SessionExpiredError, SessionJar, SpringerError
from .springer import document, origin, parse_submissions_list, same_origin

ORCID = "https://orcid.org"
ORCID_AUTH = "https://auth.orcid.org"
SPRINGER_ENTRY = "https://idp-google-authenticator.nature.com/orcid/pre-auth"
SPRINGER_CALLBACK = "https://idp-external-authenticator.springernature.com/orcid/post-auth"
# The client and scope advertised by Springer's public /your-submissions flow.
SPRINGER_ORCID_CLIENT_ID = "APP-GBMYP31RJF9ISSZB"
AUTH_FAILURE_STATUSES = (400, 401, 403, 409, 422, 429)


class OrcidInteractionRequired(AuthenticationError):
    def __init__(self, reason):
        super().__init__(f"{reason}。请先在 Springer 官方投稿页用 ORCID 完成登录和授权，再回到追踪器重试")


def endpoint(url, trusted):
    return same_origin(url, trusted) and urlsplit(url).path == urlsplit(trusted).path


class OrcidFederation:
    """Extra endpoints are available only to a single Springer login attempt."""

    def __init__(self):
        self.state = None

    def allowed_url(self, url):
        try:
            origin(url)
        except ValueError:
            return False
        if any(ord(char) < 33 or char == "\\" for char in url) or urlsplit(url).fragment:
            return False
        return any(endpoint(url, trusted) for trusted in (
            SPRINGER_ENTRY, SPRINGER_CALLBACK, ORCID + "/oauth/authorize",
            ORCID_AUTH + "/userStatus.json", ORCID_AUTH + "/login", ORCID_AUTH + "/oauth2/authorize",
        ))

    def validate_url(self, url):
        if endpoint(url, ORCID + "/oauth/authorize"):
            params = parse_qs(urlsplit(url).query, keep_blank_values=True)
            states = params.get("state", [])
            if (params.get("client_id") != [SPRINGER_ORCID_CLIENT_ID]
                    or params.get("redirect_uri") != [SPRINGER_CALLBACK]
                    or params.get("response_type") != ["code"]
                    or params.get("scope") != ["/read-limited"]
                    or len(states) != 1 or not states[0]
                    or (self.state is not None and states[0] != self.state)):
                raise SpringerError("Springer 返回了无法验证的 ORCID 授权请求")
            self.state = states[0]
        if endpoint(url, SPRINGER_CALLBACK):
            params = parse_qs(urlsplit(url).query, keep_blank_values=True)
            if self.state is None or params.get("state") != [self.state]:
                raise SpringerError("Springer ORCID 回调状态不匹配")
            codes = params.get("code", [])
            if len(codes) != 1 or not codes[0] or "error" in params:
                raise OrcidInteractionRequired("ORCID 尚未签发授权码")


def json_object(page):
    try:
        data = json.loads(page.body)
    except ValueError:
        raise OrcidInteractionRequired("ORCID 要求在网页中继续验证") from None
    if not isinstance(data, dict):
        raise OrcidInteractionRequired("ORCID 返回了无法识别的登录响应")
    return data


def verify_submission_page(client, page):
    if not same_origin(page.url, client.base_url) or urlsplit(page.url).path != LIST_PATH:
        raise OrcidInteractionRequired("Springer 要求完成账号关联或其他验证")
    parse_submissions_list(page.body, client.base_url)


def login_orcid(client, username, password):
    """Sign in to ORCID and approve verified Springer Nature /read-limited consent."""
    previous_jar = client.jar
    client.jar = SessionJar(client.allowed_url)
    try:
        authorize_session(client, username, password)
    except Exception:
        client.jar = previous_jar
        raise
    # Persist only cookies belonging to the Springer polling origins.
    client.jar.entries = {
        key: item for key, item in client.jar.entries.items() if client.allowed_url(item["url"])
    }


def extract_xsrf(client, url, missing_message):
    csrf = SimpleCookie(client.jar.request_header(url)).get("AUTH-XSRF-TOKEN")
    if csrf is None or not csrf.value:
        raise OrcidInteractionRequired(missing_message)
    return unquote(csrf.value)


def parse_scopes(value):
    if isinstance(value, str):
        return [item for item in value.split() if item]
    if isinstance(value, list):
        items = []
        for item in value:
            if isinstance(item, str) and item.strip():
                items.append(item.strip())
            elif isinstance(item, dict) and isinstance(item.get("value"), str) and item["value"].strip():
                items.append(item["value"].strip())
            else:
                return []
        return items
    return []


def error_code(body):
    try:
        data = json.loads(body)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    for key in ("error", "error_code", "errorCode"):
        value = data.get(key)
        if isinstance(value, str):
            cleaned = value.strip()
            if re.fullmatch(r"[A-Za-z0-9._-]{1,64}", cleaned):
                return cleaned
    return ""


def is_skip_authorization(value):
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def safe_flag_hint(value):
    if value is None or isinstance(value, bool):
        return repr(value)
    if isinstance(value, str) and value.strip().lower() in {"true", "false", ""}:
        return repr(value.strip())
    return f"<{type(value).__name__}>"


def approve_consent(client, federation, authorize_url, api_headers, consent):
    """Submit consent approval to auth.orcid.org only for verified Springer /read-limited requests."""
    client_id = consent.get("clientId") or consent.get("client_id")
    scopes = parse_scopes(consent.get("scopes") if consent.get("scopes") is not None else consent.get("scope"))
    consent_state = consent.get("state") or consent.get("oauthState")
    if (client_id and client_id != SPRINGER_ORCID_CLIENT_ID) or (scopes and scopes != ["/read-limited"]):
        raise SpringerError("ORCID 返回了无法验证的 Springer 授权请求")
    if (client_id != SPRINGER_ORCID_CLIENT_ID or scopes != ["/read-limited"]
            or not isinstance(consent_state, str) or not consent_state.strip()):
        missing = []
        if client_id != SPRINGER_ORCID_CLIENT_ID:
            missing.append("clientId")
        if scopes != ["/read-limited"]:
            missing.append("scopes")
        if not isinstance(consent_state, str) or not consent_state.strip():
            missing.append("state")
        keys = ", ".join(
            sorted(k for k in consent if isinstance(k, str) and re.fullmatch(r"[A-Za-z0-9._-]{1,64}", k))[:12]
        )
        hint = (
            f"，skip_authorization={safe_flag_hint(consent['skip_authorization'])}"
            if "skip_authorization" in consent else ""
        )
        raise OrcidInteractionRequired(
            f"ORCID 要求确认授权（缺少 {'/'.join(missing)}，返回字段: {keys or '空'}{hint}）"
        )

    xsrf = extract_xsrf(client, authorize_url, "ORCID 未提供授权确认所需的安全令牌")
    approve_page = client.request_page(
        "POST", authorize_url, referer=ORCID + "/", federation=federation, follow_redirects=False,
        extra_headers={**api_headers, "x-xsrf-token": xsrf},
        form=[("client_id", SPRINGER_ORCID_CLIENT_ID), ("state", consent_state),
              *[("scope", scope) for scope in scopes]],
        response_statuses=AUTH_FAILURE_STATUSES + (200, 201, 204, 301, 302, 303),
    )
    err = error_code(approve_page.body)
    if approve_page.status in AUTH_FAILURE_STATUSES:
        raise OrcidInteractionRequired(
            f"ORCID 拒绝自动确认授权（{err}）" if err else f"ORCID 拒绝自动确认授权（HTTP {approve_page.status}）"
        )
    if err:
        raise OrcidInteractionRequired(f"ORCID 授权确认失败（{err}）")
    callback = approve_page.headers.get("location")
    if not callback and approve_page.body.strip():
        try:
            data = json.loads(approve_page.body)
        except ValueError:
            data = None
        if isinstance(data, dict):
            callback = data.get("redirect_url") or data.get("uri")
    if not isinstance(callback, str) or not callback:
        raise SpringerError("ORCID 返回了无法验证的 Springer 回调")
    return callback


def authorize_session(client, username, password):
    federation = OrcidFederation()
    try:
        start = client.request_page("GET", client.base_url + LIST_PATH)
        if same_origin(start.url, client.base_url) and urlsplit(start.url).path == LIST_PATH:
            parse_submissions_list(start.body, client.base_url)
            return
        for link in document(start.body).select("a[href*='/orcid/pre-auth']"):
            try:
                target = urljoin(start.url, link["href"])
            except ValueError:
                continue
            if federation.allowed_url(target) and endpoint(target, SPRINGER_ENTRY):
                break
        else:
            raise OrcidInteractionRequired("当前 Springer 登录页没有可验证的 ORCID 入口")

        authorize_page = client.request_page("GET", target, federation=federation,
                                             response_statuses=(403, 429, 503))
        if authorize_page.status != 200:
            raise OrcidInteractionRequired("ORCID 暂时拒绝了自动登录")
        if not endpoint(authorize_page.url, ORCID + "/oauth/authorize") or federation.state is None:
            raise OrcidInteractionRequired("Springer 未进入预期的 ORCID 授权页")

        api_headers = {"Accept": "application/json", "Origin": ORCID}
        status_page = client.request_page("GET", ORCID_AUTH + "/userStatus.json", referer=ORCID + "/",
                                          federation=federation, extra_headers=api_headers,
                                          response_statuses=AUTH_FAILURE_STATUSES)
        if status_page.status != 200:
            raise OrcidInteractionRequired("ORCID 要求额外的登录验证")
        login_url = ORCID_AUTH + "/login"
        xsrf = extract_xsrf(client, login_url, "ORCID 未提供登录所需的安全令牌")
        login_page = client.request_page(
            "POST", login_url, referer=ORCID + "/", federation=federation, follow_redirects=False,
            extra_headers={**api_headers, "x-xsrf-token": xsrf,
                           "orcid-original-request": authorize_page.url},
            form=[("username", username), ("password", password), ("oauthRequest", "true")],
            response_statuses=AUTH_FAILURE_STATUSES + (301, 302, 303, 307, 308),
        )
        if login_page.status in (301, 302, 303, 307, 308):
            raise SpringerError("ORCID 返回了无法验证的登录响应")
        if login_page.status in (403, 429):
            raise OrcidInteractionRequired("ORCID 要求额外的登录验证")
        signed_in = json_object(login_page)
        if signed_in.get("verificationCodeRequired"):
            raise OrcidInteractionRequired("ORCID 要求双重验证")
        if signed_in.get("passwordResetRequired") or signed_in.get("unclaimed"):
            raise OrcidInteractionRequired("ORCID 要求更新或确认账号")
        if signed_in.get("success") is not True:
            raise AuthenticationError("ORCID 登录失败，请检查 ORCID 账号和密码")

        authorize_url = ORCID_AUTH + "/oauth2/authorize"
        consent_page = client.request_page(
            "GET", authorize_url + "?" + urlsplit(authorize_page.url).query,
            referer=ORCID + "/", federation=federation, extra_headers=api_headers,
            response_statuses=AUTH_FAILURE_STATUSES,
        )
        if endpoint(consent_page.url, client.base_url + LIST_PATH):
            verify_submission_page(client, consent_page)
            return
        if consent_page.status in AUTH_FAILURE_STATUSES:
            err = error_code(consent_page.body)
            raise OrcidInteractionRequired(
                f"ORCID 授权请求被拒绝（{err}）" if err else f"ORCID 授权请求失败（HTTP {consent_page.status}）"
            )
        consent = json_object(consent_page)
        if err := error_code(consent_page.body):
            raise OrcidInteractionRequired(f"ORCID 授权返回错误（{err}）")
        if is_skip_authorization(consent.get("skip_authorization")):
            callback = consent.get("redirect_url")
            if not isinstance(callback, str) or not callback:
                raise SpringerError("ORCID 返回了无法验证的 Springer 回调")
        else:
            callback = approve_consent(client, federation, authorize_url, api_headers, consent)
        if not federation.allowed_url(callback) or not endpoint(callback, SPRINGER_CALLBACK):
            raise SpringerError("ORCID 返回了无法验证的 Springer 回调")
        federation.validate_url(callback)
        final = client.request_page("GET", callback, federation=federation)
        verify_submission_page(client, final)
    except SessionExpiredError:
        raise OrcidInteractionRequired("Springer 未建立可用的投稿会话") from None

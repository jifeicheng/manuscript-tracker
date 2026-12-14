from contextlib import closing
import ipaddress
import json
import math
import re
import time
from typing import NamedTuple
from email.utils import parsedate_to_datetime
from http.cookies import CookieError, SimpleCookie
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup
from publicsuffixlist import PublicSuffixList

from ..config import AppError, validate_proxy

BASE_URL = "https://submission.springernature.com"
SSO_HOSTS = {
    "submission.springernature.com", "idp.springernature.com",
    "idp-personal-authenticator.springernature.com", "idp.nature.com", "idp.springer.com",
}
MAX_REDIRECTS = 35
MAX_PAGE_SIZE = 8 << 20
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/133.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}
DETAIL_PREFIX = "/submission-details/"
LIST_PATH = "/your-submissions"
LIST_LINK = "a[data-test='submission-details-link']"
LOGIN_FORMS = "#form-email-submit, #form-password-submit, input[name='user_id'], input[name='passwd']"
AUTH_ALERT = ".eds-c-error-message, .c-message, [role='alert']"
PSL = PublicSuffixList()


class SpringerError(AppError):
    def __init__(self, message="Springer 请求失败"):
        super().__init__(message, 502)


class UnexpectedPageError(SpringerError):
    def __init__(self, message="Springer 返回了无法识别的页面"):
        super().__init__(message)


class AuthenticationError(AppError):
    def __init__(self, message="Springer 登录失败，请检查账号凭据"):
        super().__init__(message, 400)


class SessionExpiredError(SpringerError):
    def __init__(self):
        super().__init__("Springer 登录会话已过期")


def origin(url):
    parts = urlsplit(url)
    if not parts.hostname or parts.username is not None or parts.password is not None:
        raise ValueError
    port = parts.port
    if port is None:
        port = {"https": 443, "http": 80}.get(parts.scheme)
    return parts.scheme, parts.hostname, port


def same_origin(left, right):
    try:
        return origin(left) == origin(right)
    except ValueError:
        return False


def document(html):
    return BeautifulSoup(html, "lxml")


def normalized(node):
    return " ".join(node.get_text().split()) if node else ""


def list_page(doc):
    return doc.select_one(f".c-submissions-list, {LIST_LINK}") is not None and not doc.select_one(LOGIN_FORMS)


def valid_id(value):
    return value and value not in {".", ".."} and len(value) <= 64 and not re.search(r"[/\\?#\s\x00-\x1f\x7f]", value)


def parse_submissions_list(html, base_url=BASE_URL):
    doc = document(html)
    if not list_page(doc):
        raise UnexpectedPageError("Springer 投稿列表页面缺少预期结构")
    results = {}
    for link in doc.select(LIST_LINK):
        href = link.get("href", "")
        try:
            url = urljoin(base_url, href)
            path = unquote(urlsplit(url).path)
        except ValueError:
            raise UnexpectedPageError("Springer 稿件详情链接无效") from None
        if (not same_origin(url, base_url) or not path.startswith(DETAIL_PREFIX)
                or any(char in href for char in "\\\r\n\t")):
            raise UnexpectedPageError("Springer 稿件详情链接无效")
        uuid = path[len(DETAIL_PREFIX):].rstrip("/")
        if not valid_id(uuid):
            raise UnexpectedPageError("Springer 稿件标识无效")
        if uuid in results:
            continue
        parent = next((ancestor for ancestor in link.parents if "submission-item" in ancestor.get("class", [])), None)
        parent = parent or link.find_parent(["li", "article"]) or link.find_parent(["section", "div"]) or link
        results[uuid] = {
            "submission_uuid": uuid,
            "title": normalized(parent.select_one("[data-test='submission-title'], h3, h2"))
                     or link.get("aria-label", "").removeprefix("View submission details ").strip(),
            "version": normalized(parent.select_one("[data-test='submission-version']")),
            "journal_title": normalized(parent.select_one("[data-test='journal-title']")),
            "status_title": normalized(parent.select_one("[data-test='submission-status-title']")),
            "detail_url": url,
        }
    if not results and doc.select_one(".submission-item"):
        raise UnexpectedPageError("Springer 投稿卡片缺少详情链接")
    return list(results.values())


CONTEXT = re.compile(r"""SN\.context\.(journalTitle|journalId|latestStage|submissionId)\s*=\s*("(?:\\[\s\S]|[^"\\])*"|'(?:\\[\s\S]|[^'\\])*')""")
JS_ESCAPE = re.compile(r"\\(u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])")
JS_CONTROLS = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "v": "\v", "0": "\0",
               "\r": "", "\n": "", "\r\n": "", "\u2028": "", "\u2029": ""}
CONTEXT_FIELDS = {"journalTitle": "journal_title", "journalId": "journal_id",
                  "latestStage": "current_stage", "submissionId": "submission_uuid"}
METRIC_PATTERNS = {
    "reviewers_invited": re.compile(r"invited\s+(.*?)\s+reviewer", re.I),
    "reviewers_accepted": re.compile(r"(\d+)\s+reviewer(?:\(s\)|s)?\s+that\s+have\s+accepted", re.I),
    "reports_received": re.compile(r"received\s+(\d+)\s+reviewer\s+report", re.I),
}


def js_string(quoted):
    def replace(match):
        escape = match[1]
        if escape.startswith("u{"):
            return chr(int(escape[2:-1], 16))
        if len(escape) > 1 and escape[0] in "ux":
            return chr(int(escape[1:], 16))
        if escape in {"x", "u"}:
            raise ValueError
        return JS_CONTROLS.get(escape, escape)

    value = JS_ESCAPE.sub(replace, quoted[1:-1])
    return value.encode("utf-16", "surrogatepass").decode("utf-16")


def parse_submission_detail(html):
    doc = document(html)
    try:
        result = {CONTEXT_FIELDS[key]: js_string(value) for key, value in CONTEXT.findall(html)}
    except (ValueError, OverflowError):
        raise UnexpectedPageError("Springer 详情包含无效的稿件上下文") from None
    result["step_description"] = normalized(doc.select_one("[data-current-step-description]"))
    if doc.select_one(LOGIN_FORMS) or not (result.get("submission_uuid") or result["step_description"]):
        raise UnexpectedPageError("Springer 稿件详情缺少预期结构")
    for item in doc.select("[data-test='current-status-information-box-text']"):
        value = normalized(item)
        for key, pattern in METRIC_PATTERNS.items():
            if match := pattern.search(value):
                result[key] = match[1]
    result["histories"] = []
    for item in doc.select(".c-details-history__list li"):
        if event := normalized(item.select_one(".c-details-history__description-text")):
            result["histories"].append((event, normalized(item.select_one("time"))))
    return result


def login_form(doc, page, field):
    anchor = doc.select_one(f"input[name='{field}']")
    form = anchor.find_parent("form") if anchor else None
    if form is None:
        anchor = doc.select_one("input[name='_csrf']")
        form = anchor.find_parent("form") if anchor else None
    if form is None:
        raise UnexpectedPageError("Springer 登录表单缺失")
    fields = [
        (item["name"], item.get("value", ""))
        for item in form.select("input[name]")
        if not item.has_attr("disabled")
        and item.get("type", "").lower() not in {"submit", "button", "checkbox", "radio"}
    ]
    if not next((value.strip() for name, value in fields if name == "_csrf"), ""):
        raise UnexpectedPageError("Springer 登录表单缺少 CSRF 字段")
    try:
        action = form.get("action", "")
        target = urljoin(page, action)
        if not same_origin(page, target) or any(char in action for char in "\\\r\n\t"):
            raise ValueError
    except ValueError:
        raise UnexpectedPageError("Springer 登录表单目标无效") from None
    return target, [(name, value) for name, value in fields if name != field]


def domain_matches(host, domain):
    return host == domain or host.endswith("." + domain)


def cookie_domain(url, domain):
    host = urlsplit(url).hostname
    domain = domain.lower().removeprefix(".")
    if not domain:
        return "", host
    try:
        ipaddress.ip_address(host)
        return ("", host) if domain == host else None
    except ValueError:
        if not domain_matches(host, domain):
            return None
        if PSL.publicsuffix(domain) == domain:
            return ("", host) if domain == host else None
        return domain, domain


def cookie_path_matches(request_path, cookie_path):
    return request_path == cookie_path or request_path.startswith(
        cookie_path if cookie_path.endswith("/") else cookie_path + "/"
    )


class SessionJar:
    def __init__(self, allowed_url):
        self.allowed_url = allowed_url
        self.entries = {}

    def set_cookie(self, url, morsel):
        parts = urlsplit(url)
        path = morsel["path"]
        if not path.startswith("/"):
            path = parts.path.rpartition("/")[0] or "/"
        if not (scope := cookie_domain(url, morsel["domain"])):
            return
        domain, host = scope
        now = time.time()
        expires = None
        if re.fullmatch(r"-?\d{1,20}", morsel["max-age"]):
            expires = now + int(morsel["max-age"])
        elif morsel["expires"]:
            try:
                expires = parsedate_to_datetime(morsel["expires"]).timestamp()
            except (ValueError, TypeError, OverflowError, OSError):
                pass
        key = host, path, morsel.key
        if expires is not None and expires <= now:
            self.entries.pop(key, None)
            return
        self.entries[key] = {
            "url": urlunsplit((parts.scheme, parts.netloc, path, "", "")),
            "name": morsel.key, "value": morsel.value, "domain": domain, "path": path, "expires": expires,
            "secure": bool(morsel["secure"]), "http_only": bool(morsel["httponly"]),
        }

    def receive(self, url, headers):
        for header in headers:
            cookie = SimpleCookie()
            try:
                cookie.load(header)
            except CookieError:
                continue
            for morsel in cookie.values():
                self.set_cookie(url, morsel)

    def prune(self):
        now = time.time()
        for key, item in list(self.entries.items()):
            if item["expires"] is not None and item["expires"] <= now:
                del self.entries[key]

    def request_header(self, url):
        self.prune()
        parts = urlsplit(url)
        pairs = []
        for (_, path, name), item in self.entries.items():
            domain = item["domain"]
            matches = domain_matches(parts.hostname, domain) if domain else parts.hostname == urlsplit(item["url"]).hostname
            if matches and cookie_path_matches(parts.path or "/", path) and (not item["secure"] or parts.scheme == "https"):
                cookie = SimpleCookie()
                cookie[name] = item["value"]
                pairs.append((len(path), name + "=" + cookie[name].coded_value))
        return "; ".join(pair for _, pair in sorted(pairs, key=lambda pair: -pair[0]))

    def export_json(self):
        self.prune()
        return json.dumps({"version": 1, "cookies": [self.entries[key] for key in sorted(self.entries)]})

    def import_json(self, raw):
        pending = {}
        try:
            payload = json.loads(raw)
            if type(payload["version"]) is not int or payload["version"] != 1 or not isinstance(payload["cookies"], list):
                raise ValueError
            for item in payload["cookies"]:
                url, name, value, domain, path = (item[key] for key in ("url", "name", "value", "domain", "path"))
                if not all(isinstance(part, str) for part in (url, name, value, domain, path)):
                    raise ValueError
                if not self.allowed_url(url) or not path.startswith("/") or not name:
                    raise ValueError
                if any(ord(char) < 32 or ord(char) == 127 for char in path + value):
                    raise ValueError
                cookie = SimpleCookie()
                cookie[name] = value
                scope = cookie_domain(url, domain)
                expires = item["expires"]
                if (scope is None or (expires is not None and
                                      (type(expires) not in (int, float) or not math.isfinite(expires)))
                        or type(item["secure"]) is not bool or type(item["http_only"]) is not bool):
                    raise ValueError
                parts = urlsplit(url)
                pending[scope[1], path, name] = {
                    "url": urlunsplit((parts.scheme, parts.netloc, path, "", "")),
                    "name": name, "value": value, "domain": scope[0], "path": path, "expires": expires,
                    "secure": item["secure"], "http_only": item["http_only"],
                }
        except (KeyError, ValueError, OverflowError, TypeError, CookieError):
            raise SpringerError("Springer 会话缓存格式无效") from None
        self.entries.update(pending)
        self.prune()


class HttpPage(NamedTuple):
    url: str
    body: str
    status: int
    headers: httpx.Headers


class SpringerClient:
    def __init__(self, proxy_url="", base_url=BASE_URL, *, transport=None):
        self.base_url = base_url.rstrip("/")
        self.jar = SessionJar(self.allowed_url)
        self.client = httpx.Client(proxy=validate_proxy(proxy_url) or None, timeout=60,
                                   follow_redirects=False, transport=transport,
                                   limits=httpx.Limits(max_keepalive_connections=10, keepalive_expiry=30))

    def close(self):
        self.client.close()

    def allowed_url(self, url):
        try:
            scheme, host, port = origin(url)
            return (not any(ord(char) < 33 or char == "\\" for char in url)
                    and (same_origin(url, self.base_url) or (scheme == "https" and port == 443 and host in SSO_HOSTS)))
        except ValueError:
            return False

    def export_cookies_json(self):
        return self.jar.export_json()

    def import_cookies_json(self, raw):
        self.jar.import_json(raw)

    def request(self, method, url, *, referer="", form=None):
        page = self.request_page(method, url, referer=referer, form=form)
        return page.url, page.body

    def request_page(self, method, url, *, referer="", form=None, federation=None, extra_headers=None,
                     response_statuses=(), follow_redirects=True):
        credentials = form is not None
        content = urlencode(form).encode() if credentials else None
        deadline = time.monotonic() + 60
        for hop in range(MAX_REDIRECTS + 1):
            if not self.allowed_url(url) and not (federation and federation.allowed_url(url)):
                raise SpringerError("Springer 请求目标不在允许的域名范围内")
            if federation:
                federation.validate_url(url)
            headers = HEADERS.copy()
            if referer:
                headers["Referer"] = referer
            if content is not None:
                parts = urlsplit(referer)
                headers["Origin"] = f"{parts.scheme}://{parts.netloc}"
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            headers.update(extra_headers or {})
            if cookie := self.jar.request_header(url):
                headers["Cookie"] = cookie
            timeout = deadline - time.monotonic()
            if timeout <= 0:
                raise SpringerError("Springer 请求超时")
            try:
                request = httpx.Request(method, url, headers=headers, content=content,
                                        extensions={"timeout": httpx.Timeout(timeout).as_dict()})
                with closing(self.client.send(request, stream=True)) as response:
                    self.jar.receive(url, response.headers.get_list("set-cookie"))
                    self.client.cookies.clear()
                    status = response.status_code
                    location = response.headers.get("location")
                    if status in (301, 302, 303, 307, 308) and location and follow_redirects:
                        if hop == MAX_REDIRECTS:
                            raise SpringerError("Springer 重定向次数超出限制")
                        target = urljoin(url, location)
                        if not self.allowed_url(target) and not (federation and federation.allowed_url(target)):
                            raise SpringerError("Springer 重定向目标不在允许的域名范围内")
                        if status in (307, 308) and credentials and (
                            not same_origin(url, target) or (federation and urlsplit(url).path != urlsplit(target).path)
                        ):
                            raise SpringerError("Springer 拒绝跨域转发登录凭据")
                        if status in (301, 302, 303):
                            method, content, credentials = "GET", None, False
                        # Do not leak OAuth query strings through redirects.
                        if not same_origin(url, target):
                            referer = ""
                        extra_headers = None
                        url = target
                        continue
                    if status == 401 and status not in response_statuses:
                        raise SessionExpiredError()
                    if status != 200 and status not in response_statuses:
                        raise SpringerError(f"Springer HTTP {status}")
                    body = bytearray()
                    for chunk in response.iter_bytes(chunk_size=65536):
                        if time.monotonic() > deadline:
                            raise SpringerError("Springer 请求超时")
                        if len(body) + len(chunk) > MAX_PAGE_SIZE:
                            raise SpringerError("Springer 页面超过 8 MB")
                        body.extend(chunk)
                    return HttpPage(url, body.decode(response.encoding or "utf-8", errors="replace"),
                                    status, response.headers)
            except httpx.TimeoutException:
                raise SpringerError("Springer 请求超时") from None
            except (httpx.HTTPError, httpx.InvalidURL, ValueError, LookupError):
                raise SpringerError("Springer 网络请求失败") from None
            # The response stream is closed before following the next hop.
        raise SpringerError("Springer 重定向次数超出限制")

    def login(self, email, password):
        def authenticated(url, doc):
            return same_origin(url, self.base_url) and urlsplit(url).path == LIST_PATH and list_page(doc)

        def auth_error(doc):
            alert = normalized(doc.select_one(AUTH_ALERT))
            # Upstream alerts may echo submitted values or links.
            for value in (password, email):
                if value:
                    alert = alert.replace(value, "•••")
            alert = re.sub(r"https?://\S+|\S*[?&](?:state|code)=\S+", "[链接已省略]", alert)
            return AuthenticationError(f"Springer 登录失败：{alert[:300]}" if alert else "Springer 登录失败，请检查账号凭据")

        try:
            url, body = self.request("GET", self.base_url + LIST_PATH)
            doc = document(body)
            for field, value in (("user_id", email), ("passwd", password)):
                if authenticated(url, doc):
                    return
                try:
                    action, form = login_form(doc, url, field)
                except UnexpectedPageError:
                    if doc.select_one(AUTH_ALERT):
                        raise auth_error(doc) from None
                    raise
                url, body = self.request("POST", action, referer=url, form=[*form, (field, value)])
                doc = document(body)
        except SessionExpiredError:
            raise AuthenticationError() from None
        if authenticated(url, doc):
            return
        if "/gateway" in urlsplit(url).path or doc.select_one(AUTH_ALERT):
            raise auth_error(doc)
        raise UnexpectedPageError("Springer 登录后未返回有效投稿列表")

    def fetch(self, path):
        url, body = self.request("GET", self.base_url + path, referer=self.base_url + LIST_PATH)
        parts = urlsplit(url)
        if "/gateway" in parts.path or parts.hostname.startswith("idp"):
            raise SessionExpiredError()
        if not same_origin(url, self.base_url) or unquote(parts.path) != unquote(path) or document(body).select_one(LOGIN_FORMS):
            raise UnexpectedPageError()
        return body

    def fetch_submissions(self):
        return parse_submissions_list(self.fetch(LIST_PATH), self.base_url)

    def fetch_submission_details(self, uuid):
        if not valid_id(uuid):
            raise UnexpectedPageError("Springer 稿件标识无效")
        detail = parse_submission_detail(self.fetch(DETAIL_PREFIX + quote(uuid, safe="")))
        if detail.get("submission_uuid") not in (None, "", uuid):
            raise UnexpectedPageError("Springer 返回的稿件标识与请求不符")
        return {**detail, "submission_uuid": uuid}

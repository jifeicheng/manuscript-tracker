import re

import httpx

from ..config import AppError, validate_proxy

ELSEVIER_API_BASE = "https://tnlkuelk67.execute-api.us-east-1.amazonaws.com/tracker"
OFFICIAL_ORIGIN = "https://track.authorhub.elsevier.com"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
)
ELSEVIER_STATUS_MAP = {
    1: "Submitted to Journal", 2: "With Editor", 3: "Under Review",
    4: "Required Reviews Completed", 5: "Decision in Process", 6: "Revise",
    7: "Completed - Accepted", 8: "Completed - Rejected", 29: "Decision in Process",
}
STATUS_LABELS = {str(code): label for code, label in ELSEVIER_STATUS_MAP.items()}
UUID_PATTERN = re.compile(r"(?<![0-9a-f])[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?![0-9a-f])", re.I)


def extract_uuid(value):
    match = UUID_PATTERN.search(value)
    if not match:
        raise AppError("请粘贴含有效 UUID 的 Elsevier 链接或填写 UUID")
    return match[0].lower()


def official_url(uuid):
    return f"{OFFICIAL_ORIGIN}/?uuid={uuid}"


def status_label(value):
    if (value or "").casefold() in {"ur", "under review"}:
        return ELSEVIER_STATUS_MAP[3]
    return STATUS_LABELS.get(value, value)


def field(data, *paths):
    for path in paths:
        value = data
        for key in path.split("."):
            value = value.get(key) if isinstance(value, dict) else None
        if isinstance(value, (int, float, str)) and not isinstance(value, bool):
            if cleaned := str(value).strip():
                return cleaned
    return ""


def parse_elsevier_response(data):
    if not isinstance(data, dict):
        raise AppError("Elsevier 返回了无法识别的数据")
    status = field(data, "Status", "status", "currentStatus", "reviewStatus", "state", "trackingStatus")
    result = {
        "title": field(data, "ManuscriptTitle", "manuscriptTitle", "title", "articleTitle",
                       "manuscript.title", "articleInfo.title", "submission.title"),
        "journal_title": field(data, "JournalName", "journalTitle", "journalName", "journal",
                               "manuscript.journalName", "articleInfo.journalTitle"),
        "status_title": status_label(status),
        "raw": data,
    }
    for name, official, count, flat, short in (
        ("reviewers_invited", "ReviewInvitationsSent", "invitedReviewersCount", "invitedCount", "invited"),
        ("reviewers_accepted", "ReviewInvitationsAccepted", "acceptedReviewersCount", "acceptedCount", "accepted"),
        ("reports_received", "ReviewsCompleted", "completedReviewsCount", "completedCount", "completed"),
    ):
        camel = official[0].lower() + official[1:]
        result[name] = field(data, *(f"{root}.{key}" for root in ("ReviewSummary", "reviewSummary", "reviewProgress")
                                      for key in (official, camel, count)), count, flat, short)
    lists = [data[key] for key in ("events", "timeline", "milestones", "Events", "Timeline", "Milestones")
             if isinstance(data.get(key), list)]
    events = next((items for items in lists if items), [])
    result["events_count"] = len(events) if lists else None
    result["histories"] = []
    for event in events:
        if isinstance(event, dict):
            description = field(event, "event_text", "eventText", "EventText", "description", "Description",
                                "title", "Title", "name", "Name", "text", "Text", "status", "Status", "event", "Event")
            date = field(event, "event_date", "eventDate", "EventDate", "date", "Date",
                         "timestamp", "Timestamp", "time", "Time")
        else:
            description, date = (event.strip() if isinstance(event, str) else ""), ""
        if description:
            result["histories"].append((description, date))
    return result


def fetch_elsevier(uuid, proxy_url=""):
    uuid = extract_uuid(uuid)
    link = official_url(uuid)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Origin": OFFICIAL_ORIGIN,
        "Referer": link,
    }
    try:
        with httpx.Client(proxy=validate_proxy(proxy_url) or None, timeout=25, follow_redirects=True) as client:
            response = client.get(f"{ELSEVIER_API_BASE}/{uuid}", headers=headers)
        if response.status_code == 404:
            raise AppError("找不到该稿件，请确认 UUID 是否正确或已失效")
        if response.status_code != 200:
            raise AppError(f"Elsevier API 返回错误状态码 {response.status_code}")
        return {**parse_elsevier_response(response.json()), "detail_url": link}
    except httpx.TimeoutException:
        raise AppError("请求超时，Elsevier 服务未在规定时间内响应") from None
    except httpx.HTTPError:
        raise AppError("Elsevier 网络请求失败") from None
    except ValueError:
        raise AppError("Elsevier 返回了无效的 JSON") from None

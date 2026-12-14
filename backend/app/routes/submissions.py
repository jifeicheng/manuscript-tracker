from datetime import datetime

from flask import Blueprint, request
from sqlalchemy import func, or_, select

from ..i18n import jsonify
from ..config import AppError, SQLITE_INTEGER_MAX
from ..crawlers.elsevier import extract_uuid, official_url, status_label
from ..database import now, timestamp
from ..models import CheckLog, SpringerAccount, Submission, SubmissionHistory
from ..security import require_auth
from ..services.mailer import validated_recipients
from ..services.sync_engine import replan, setting
from .common import boolean, db, integer, mailer, payload, row_json, string, sync

bp = Blueprint("submissions", __name__)
FIELDS = (
    "id", "platform", "account_id", "submission_uuid", "title", "journal_title", "journal_id", "version",
    "status_title", "current_stage", "step_description", "reviewers_invited", "reviewers_accepted", "reports_received",
    "detail_url", "notify_emails", "custom_title", "custom_journal_title", "interval_minutes", "is_active",
    "next_check_at", "last_events_count", "last_error", "last_checked_at", "created_at", "updated_at",
)
PLATFORMS = {"elsevier", "springer"}
REVIEW_METRIC_FIELDS = ("reviewers_invited", "reviewers_accepted", "reports_received")


def get_submission(session, submission_id):
    row = session.get(Submission, submission_id)
    if row is None:
        raise AppError("稿件不存在", 404)
    return row


def public(row, alias=""):
    result = row_json(row, *FIELDS)
    result["official_title"] = row.title
    result["official_journal_title"] = row.journal_title
    result["title"] = row.custom_title or row.title
    result["journal_title"] = row.custom_journal_title or row.journal_title
    result["account_alias"] = alias or ""
    if row.platform == "elsevier":
        result["status_title"] = status_label(row.status_title)
        result["current_stage"] = result["status_title"] or row.current_stage
    return result


def submission_json(session, row):
    account = session.get(SpringerAccount, row.account_id) if row.account_id else None
    return public(row, account.alias if account else "")


def sort_date(value):
    for fmt in ("%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def elsevier_status_history(session, submission_id):
    checks = session.execute(select(
        CheckLog.id, CheckLog.checked_at, CheckLog.status_title,
        CheckLog.reviewers_invited, CheckLog.reviewers_accepted, CheckLog.reports_received,
    ).where(
        CheckLog.submission_id == submission_id, CheckLog.is_success.is_(True), CheckLog.status_title != "",
    ).order_by(CheckLog.checked_at, CheckLog.id))
    history = []
    previous = None
    for check in checks:
        status = status_label(check.status_title)
        metrics = row_json(check, *REVIEW_METRIC_FIELDS) if status == "Under Review" else None
        state = (status, metrics)
        if state == previous:
            continue
        entry = {"id": check.id, "detected_at": timestamp(check.checked_at), "status_title": status}
        if metrics is not None:
            entry["review_metrics"] = metrics
        history.append(entry)
        previous = state
    return history[::-1]


@bp.get("/submissions")
@require_auth
def list_submissions():
    platform = request.args.get("platform", "")
    if platform and platform not in PLATFORMS:
        raise AppError("稿件平台无效")
    query_text = request.args.get("q", "").strip()
    received = select(SubmissionHistory.event_date).where(
        SubmissionHistory.submission_id == Submission.id,
        func.lower(SubmissionHistory.event_text) == "submission received"
    ).order_by(SubmissionHistory.id).limit(1).scalar_subquery()
    query = select(Submission, SpringerAccount.alias, received).outerjoin(SpringerAccount)
    if platform:
        query = query.where(Submission.platform == platform)
    if query_text:
        query = query.where(or_(*(field.icontains(query_text, autoescape=True) for field in (
            Submission.title, Submission.custom_title, Submission.journal_title, Submission.custom_journal_title,
            Submission.submission_uuid, Submission.status_title, SpringerAccount.alias,
        ))))
    with db().read() as session:
        items = [(row, alias, sort_date(date or "")) for row, alias, date in session.execute(query)]
        items.sort(key=lambda item: (item[2] is not None, item[2] or item[0].created_at, item[0].id), reverse=True)
        return jsonify([public(row, alias) for row, alias, _ in items])


@bp.get("/submissions/<int:submission_id>")
@require_auth
def detail(submission_id):
    with db().read() as session:
        row = get_submission(session, submission_id)
        histories = session.scalars(select(SubmissionHistory).where(
            SubmissionHistory.submission_id == row.id
        ).order_by(SubmissionHistory.id))
        logs = session.scalars(select(CheckLog).where(CheckLog.submission_id == row.id)
                               .order_by(CheckLog.checked_at.desc(), CheckLog.id.desc()).limit(50))
        result = submission_json(session, row)
        result["raw_snapshot_json"] = row.raw_snapshot_json
        result["histories"] = [row_json(item, "id", "event_fingerprint", "event_text", "event_date", "detected_at")
                               for item in histories]
        result["status_history"] = elsevier_status_history(session, row.id) if row.platform == "elsevier" else []
        result["check_logs"] = [row_json(item, "id", "checked_at", "status_title", "reviewers_invited",
                                         "reviewers_accepted", "reports_received", "is_changed", "change_summary",
                                         "is_success", "error_message", "raw_json") for item in logs]
        return jsonify(result)


@bp.post("/submissions/elsevier")
@require_auth
def create_elsevier():
    data = payload("uuid_input", "title", "notify_emails", "interval_minutes", "check_immediately")
    uuid = extract_uuid(string(data, "uuid_input", label="稿件链接或 UUID"))
    custom_title = string(data, "title", "", limit=1024, label="稿件标题")
    recipients = validated_recipients(string(data, "notify_emails", "", label="通知邮箱"))
    immediate = boolean(data, "check_immediately", False, label="立即检查")

    def create():
        with db().write() as session:
            existing = session.scalar(select(Submission.id).where(
                Submission.platform == "elsevier", Submission.submission_uuid == uuid
            ))
            if existing:
                raise AppError("该 Elsevier 稿件已在监控中", 409)
            interval = integer(data, "interval_minutes", 10, setting(session, "default_interval_minutes"),
                               maximum=SQLITE_INTEGER_MAX, label="轮询周期")
            row = Submission(platform="elsevier", submission_uuid=uuid, custom_title=custom_title,
                             interval_minutes=interval, notify_emails=recipients, detail_url=official_url(uuid),
                             next_check_at=now())
            session.add(row)
        return row.id

    submission_id = sync().check_one(create=create)[0] if immediate else create()
    with db().read() as session:
        return jsonify(submission_json(session, get_submission(session, submission_id))), 201


def apply_schedule(row, data):
    old_interval, old_active = row.interval_minutes, row.is_active
    if "interval_minutes" in data:
        row.interval_minutes = integer(data, "interval_minutes", 10, maximum=SQLITE_INTEGER_MAX, label="轮询周期")
    if "is_active" in data:
        row.is_active = boolean(data, "is_active", label="自动轮询")
    if old_interval != row.interval_minutes or (not old_active and row.is_active):
        replan(row, now())


@bp.put("/submissions/<int:submission_id>")
@require_auth
def update_submission(submission_id):
    data = payload("title", "journal_title", "notify_emails", "interval_minutes", "is_active")
    with db().write() as session:
        row = get_submission(session, submission_id)
        for key in ("title", "journal_title"):
            if key in data:
                setattr(row, f"custom_{key}", string(data, key, limit=1024, label="稿件信息"))
        if "notify_emails" in data:
            row.notify_emails = validated_recipients(string(data, "notify_emails", label="通知邮箱"))
        apply_schedule(row, data)
        if session.is_modified(row):
            row.updated_at = now()
        return jsonify(submission_json(session, row))


@bp.patch("/submissions/<int:submission_id>/toggle")
@require_auth
def toggle(submission_id):
    with db().write() as session:
        row = get_submission(session, submission_id)
        apply_schedule(row, {"is_active": not row.is_active})
        row.updated_at = now()
        return jsonify(submission_json(session, row))


@bp.delete("/submissions/<int:submission_id>")
@require_auth
def remove(submission_id):
    with db().write() as session:
        row = get_submission(session, submission_id)
        if row.platform != "elsevier":
            raise AppError("请通过 Springer 账号管理删除该稿件")
        session.delete(row)
    return jsonify(message="稿件已删除")


@bp.post("/submissions/<int:submission_id>/check")
@require_auth
def check(submission_id):
    _, errors = sync().check_one(submission_id)
    if errors:
        raise AppError("；".join(errors), 502)
    with db().read() as session:
        return jsonify(submission_json(session, get_submission(session, submission_id)))


@bp.post("/submissions/<int:submission_id>/test-notify")
@require_auth
def test_notify(submission_id):
    success, message = mailer().notify(submission_id)
    return jsonify(success=success, message=message)


@bp.post("/sync")
@require_auth
def sync_all():
    data = payload("platform", optional_body=True)
    platform = string(data, "platform", "all", label="平台")
    if platform not in PLATFORMS | {"all"}:
        raise AppError("同步平台无效")
    return jsonify(sync().trigger(platform)), 202


@bp.get("/sync/status")
@require_auth
def status():
    return jsonify(sync().status())

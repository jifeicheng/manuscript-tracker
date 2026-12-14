import copy
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Condition, Thread

from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import delete, or_, select

from ..config import AppError, DEFAULT_SETTINGS
from ..crawlers.elsevier import fetch_elsevier
from ..crawlers.orcid import login_orcid
from ..crawlers.springer import AuthenticationError, SessionExpiredError, SpringerClient
from ..database import now, timestamp
from ..models import ORCID_PASSWORD_PREFIX, CheckLog, Submission, SubmissionHistory, SpringerAccount, SystemSetting
from .diff_engine import compare

logger = logging.getLogger(__name__)
ORCID_CREDENTIALS_REQUIRED = "该账号尚未保存 ORCID 登录凭据，请编辑账号并填写 ORCID 邮箱或 iD 和密码"


def setting(session, key):
    item = session.get(SystemSetting, key)
    default = DEFAULT_SETTINGS[key]
    return type(default)(item.value) if item else default


def shift_minutes(value, minutes):
    try:
        return value + timedelta(minutes=minutes)
    except OverflowError:
        return datetime.max if minutes > 0 else datetime.min


def replan(submission, current):
    due = submission.last_checked_at
    submission.next_check_at = max(current, shift_minutes(due, submission.interval_minutes)) if due else current


def validate_revision(session, account):
    stored = session.get(SpringerAccount, account.id)
    if stored is None or stored.revision != account.revision:
        raise AppError("账号配置已更改或删除，请重新同步", 409)
    return stored


class BusyError(AppError):
    def __init__(self, status):
        super().__init__("同步或登录任务正在运行", 409)
        self.sync = status


@dataclass
class Result:
    submission_id: int | None = None
    account_id: int | None = None
    alias: str = ""
    checked: int = 0
    updated: int = 0
    errors: list = field(default_factory=list)

    def public(self):
        return {"submission_id": self.submission_id, "account_id": self.account_id,
                "alias": self.alias, "checked": self.checked, "updated": self.updated,
                "error": "；".join(self.errors)}


class SyncEngine:
    def __init__(self, database, cipher, mailer, springer_factory=SpringerClient, elsevier_fetch=fetch_elsevier):
        self.db = database
        self.cipher = cipher
        self.mailer = mailer
        self.springer_factory = springer_factory
        self.elsevier_fetch = elsevier_fetch
        self.scheduler = BackgroundScheduler()
        self.lock = Condition()
        self.stopping = False
        self.current_result = None
        self.status_data = {
            "run_id": 0, "state": "idle", "operation": None, "started_at": None, "finished_at": None,
            "total_items": 0, "completed_items": 0, "checked": 0, "updated": 0, "error": "", "details": [],
        }

    def start(self):
        self.scheduler.add_job(self.heartbeat, "interval", seconds=30, max_instances=1, coalesce=True)
        self.scheduler.start()

    def stop(self):
        with self.lock:
            self.stopping = True
        if self.scheduler.running:
            self.scheduler.shutdown(wait=True)
        with self.lock:
            self.lock.wait_for(lambda: self.status_data["state"] != "running")

    def status(self):
        with self.lock:
            status = copy.deepcopy(self.status_data)
            if self.current_result is not None:
                status["checked"] += self.current_result.checked
                status["updated"] += self.current_result.updated
            return status

    def reserve(self, operation):
        with self.lock:
            if self.stopping:
                raise AppError("同步模块正在关闭", 503)
            if self.status_data["state"] == "running":
                raise BusyError(self.status())
            self.status_data.update(run_id=self.status_data["run_id"] + 1, state="running", operation=operation,
                                    started_at=timestamp(now()), finished_at=None, total_items=0, completed_items=0,
                                    checked=0, updated=0, error="", details=[])
            return copy.deepcopy(self.status_data)

    def complete(self, result):
        with self.lock:
            self.status_data["details"].append(result.public())
            self.status_data["completed_items"] += 1
            self.status_data["checked"] += result.checked
            self.status_data["updated"] += result.updated
            self.current_result = None

    def finish(self, error=""):
        with self.lock:
            details = self.status_data["details"]
            failures = [detail["error"] for detail in details if detail["error"]]
            if error:
                failures.append(error)
            state = "succeeded"
            if failures:
                state = "partial" if self.status_data["checked"] or any(not detail["error"] for detail in details) else "failed"
            self.current_result = None
            self.status_data.update(state=state, error="；".join(failures), finished_at=timestamp(now()))
            self.lock.notify_all()

    def run_login(self, result, action):
        self.reserve("login")
        with self.lock:
            self.status_data["total_items"] = 1
        try:
            return action()
        except AppError as exc:
            result.errors.append(str(exc))
            raise
        except Exception:
            result.errors.append("账号操作失败")
            raise
        finally:
            self.complete(result)
            self.finish()

    def save_account(self, account_id, values, password, *, auth_method=None, orcid_username=""):
        result = Result(account_id=account_id, alias=values["alias"])

        def action():
            old, proxy = self.account_target(account_id, values)
            method = auth_method or (old.auth_method if old and not password else "password")
            if method == "orcid":
                raise AppError(ORCID_CREDENTIALS_REQUIRED)
            if method == "orcid_http":
                credentials = self.orcid_credentials(old) if old and old.auth_method == method else {}
                username = orcid_username or credentials.get("username")
                if not username or not password and (username != credentials.get("username") or not credentials):
                    raise AppError("请输入 ORCID 登录账号及对应密码")
                if password:
                    credentials = {"username": username, "password": password}
                encrypted = ORCID_PASSWORD_PREFIX + self.cipher.encrypt(json.dumps(credentials))
            else:
                saved_password = password
                if not saved_password and old and old.auth_method == "password":
                    saved_password = self.cipher.decrypt(old.encrypted_password)
                if not saved_password:
                    raise AppError("请输入 Springer 登录密码")
                encrypted = self.cipher.encrypt(saved_password)
            client = self.springer_factory(proxy)
            try:
                if method == "orcid_http":
                    login_orcid(client, credentials["username"], credentials["password"])
                else:
                    client.login(values["email"], saved_password)
                cookies = self.encrypt_session(client)
            finally:
                client.close()
            row = self.store_account(old, values, cookies=cookies, encrypted_password=encrypted)
            result.account_id = row.id
            return row

        return self.run_login(result, action)

    def account_target(self, account_id, values):
        with self.db.read() as session:
            old = session.get(SpringerAccount, account_id) if account_id is not None else None
            if account_id is not None and old is None:
                raise AppError("Springer 账号不存在", 404)
            if session.scalar(select(SpringerAccount.id).where(
                SpringerAccount.email == values["email"], SpringerAccount.id != (account_id or 0)
            )):
                raise AppError("该邮箱已存在", 409)
            proxy = values.get("proxy_url", old.proxy_url if old else "") or setting(session, "proxy_url")
            return old, proxy

    def store_account(self, old, values, *, cookies, encrypted_password):
        with self.db.write() as session:
            if old is None:
                row = SpringerAccount()
                session.add(row)
            else:
                row = validate_revision(session, old)
                row.revision += 1
                if row.email != values["email"]:
                    session.execute(delete(Submission).where(Submission.account_id == row.id))
                    row.last_sync_at = row.last_discovery_at = None
            for key, value in values.items():
                setattr(row, key, value)
            row.encrypted_password = encrypted_password
            row.session_cookies_json = cookies
            row.status, row.last_error = "ACTIVE", ""
            session.flush()
        return row

    def encrypt_session(self, client):
        return "v1:" + self.cipher.encrypt(client.export_cookies_json())

    def login(self, account, client):
        if account.auth_method == "orcid":
            raise AuthenticationError(ORCID_CREDENTIALS_REQUIRED)
        if account.auth_method == "orcid_http":
            credentials = self.orcid_credentials(account)
            return login_orcid(client, credentials["username"], credentials["password"])
        client.login(account.email, self.cipher.decrypt(account.encrypted_password))

    def orcid_credentials(self, account):
        return json.loads(self.cipher.decrypt(account.encrypted_password.removeprefix(ORCID_PASSWORD_PREFIX)))

    def account(self, account_id):
        with self.db.read() as session:
            row = session.get(SpringerAccount, account_id)
            if row is None:
                raise AppError("Springer 账号不存在", 404)
            return row

    def new_client(self, account):
        with self.db.read() as session:
            return self.springer_factory(account.proxy_url or setting(session, "proxy_url"))

    def refresh(self, account_id):
        result = Result(account_id=account_id)

        def action():
            account = self.account(account_id)
            result.alias = account.alias
            if account.auth_method == "orcid":
                raise AppError(ORCID_CREDENTIALS_REQUIRED)
            client = None
            cookies = None
            try:
                client = self.new_client(account)
                self.login(account, client)
                cookies = self.encrypt_session(client)
            except AppError as exc:
                self.update_account(account, error=exc)
                raise
            finally:
                if client is not None:
                    client.close()
            return self.update_account(account, cookies=cookies)

        return self.run_login(result, action)

    def update_account(self, account, *, error=None, cookies=None, synced=False):
        with self.db.write() as session:
            row = validate_revision(session, account)
            auth_failed = isinstance(error, (AuthenticationError, SessionExpiredError))
            row.status = "AUTH_FAILED" if auth_failed else ("ERROR" if error else "ACTIVE")
            row.last_error = str(error) if error else ""
            if auth_failed:
                row.session_cookies_json = ""
            elif cookies is not None:
                row.session_cookies_json = cookies
            row.updated_at = now()
            if synced and not error:
                row.last_sync_at = row.updated_at
            return row

    def plan(self, platform, account_id=None, due_only=False):
        current = now()
        with self.db.read() as session:
            active = select(Submission).where(Submission.is_active.is_(True))
            if due_only:
                active = active.where(or_(Submission.next_check_at.is_(None), Submission.next_check_at <= current))
            elsevier = []
            if platform in ("all", "elsevier") and account_id is None:
                elsevier = [(sub.id, None) for sub in session.scalars(active.where(Submission.platform == "elsevier"))]
            accounts = []
            if platform in ("all", "springer"):
                discovery_cutoff = shift_minutes(current, -setting(session, "account_discovery_interval_minutes"))
                query = select(SpringerAccount)
                if account_id is not None:
                    query = query.where(SpringerAccount.id == account_id)
                springer = active.where(Submission.platform == "springer")
                due_accounts = set(session.scalars(springer.with_only_columns(Submission.account_id)))
                retry_cutoff = shift_minutes(current, -30)
                for account in session.scalars(query.order_by(SpringerAccount.id)):
                    if due_only:
                        if account.status == "AUTH_FAILED":
                            continue
                        if account.status == "ERROR" and account.updated_at and account.updated_at > retry_cutoff:
                            continue
                    if (not due_only or account.id in due_accounts or account.last_discovery_at is None
                            or account.last_discovery_at <= discovery_cutoff):
                        accounts.append((None, account.id))
        return elsevier + accounts

    def heartbeat(self):
        # An empty heartbeat should preserve the latest meaningful result.
        if self.status()["state"] == "running":
            return
        plan = self.plan("all", due_only=True)
        if plan:
            try:
                self.reserve("sync")
            except AppError:
                return
            self.run_plan(plan, due_only=True)

    def trigger(self, platform, account_id=None):
        if account_id is not None:
            self.account(account_id)
        self.reserve("sync")
        try:
            plan = self.plan(platform, account_id)
            with self.lock:
                self.status_data["total_items"] = len(plan)
            status = self.status()
            Thread(target=self.run_plan, args=(plan,), name="tracker-sync").start()
            return status
        except Exception:
            self.finish("无法启动同步任务")
            raise

    def run_plan(self, plan, due_only=False):
        fatal = ""
        with self.lock:
            self.status_data["total_items"] = len(plan)
        try:
            for sub_id, account_id in plan:
                result = Result(submission_id=sub_id, account_id=account_id)
                with self.lock:
                    self.current_result = result
                try:
                    if sub_id is not None:
                        self.check_elsevier(sub_id, result, automatic=True, due_only=due_only)
                    else:
                        self.check_springer(account_id, result, due_only=due_only)
                except AppError as exc:
                    result.errors.append(str(exc))
                except Exception:
                    logger.exception("同步执行异常")
                    result.errors.append("稿件同步执行异常")
                self.complete(result)
        except Exception:
            logger.exception("同步任务异常")
            fatal = "同步任务异常"
        finally:
            self.finish(fatal)

    def check_one(self, submission_id=None, *, create=None):
        self.reserve("sync")
        result = Result(submission_id=submission_id)
        with self.lock:
            self.current_result = result
            self.status_data["total_items"] = 1
        try:
            if create is not None:
                submission_id = create()
                result.submission_id = submission_id
            with self.db.read() as session:
                sub = session.get(Submission, submission_id)
                if sub is None:
                    raise AppError("稿件不存在", 404)
            if sub.platform == "elsevier":
                self.check_elsevier(sub.id, result)
            else:
                result.account_id = sub.account_id
                self.check_springer(sub.account_id, result, only_id=sub.id)
        except AppError as exc:
            result.errors.append(str(exc))
            if create is None or result.submission_id is None:
                raise
        except Exception:
            result.errors.append("稿件检查执行异常")
            raise
        finally:
            self.complete(result)
            self.finish()
        return submission_id, result.errors

    def check_elsevier(self, submission_id, result, *, automatic=False, due_only=False):
        with self.db.read() as session:
            sub = session.get(Submission, submission_id)
            if sub is None:
                raise AppError("稿件不存在", 404)
            if automatic and (not sub.is_active or (due_only and sub.next_check_at and sub.next_check_at > now())):
                return
            proxy = setting(session, "proxy_url")
        try:
            snapshot = self.elsevier_fetch(sub.submission_uuid, proxy)
        except AppError as exc:
            self.record_failure(sub.id, exc)
            raise
        self.commit_snapshot(sub.id, snapshot, result)

    def selected_submissions(self, account, only_id, due_only):
        with self.db.read() as session:
            query = select(Submission).where(Submission.account_id == account.id)
            if only_id is not None:
                return list(session.scalars(query.where(Submission.id == only_id)))
            query = query.where(Submission.is_active.is_(True))
            if due_only:
                query = query.where(or_(Submission.next_check_at.is_(None), Submission.next_check_at <= now()))
            return list(session.scalars(query.order_by(Submission.id)))

    def discover(self, account, cards):
        new = []
        with self.db.write() as session:
            stored = validate_revision(session, account)
            stored.last_discovery_at = now()
            existing = set(session.scalars(select(Submission.submission_uuid).where(Submission.account_id == account.id)))
            for card in cards:
                if card["submission_uuid"] in existing:
                    continue
                row = Submission(platform="springer", account_id=account.id, **card,
                                 interval_minutes=setting(session, "default_interval_minutes"), next_check_at=now())
                session.add(row)
                existing.add(row.submission_uuid)
                new.append(row)
        return new

    def load_cards(self, account, client):
        if account.session_cookies_json:
            if not account.session_cookies_json.startswith("v1:"):
                raise AppError("Springer 会话缓存格式无效，请刷新会话")
            client.import_cookies_json(self.cipher.decrypt(account.session_cookies_json[3:]))
            try:
                return client.fetch_submissions()
            except SessionExpiredError:
                pass
        self.login(account, client)
        return client.fetch_submissions()

    def check_springer(self, account_id, result, *, due_only=False, only_id=None):
        account = self.account(account_id)
        result.alias = account.alias
        selected = self.selected_submissions(account, only_id, due_only)
        client = None
        failure = None
        cookies = None
        cards_loaded = False
        try:
            client = self.new_client(account)
            cards = self.load_cards(account, client)
            cards_loaded = True
            by_uuid = {card["submission_uuid"]: card for card in cards}
            if only_id is None:
                # Re-read eligibility after the network call so changes made
                # while loading the list apply before queuing detail requests.
                selected = self.selected_submissions(account, None, due_only)
                selected += self.discover(account, cards)
            refreshed = False
            unusable_session = None
            for sub in selected:
                if only_id is None:
                    with self.db.read() as session:
                        current = session.get(Submission, sub.id)
                        if current is None or not current.is_active:
                            continue
                        if due_only and current.next_check_at and current.next_check_at > now():
                            continue
                try:
                    if unusable_session is not None:
                        raise unusable_session
                    card = by_uuid.get(sub.submission_uuid)
                    # Some submitted manuscripts disappear from the list after
                    # a transition but retain their authorized detail page.
                    try:
                        detail = client.fetch_submission_details(sub.submission_uuid)
                    except SessionExpiredError:
                        if refreshed:
                            raise
                        refreshed = True
                        try:
                            self.login(account, client)
                        except AppError as exc:
                            unusable_session = exc
                            raise
                        detail = client.fetch_submission_details(sub.submission_uuid)
                    self.commit_snapshot(sub.id, {**(card or {}), **detail, "raw": {
                        "submission": card, "detail": detail,
                    }}, result, account)
                except AppError as exc:
                    self.record_failure(sub.id, exc, account)
                    result.errors.append(f"{sub.submission_uuid}：{exc}")
                    if failure is None or isinstance(exc, (AuthenticationError, SessionExpiredError)):
                        failure = exc
            cookies = self.encrypt_session(client)
        except AppError as exc:
            failure = exc
            result.errors.append(str(exc))
            if not cards_loaded:
                for sub in selected:
                    self.record_failure(sub.id, exc, account)
        finally:
            if client is not None:
                client.close()
        if len(result.errors) > 1 and not isinstance(failure, (AuthenticationError, SessionExpiredError)):
            failure = AppError("；".join(result.errors))
        self.update_account(account, error=failure, cookies=cookies, synced=only_id is None)

    def record_failure(self, submission_id, error, account=None):
        with self.db.write() as session:
            if account is not None:
                validate_revision(session, account)
            sub = session.get(Submission, submission_id)
            if sub is None:
                return
            current = now()
            sub.last_checked_at = current
            sub.next_check_at = current + timedelta(minutes=min(sub.interval_minutes, 30))
            sub.last_error = str(error)
            session.add(self.check_log(sub, current, is_success=False, error_message=str(error), change_summary=str(error)))

    @staticmethod
    def check_log(sub, current, **values):
        return CheckLog(submission_id=sub.id, checked_at=current, status_title=sub.status_title,
                        reviewers_invited=sub.reviewers_invited, reviewers_accepted=sub.reviewers_accepted,
                        reports_received=sub.reports_received, **values)

    def commit_snapshot(self, submission_id, snapshot, result, account=None):
        with self.db.write() as session:
            if account is not None:
                validate_revision(session, account)
            sub = session.get(Submission, submission_id)
            if sub is None:
                raise AppError("稿件已删除", 404)
            known = session.scalars(select(SubmissionHistory.event_fingerprint).where(
                SubmissionHistory.submission_id == sub.id
            ))
            difference = compare(sub, snapshot, known)
            for key, value in difference.values.items():
                setattr(sub, key, value)
            current = now()
            updated = difference.baseline or bool(difference.values or difference.histories)
            if updated:
                sub.updated_at = current
            sub.last_checked_at = current
            sub.next_check_at = shift_minutes(current, sub.interval_minutes)
            sub.last_error = ""
            sub.raw_snapshot_json = json.dumps(snapshot.get("raw", snapshot), ensure_ascii=False)
            session.add_all(SubmissionHistory(submission_id=sub.id, event_fingerprint=key, event_text=text,
                                              event_date=date, detected_at=current)
                            for key, text, date in difference.histories)
            session.add(self.check_log(sub, current, is_changed=difference.progress_changed,
                                       change_summary=difference.summary, raw_json=sub.raw_snapshot_json))
        with self.lock:
            result.checked += 1
            result.updated += int(updated)
        if difference.progress_changed:
            try:
                self.mailer.notify(submission_id, difference)
            except AppError as exc:
                logger.warning("稿件 %d 邮件提醒未投递：%s", submission_id, exc)

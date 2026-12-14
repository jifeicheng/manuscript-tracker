import re

from flask import Blueprint
from sqlalchemy import select

from ..i18n import jsonify
from ..config import AppError, validate_proxy
from ..models import SpringerAccount
from ..security import require_auth
from ..services.mailer import validated_email, validated_recipients
from .common import db, payload, row_json, string, sync

bp = Blueprint("accounts", __name__)


def public(account):
    return row_json(account, "id", "alias", "email", "proxy_url", "notify_emails", "status", "revision",
                    "last_sync_at", "last_discovery_at", "last_error", "created_at", "updated_at", "auth_method")


@bp.get("/accounts")
@require_auth
def list_accounts():
    with db().read() as session:
        rows = session.scalars(select(SpringerAccount).order_by(SpringerAccount.id))
        return jsonify([public(row) for row in rows])


def account_values(data):
    values = {
        "alias": string(data, "alias", limit=100, label="别名"),
        "email": validated_email(string(data, "email", label="邮箱").lower()),
    }
    if "proxy_url" in data:
        values["proxy_url"] = validate_proxy(string(data, "proxy_url", label="代理地址"))
    if "notify_emails" in data:
        values["notify_emails"] = validated_recipients(string(data, "notify_emails", label="通知邮箱"))
    if not values["alias"]:
        raise AppError("请输入账号别名")
    return values


@bp.post("/accounts")
@bp.put("/accounts/<int:account_id>")
@require_auth
def save(account_id=None):
    data = payload("alias", "email", "password", "proxy_url", "notify_emails", "auth_method", "orcid_username")
    values = account_values(data)
    method = string(data, "auth_method", "", label="登录方式")
    if method not in {"", "password", "orcid_http"}:
        raise AppError("Springer 登录方式无效")
    username = string(data, "orcid_username", "", limit=300, label="ORCID 登录账号")
    if username:
        if method != "orcid_http":
            raise AppError("请先选择 ORCID 登录")
        if "@" in username:
            username = validated_email(username)
        else:
            username = username.removeprefix("https://orcid.org/").upper()
            if not re.fullmatch(r"[0-9]{4}-[0-9]{4}-[0-9]{4}-[0-9]{3}[0-9X]", username):
                raise AppError("请输入 ORCID 邮箱或 16 位 ORCID iD")
    row = sync().save_account(account_id, values, string(data, "password", "", strip=False, label="密码"),
                              auth_method=method, orcid_username=username)
    return jsonify(public(row)), 201 if account_id is None else 200


@bp.delete("/accounts/<int:account_id>")
@require_auth
def delete_account(account_id):
    with db().write() as session:
        row = session.get(SpringerAccount, account_id)
        if row is None:
            raise AppError("Springer 账号不存在", 404)
        session.delete(row)
    return jsonify(message="Springer 账号及其稿件已删除")


@bp.post("/accounts/<int:account_id>/refresh-session")
@require_auth
def refresh_session(account_id):
    return jsonify(public(sync().refresh(account_id)))


@bp.post("/accounts/<int:account_id>/sync")
@require_auth
def sync_account(account_id):
    return jsonify(sync().trigger("springer", account_id)), 202

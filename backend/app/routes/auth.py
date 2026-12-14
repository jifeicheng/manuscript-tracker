import secrets

from flask import Blueprint, g
from werkzeug.security import check_password_hash

from ..i18n import jsonify
from ..config import AppError
from ..models import AdminUser
from ..security import hash_password, issue_token, require_auth
from ..services.mailer import validated_email
from .common import db, payload, row_json, string

bp = Blueprint("auth", __name__)


def public(user):
    return row_json(user, "id", "username", "email", "created_at")


@bp.get("/setup/status")
def setup_status():
    with db().read() as session:
        return jsonify(initialized=session.get(AdminUser, 1) is not None)


@bp.post("/setup")
def setup():
    data = payload("username", "password", "email")
    with db().write() as session:
        if session.get(AdminUser, 1):
            raise AppError("系统已初始化", 409)
        username = string(data, "username", limit=64, label="用户名")
        if not username:
            raise AppError("用户名不能为空")
        user = AdminUser(id=1, username=username, email=validated_email(string(data, "email", label="邮箱")),
                         password_hash=hash_password(string(data, "password", strip=False, label="密码")),
                         jwt_secret=secrets.token_hex(32))
        session.add(user)
    return jsonify(message="管理员已创建", token=issue_token(user), user=public(user)), 201


@bp.post("/auth/login")
def login():
    data = payload("username", "password")
    username = string(data, "username", limit=64, label="用户名")
    password = string(data, "password", strip=False, label="密码")
    with db().read() as session:
        user = session.get(AdminUser, 1)
    if not user or not check_password_hash(user.password_hash, password) or user.username != username:
        raise AppError("用户名或密码错误", 401)
    return jsonify(token=issue_token(user), user=public(user))


@bp.get("/auth/me")
@require_auth
def me():
    return jsonify(public(g.user))


@bp.put("/auth/profile")
@require_auth
def profile():
    data = payload("email")
    with db().write() as session:
        user = session.get(AdminUser, 1)
        user.email = validated_email(string(data, "email", label="邮箱"))
    return jsonify(public(user))


@bp.put("/auth/password")
@require_auth
def password():
    data = payload("old_password", "new_password")
    with db().write() as session:
        user = session.get(AdminUser, 1)
        if not check_password_hash(user.password_hash, string(data, "old_password", strip=False, label="原密码")):
            raise AppError("原密码不正确")
        user.password_hash = hash_password(string(data, "new_password", strip=False, label="新密码"))
        user.jwt_secret = secrets.token_hex(32)
    return jsonify(message="密码已修改", token=issue_token(user), user=public(user))

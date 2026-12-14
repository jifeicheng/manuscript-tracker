from datetime import UTC, datetime, timedelta
from functools import wraps

import jwt
from flask import current_app, g, request
from werkzeug.security import generate_password_hash

from .config import AppError
from .models import AdminUser


def hash_password(password):
    if len(password) < 8:
        raise AppError("密码至少需要 8 个字符")
    return generate_password_hash(password, method="pbkdf2:sha256")


def issue_token(user):
    current = datetime.now(UTC)
    return jwt.encode({"sub": str(user.id), "iat": current, "exp": current + timedelta(days=7)},
                      bytes.fromhex(user.jwt_secret), algorithm="HS256")


def require_auth(view):
    @wraps(view)
    def protected(*args, **kwargs):
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise AppError("请先登录", 401)
        with current_app.extensions["db"].read() as db:
            user = db.get(AdminUser, 1)
        if user is None:
            raise AppError("请先初始化管理员", 401)
        try:
            claims = jwt.decode(token, bytes.fromhex(user.jwt_secret), algorithms=["HS256"],
                                options={"require": ["exp", "sub", "iat"]})
            if claims["sub"] != str(user.id):
                raise jwt.InvalidTokenError
        except jwt.InvalidTokenError:
            raise AppError("登录状态已失效，请重新登录", 401) from None
        g.user = user
        return view(*args, **kwargs)
    return protected

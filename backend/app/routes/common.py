from datetime import datetime

from flask import current_app, request

from ..config import AppError
from ..database import timestamp

MISSING = object()


def db():
    return current_app.extensions["db"]


def sync():
    return current_app.extensions["sync"]


def mailer():
    return current_app.extensions["mailer"]


def payload(*allowed, optional_body=False):
    if optional_body and not request.get_data():
        return {}
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise AppError("请提交 JSON 对象")
    if data.keys() - set(allowed):
        raise AppError("请求包含未知字段")
    return data


def string(data, key, default=MISSING, *, limit=4096, strip=True, label=None):
    value = data.get(key, default)
    if not isinstance(value, str) or len(value) > limit:
        raise AppError(f"{label or key}必须为有效文本，最多 {limit} 个字符")
    return value.strip() if strip else value


def integer(data, key, minimum, default=MISSING, *, maximum=None, label=None):
    value = data.get(key, default)
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        bound = f"{minimum} 至 {maximum}" if maximum is not None else f"不小于 {minimum}"
        raise AppError(f"{label or key}必须是{bound}的整数")
    return value


def boolean(data, key, default=MISSING, *, label=None):
    value = data.get(key, default)
    if type(value) is not bool:
        raise AppError(f"{label or key}必须是布尔值")
    return value


def row_json(row, *fields):
    result = {}
    for key in fields:
        value = getattr(row, key)
        result[key] = timestamp(value) if isinstance(value, datetime) else value
    return result

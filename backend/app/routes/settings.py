from flask import Blueprint

from ..i18n import MAIL_LANGUAGE, jsonify, validate_language
from ..config import DEFAULT_SETTINGS, SQLITE_INTEGER_MAX, validate_proxy
from ..models import SystemSetting
from ..security import require_auth
from ..services.sync_engine import setting
from .common import db, integer, payload, string

bp = Blueprint("settings", __name__)


@bp.get("/settings")
@require_auth
def get_settings():
    with db().read() as session:
        return jsonify({key: setting(session, key) for key in DEFAULT_SETTINGS})


@bp.put("/settings")
@require_auth
def update_settings():
    data = payload(*DEFAULT_SETTINGS)
    validated = {}
    for key in data:
        if key == MAIL_LANGUAGE:
            validated[key] = validate_language(data[key])
        elif key == "proxy_url":
            validated[key] = validate_proxy(string(data, key, label="默认代理"))
        else:
            minimum, label = (10, "默认轮询周期") if key == "default_interval_minutes" else (30, "新稿件发现周期")
            validated[key] = integer(data, key, minimum, maximum=SQLITE_INTEGER_MAX, label=label)
    with db().write() as session:
        for key, value in validated.items():
            session.merge(SystemSetting(key=key, value=str(value)))
    with db().read() as session:
        return jsonify({key: setting(session, key) for key in DEFAULT_SETTINGS})

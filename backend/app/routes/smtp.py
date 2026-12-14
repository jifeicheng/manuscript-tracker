import re

from flask import Blueprint, current_app
from sqlalchemy import select

from ..i18n import MAIL_LANGUAGE, jsonify, notification_language, validate_language
from ..config import AppError
from ..models import NotificationLog, SmtpConfig, SystemSetting
from ..security import require_auth
from ..services.mailer import validated_email, validated_recipients
from .common import boolean, db, integer, mailer, payload, row_json, string

bp = Blueprint("smtp", __name__)
FIELDS = ("smtp_host", "smtp_port", "smtp_user", "smtp_ssl", "sender_name", "default_recipients", "is_enabled")


def public(session, row):
    return {**row_json(row, *FIELDS, "updated_at"), "has_password": bool(row.encrypted_smtp_pass),
            MAIL_LANGUAGE: notification_language(session)}


@bp.get("/smtp")
@require_auth
def get_smtp():
    with db().read() as session:
        return jsonify(public(session, session.get(SmtpConfig, 1)))


@bp.put("/smtp")
@require_auth
def save_smtp():
    data = payload(*FIELDS, "smtp_pass", MAIL_LANGUAGE)
    with db().write() as session:
        if MAIL_LANGUAGE in data:
            session.merge(SystemSetting(key=MAIL_LANGUAGE, value=validate_language(data[MAIL_LANGUAGE])))
        config = session.get(SmtpConfig, 1)
        host = string(data, "smtp_host", config.smtp_host, limit=253, label="SMTP 服务器")
        if host and not re.fullmatch(r"[A-Za-z0-9._:-]+", host):
            raise AppError("请提供 SMTP 主机名或 IP 地址")
        user = string(data, "smtp_user", config.smtp_user, label="发信邮箱")
        enabled = boolean(data, "is_enabled", config.is_enabled, label="启用发信")
        if enabled and not (host and user):
            raise AppError("启用发信前请填写 SMTP 服务器与发信邮箱")
        config.smtp_host = host
        config.smtp_user = validated_email(user) if user else ""
        config.smtp_ssl = boolean(data, "smtp_ssl", config.smtp_ssl, label="SSL")
        config.smtp_port = integer(data, "smtp_port", 1, config.smtp_port, maximum=65535, label="SMTP 端口")
        config.is_enabled = enabled
        config.sender_name = string(data, "sender_name", config.sender_name, limit=80, label="发件人名称")
        if re.search(r"[\x00-\x1f\x7f]", config.sender_name):
            raise AppError("发件人名称不能包含控制字符")
        config.default_recipients = validated_recipients(
            string(data, "default_recipients", config.default_recipients, label="默认收件邮箱")
        )
        password = string(data, "smtp_pass", "", strip=False, label="SMTP 授权码")
        if password:
            config.encrypted_smtp_pass = current_app.extensions["cipher"].encrypt(password)
        session.flush()
        return jsonify(public(session, config))


@bp.post("/smtp/test")
@require_auth
def smtp_test():
    data = payload("recipient")
    success, message = mailer().test_connection(validated_email(string(data, "recipient", label="收件人")))
    return jsonify(success=success, message=message)


@bp.get("/notification-logs")
@require_auth
def notification_logs():
    with db().read() as session:
        rows = session.scalars(select(NotificationLog).order_by(NotificationLog.sent_at.desc(),
                                                               NotificationLog.id.desc()).limit(100))
        return jsonify([row_json(row, "id", "submission_id", "platform", "recipients", "subject",
                                 "content_summary", "status", "error_message", "sent_at") for row in rows])

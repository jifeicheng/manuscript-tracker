import re
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid
from html import escape

import certifi
from sqlalchemy import select

from ..config import AppError
from ..database import timestamp
from ..i18n import notification_language
from ..models import AdminUser, NotificationLog, SmtpConfig, SpringerAccount, Submission, SubmissionHistory

EMAIL_PATTERN = re.compile(r"[^@\s<>,;：，；:\x00-\x1f\x7f]+@[^@\s<>,;：，；:\x00-\x1f\x7f]+\.[^@\s<>,;：，；:\x00-\x1f\x7f]+")
PLATFORMS = {"elsevier": "Elsevier", "springer": "Springer Nature"}


def split_recipients(value):
    unique = {}
    for part in re.split(r"[,;，；]", value or ""):
        part = part.strip()
        if part:
            unique.setdefault(part.casefold(), part)
    return list(unique.values())


def validated_email(value):
    if len(value) > 254 or not EMAIL_PATTERN.fullmatch(value):
        raise AppError("请输入有效的邮箱地址")
    return value


def validated_recipients(value):
    return ", ".join(validated_email(item) for item in split_recipients(value))


def resolve_recipients(submission, account, config, admin):
    sources = (
        submission.notify_emails,
        account.notify_emails if account else "",
        config.default_recipients if config else "",
        admin.email if admin else "",
    )
    for address in sources:
        if recipients := split_recipients(address):
            return recipients
    return []


def message_layout(body, language="zh-CN"):
    return f"""<!doctype html><html lang="{language}"><head>
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;background:#F5F5F7;color:#1D1D1F;font:15px/1.5 -apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#F5F5F7">
<tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#FFFFFF"
       style="max-width:580px;background:#FFFFFF;border-radius:16px;text-align:left">
<tr><td style="padding:24px">{body}</td></tr></table>
</td></tr></table></body></html>"""


def submission_email(submission, summary, events, test=False, language="zh-CN"):
    en = language == "en"
    platform = PLATFORMS[submission.platform]
    title = submission.custom_title or submission.title or ("Untitled submission" if en else "未命名稿件")
    journal = submission.custom_journal_title or submission.journal_title or ("Journal pending" if en else "期刊待获取")
    subject = f"【{'测试提醒' if test else '审稿进度更新'}】{platform} · {title[:70]}"
    if en:
        subject = f"[{'Test notification' if test else 'Review update'}] {platform} · {title[:70]}"
    metrics = " ".join(
        f'<td style="width:33%;padding:14px 4px;text-align:center;overflow-wrap:anywhere">'
        f'<strong style="font-size:22px;font-variant-numeric:tabular-nums">{escape(value or "—")}</strong>'
        f'<br><span style="font-size:12px;color:#6E6E73">{label}</span></td>'
        for label, value in (
            ("Invited" if en else "已邀请", submission.reviewers_invited), ("Accepted" if en else "已接受", submission.reviewers_accepted),
            ("Reports received" if en else "已收报告", submission.reports_received)
        )
    )
    event_items = "".join(f"<li>{escape(text)} {escape(date)}</li>" for text, date in events)
    heading = ("Official timeline" if test else "New timeline events") if en else ("官方时间线" if test else "新增官方时间线")
    history = f"<h3>{heading}</h3><ul>{event_items}</ul>" if event_items else ""
    link = ""
    if submission.detail_url.startswith(("https://", "http://")):
        link = (f'<p><a href="{escape(submission.detail_url, quote=True)}" '
                'style="display:inline-block;background:#007AFF;color:#FFFFFF;padding:11px 18px;'
                'border-radius:999px;text-decoration:none;font-weight:600">'
                f'{"View tracking page" if en else "查看官方追踪页"}</a></p>')
    caption = ("Current snapshot" if test else "Latest changes") if en else ("当前快照" if test else "最新变更")
    status = submission.status_title or ("Awaiting first check" if en else "等待首次检查")
    checked = timestamp(submission.last_checked_at) or ("Not checked yet" if en else "尚未检查")
    body = f"""
<p style="margin:0;color:#6E6E73;font-size:13px;font-weight:600">{platform}</p>
<h2 style="margin:8px 0 4px;line-height:1.2;letter-spacing:-0.02em">{escape(title)}</h2>
<p style="margin:0 0 20px;color:#6E6E73">{escape(journal)}</p>
<div style="background:#F2F2F7;border-radius:12px;padding:12px 16px">
<strong>{caption}</strong><br>{escape(summary)}</div>
<p>{escape(status)} {escape(submission.current_stage)}</p>
{f'<p style="color:#6E6E73">{escape(submission.step_description)}</p>' if submission.step_description else ''}
<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr>{metrics}</tr></table>
{history}{link}<p style="font-size:12px;color:#6E6E73;overflow-wrap:anywhere">
UUID {escape(submission.submission_uuid)}<br>{'Checked at' if en else '检测时间'} {checked}</p>
"""
    return subject, message_layout(body, language)


class Mailer:
    def __init__(self, database, cipher):
        self.database = database
        self.cipher = cipher

    def deliver(self, config, recipients, subject, body, summary, *, submission_id=None, platform=None, force=False, language="zh-CN"):
        error = ""
        try:
            if not config or not config.smtp_host or not config.smtp_user or (not force and not config.is_enabled):
                raise AppError("SMTP 全局发信服务未配置或未启用")
            if not recipients:
                raise AppError("未设置接收通知的邮箱地址")
            # Upstream manuscript titles can contain newlines.
            subject = " ".join(subject.split())
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            sender = config.sender_name
            if language == "en" and sender == "学术稿件状态监控":
                sender = "Manuscript Tracker"
            msg["From"] = formataddr((sender, config.smtp_user))
            msg["To"] = ", ".join(recipients)
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid()
            msg.attach(MIMEText(summary, "plain", "utf-8"))
            msg.attach(MIMEText(body, "html", "utf-8"))
            context = ssl.create_default_context()
            context.load_verify_locations(cafile=certifi.where())
            options = {"context": context} if config.smtp_ssl else {}
            connection = smtplib.SMTP_SSL if config.smtp_ssl else smtplib.SMTP
            with connection(config.smtp_host, config.smtp_port, timeout=15, **options) as server:
                if not config.smtp_ssl:
                    server.ehlo()
                    server.starttls(context=context)
                    server.ehlo()
                if config.encrypted_smtp_pass:
                    server.login(config.smtp_user, self.cipher.decrypt(config.encrypted_smtp_pass))
                refused = server.sendmail(config.smtp_user, recipients, msg.as_string())
                if refused:
                    raise AppError(f"SMTP 拒绝了 {len(refused)} 位收件人")
        except AppError as exc:
            error = str(exc)
        except smtplib.SMTPAuthenticationError:
            error = "SMTP 登录失败，请检查发信账号和授权码"
        except smtplib.SMTPResponseException as exc:
            error = f"SMTP 服务器拒绝邮件（代码 {exc.smtp_code}）"
        except ssl.SSLCertVerificationError:
            error = "SMTP 服务器 TLS 证书验证失败"
        except (OSError, smtplib.SMTPException, ValueError):
            error = "SMTP 发信失败，请检查网络和发信配置"
        with self.database.write() as session:
            if submission_id is not None and session.get(Submission, submission_id) is None:
                submission_id = None
            session.add(NotificationLog(submission_id=submission_id, platform=platform, recipients=", ".join(recipients),
                                        subject=subject, content_summary=summary, status="FAILED" if error else "SUCCESS",
                                        error_message=error))
        return not error, error or "邮件已发送"

    def test_connection(self, recipient):
        with self.database.read() as session:
            config = session.get(SmtpConfig, 1)
            language = notification_language(session)
        en = language == "en"
        summary = "Manuscript Tracker SMTP test" if en else "学术稿件状态监控 SMTP 连通性测试"
        subject = "[Manuscript Tracker] SMTP test" if en else "【学术稿件状态监控】SMTP 发信测试"
        hint = "Your SMTP settings are working." if en else "看到此邮件表示 SMTP 配置可以正常发信。"
        return self.deliver(config, [recipient], subject, message_layout(f"<h2>{summary}</h2><p>{hint}</p>", language),
                            summary, force=True, language=language)

    def notify(self, submission_id, difference=None):
        with self.database.read() as session:
            submission = session.get(Submission, submission_id)
            if submission is None:
                raise AppError("稿件不存在", 404)
            config = session.get(SmtpConfig, 1)
            language = notification_language(session)
            if difference is not None and (config is None or not config.is_enabled):
                return False, "自动邮件提醒未启用"
            account = session.get(SpringerAccount, submission.account_id) if submission.account_id else None
            recipients = resolve_recipients(submission, account, config, session.get(AdminUser, 1))
            if difference is None:
                histories = session.scalars(select(SubmissionHistory).where(
                    SubmissionHistory.submission_id == submission_id
                ).order_by(SubmissionHistory.id))
                events = [(item.event_text, item.event_date) for item in histories]
            else:
                events = [(text, date) for _, text, date in difference.histories]
        summary = difference.render(language) if difference else (
            "Test notification showing the current review progress." if language == "en" else "手动测试提醒，以下为当前稿件的完整进度"
        )
        subject, body = submission_email(submission, summary, events, test=difference is None, language=language)
        return self.deliver(config, recipients, subject, body, summary, submission_id=submission_id,
                            platform=submission.platform, force=difference is None, language=language)

"""Translate application messages only at the HTTP and email boundaries."""

import re

from flask import jsonify as flask_jsonify, request

from .config import AppError, DEFAULT_SETTINGS
from .models import SystemSetting

MAIL_LANGUAGE = "notification_language"


def notification_language(session):
    item = session.get(SystemSetting, MAIL_LANGUAGE)
    return "en" if item and item.value == "en" else DEFAULT_SETTINGS[MAIL_LANGUAGE]


def validate_language(value):
    if value not in ("zh-CN", "en"):
        raise AppError("邮件通知语言仅支持简体中文或英文")
    return value


EN = {
    "邮件通知语言仅支持简体中文或英文": "Choose Simplified Chinese or English for email notifications.",
    "数据冲突，请刷新后重试": "Data conflict. Refresh and try again.",
    "请求格式错误": "Invalid request.",
    "接口不存在": "Endpoint not found.",
    "请求方法不受支持": "Method not allowed.",
    "请求内容过大": "Request too large.",
    "请求内容格式不受支持": "Unsupported media type.",
    "服务器无法处理该请求": "The server could not process this request.",
    "服务器处理请求时发生错误": "An internal server error occurred.",
    "请提交 JSON 对象": "Submit a JSON object.",
    "请求包含未知字段": "The request contains unknown fields.",
    "前端资源尚未构建，请先打包前端或使用 Vite 开发服务器": "Build the frontend or use the Vite development server.",
    "请先登录": "Please sign in.",
    "请先初始化管理员": "Create the administrator account first.",
    "登录状态已失效，请重新登录": "Your session has expired. Sign in again.",
    "系统已初始化": "Setup is already complete.",
    "用户名不能为空": "Enter a username.",
    "管理员已创建": "Administrator account created.",
    "用户名或密码错误": "Incorrect username or password.",
    "原密码不正确": "Incorrect current password.",
    "密码至少需要 8 个字符": "Use at least 8 characters for your password.",
    "密码已修改": "Password changed.",
    "凭据解密失败，请检查主密钥和已保存的配置": "Could not decrypt credentials. Check the master key and saved settings.",
    "请输入有效的邮箱地址": "Enter a valid email address.",
    "代理地址必须包含协议和主机，且不能包含路径、查询或片段": "Use a proxy scheme and host without a path, query or fragment.",
    "代理协议仅支持 http、https、socks5、socks5h": "Supported proxy schemes are HTTP, HTTPS, SOCKS5 and SOCKS5H.",
    "稿件不存在": "Submission not found.",
    "稿件平台无效": "Invalid submission platform.",
    "该 Elsevier 稿件已在监控中": "This Elsevier submission is already being monitored.",
    "请通过 Springer 账号管理删除该稿件": "Remove this submission through Springer Accounts.",
    "稿件已删除": "Submission deleted.",
    "同步平台无效": "Invalid sync platform.",
    "请粘贴含有效 UUID 的 Elsevier 链接或填写 UUID": "Enter a valid Elsevier tracking link or UUID.",
    "Elsevier 返回了无法识别的数据": "Unrecognized Elsevier response.",
    "找不到该稿件，请确认 UUID 是否正确或已失效": "Submission not found. Check whether the UUID is correct and still valid.",
    "请求超时，Elsevier 服务未在规定时间内响应": "The Elsevier request timed out.",
    "Elsevier 网络请求失败": "Could not connect to Elsevier.",
    "Elsevier 返回了无效的 JSON": "Elsevier returned invalid JSON.",
    "请输入账号别名": "Enter an account name.",
    "Springer 登录方式无效": "Invalid Springer sign-in method.",
    "请先选择 ORCID 登录": "Choose ORCID sign-in first.",
    "请输入 ORCID 邮箱或 16 位 ORCID iD": "Enter an ORCID email or a 16-digit ORCID iD.",
    "Springer 账号不存在": "Springer account not found.",
    "Springer 账号及其稿件已删除": "Springer account and submissions deleted.",
    "该邮箱已存在": "This email address is already in use.",
    "请输入 ORCID 登录账号及对应密码": "Enter your ORCID account and password.",
    "请输入 Springer 登录密码": "Enter your Springer password.",
    "该账号尚未保存 ORCID 登录凭据，请编辑账号并填写 ORCID 邮箱或 iD 和密码": "Edit this account and enter an ORCID email or iD and password.",
    "账号配置已更改或删除，请重新同步": "The account changed or was deleted. Sync again.",
    "同步或登录任务正在运行": "A sync or sign-in is already running.",
    "同步模块正在关闭": "The sync service is shutting down.",
    "账号操作失败": "Account operation failed.",
    "无法启动同步任务": "Could not start sync.",
    "稿件同步执行异常": "Submission sync failed.",
    "同步任务异常": "Sync failed.",
    "稿件检查执行异常": "Submission check failed.",
    "Springer 会话缓存格式无效，请刷新会话": "Invalid Springer session data. Refresh your session.",
    "Springer 请求失败": "Springer request failed.",
    "Springer 返回了无法识别的页面": "Unrecognized Springer page.",
    "Springer 登录失败，请检查账号凭据": "Springer sign-in failed. Check your credentials.",
    "Springer 登录会话已过期": "Springer session expired.",
    "Springer 投稿列表页面缺少预期结构": "The Springer submission list has an unexpected format.",
    "Springer 稿件详情链接无效": "Invalid Springer submission link.",
    "Springer 稿件标识无效": "Invalid Springer submission ID.",
    "Springer 投稿卡片缺少详情链接": "Missing Springer submission link.",
    "Springer 详情包含无效的稿件上下文": "Invalid Springer submission context.",
    "Springer 稿件详情缺少预期结构": "Unexpected Springer submission page layout.",
    "Springer 登录表单缺失": "Springer sign-in form missing.",
    "Springer 登录表单缺少 CSRF 字段": "Missing CSRF field on the Springer sign-in form.",
    "Springer 登录表单目标无效": "Invalid Springer sign-in target.",
    "Springer 会话缓存格式无效": "Invalid Springer session data.",
    "Springer 请求目标不在允许的域名范围内": "Blocked an untrusted Springer request.",
    "Springer 请求超时": "Springer request timed out.",
    "Springer 重定向次数超出限制": "Too many Springer redirects.",
    "Springer 重定向目标不在允许的域名范围内": "Blocked an untrusted Springer redirect.",
    "Springer 拒绝跨域转发登录凭据": "Refused to forward Springer credentials across origins.",
    "Springer 页面超过 8 MB": "The Springer page exceeds 8 MB.",
    "Springer 网络请求失败": "Could not connect to Springer.",
    "Springer 登录后未返回有效投稿列表": "Springer did not return a valid submission list after sign-in.",
    "Springer 返回的稿件标识与请求不符": "Springer returned a different submission ID.",
    "ORCID 登录失败，请检查 ORCID 账号和密码": "ORCID sign-in failed. Check your account and password.",
    "Springer 返回了无法验证的 ORCID 授权请求": "Could not verify the ORCID request from Springer.",
    "Springer ORCID 回调状态不匹配": "Springer ORCID callback state mismatch.",
    "ORCID 返回了无法验证的 Springer 授权请求": "Could not verify the Springer request from ORCID.",
    "ORCID 返回了无法验证的 Springer 回调": "Could not verify the ORCID callback to Springer.",
    "ORCID 返回了无法验证的登录响应": "Could not verify the ORCID sign-in response.",
    "ORCID 要求双重验证": "ORCID requires two-factor authentication.",
    "ORCID 要求额外的登录验证": "ORCID requires additional verification.",
    "ORCID 暂时拒绝了自动登录": "ORCID temporarily blocked automatic sign-in.",
    "ORCID 要求更新或确认账号": "ORCID requires an account update or confirmation.",
    "Springer 要求完成账号关联或其他验证": "Springer requires account linking or additional verification.",
    "当前 Springer 登录页没有可验证的 ORCID 入口": "No verified ORCID sign-in link was found on Springer.",
    "Springer 未进入预期的 ORCID 授权页": "Springer did not open the expected ORCID authorization page.",
    "Springer 未建立可用的投稿会话": "Springer did not create a submission session.",
    "ORCID 尚未签发授权码": "ORCID did not issue an authorization code.",
    "ORCID 要求在网页中继续验证": "Continue verification on ORCID.",
    "ORCID 返回了无法识别的登录响应": "Unrecognized ORCID sign-in response.",
    "ORCID 未提供登录所需的安全令牌": "Missing ORCID sign-in token.",
    "ORCID 未提供授权确认所需的安全令牌": "Missing ORCID authorization token.",
    "请提供 SMTP 主机名或 IP 地址": "Enter an SMTP hostname or IP address.",
    "启用发信前请填写 SMTP 服务器与发信邮箱": "Enter the SMTP host and sender email before enabling notifications.",
    "发件人名称不能包含控制字符": "Sender names cannot include control characters.",
    "SMTP 全局发信服务未配置或未启用": "SMTP is not configured or is disabled.",
    "未设置接收通知的邮箱地址": "No recipient email is configured.",
    "SMTP 登录失败，请检查发信账号和授权码": "SMTP sign-in failed. Check the account and app password.",
    "SMTP 服务器 TLS 证书验证失败": "SMTP TLS certificate verification failed.",
    "SMTP 发信失败，请检查网络和发信配置": "Delivery failed. Check your connection and SMTP settings.",
    "邮件已发送": "Email sent.",
    "自动邮件提醒未启用": "Automatic notifications are disabled.",
    "同步成功，建立基线快照": "Initial snapshot saved.",
    "稿件信息已更新": "Submission information updated.",
    "状态无变化": "No status changes.",
    "稿件状态": "Submission status",
    "当前阶段": "Current stage",
    "官方进度说明": "Publisher’s progress notes",
    "邀请审稿人数": "Reviewers invited",
    "接受审稿人数": "Reviewers accepted",
    "收到审稿报告数": "Reports received",
    "新增时间线": "New event",
}

FIELDS = {
    "稿件链接或 UUID": "Tracking link or UUID", "稿件标题": "Title", "通知邮箱": "Recipients",
    "立即检查": "Check immediately", "轮询周期": "Check interval", "自动轮询": "Monitoring",
    "稿件信息": "Submission information", "平台": "Platform", "默认代理": "Default proxy",
    "默认轮询周期": "Default interval", "新稿件发现周期": "Discovery interval",
    "SMTP 服务器": "SMTP host", "发信邮箱": "Sender email", "启用发信": "Notifications",
    "SMTP 端口": "SMTP port", "发件人名称": "Sender name", "默认收件邮箱": "Default recipients",
    "SMTP 授权码": "SMTP password", "收件人": "Recipient", "别名": "Account name", "邮箱": "Email",
    "代理地址": "Proxy", "登录方式": "Sign-in method", "ORCID 登录账号": "ORCID account",
    "用户名": "Username", "密码": "Password", "原密码": "Current password", "新密码": "New password",
}


def english_part(text):
    if text in EN:
        return EN[text]
    if match := re.fullmatch(r"(.+?)必须为有效文本，最多 (\d+) 个字符", text):
        return f"{FIELDS.get(match[1], match[1])} must be text of at most {match[2]} characters."
    if match := re.fullmatch(r"(.+?)必须是(\d+) 至 (\d+)的整数", text):
        return f"{FIELDS.get(match[1], match[1])} must be an integer from {match[2]} to {match[3]}."
    if text.endswith("必须是布尔值"):
        field = text.removesuffix("必须是布尔值")
        return f"{FIELDS.get(field, field)} must be true or false."
    if match := re.fullmatch(r"Elsevier API 返回错误状态码 (\d+)", text):
        return f"Elsevier returned HTTP {match[1]}."
    if match := re.fullmatch(r"SMTP 服务器拒绝邮件（代码 (\d+)）", text):
        return f"SMTP rejected the message (code {match[1]})."
    if match := re.fullmatch(r"SMTP 拒绝了 (\d+) 位收件人", text):
        return f"Recipients rejected by SMTP: {match[1]}."
    if match := re.fullmatch(r"时间线事件新增 (\d+) 条", text):
        return f"New timeline events: {match[1]}"
    if text.startswith("Springer 登录失败："):
        return "Springer sign-in failed: " + text.split("：", 1)[1].replace("[链接已省略]", "[link omitted]")
    prefix, separator, body = text.partition("：")
    if separator and prefix in EN:
        return EN[prefix] + ": " + body
    if separator and re.fullmatch(r"[a-f0-9-]{36}", prefix, re.I):
        return prefix + ": " + english_part(body)
    reason, suffix, _ = text.partition("。请先在 Springer 官方投稿页用 ORCID 完成登录和授权")
    if suffix:
        return EN.get(reason, "ORCID needs your attention.") + " Sign in with ORCID on Springer, authorize access and retry."
    return text


def english(text):
    return "; ".join(english_part(part) for part in text.split("；"))


def localize(data):
    # Never translate titles, publisher text, raw JSON, user settings or the audit copy of sent mail.
    if isinstance(data, list):
        return [localize(item) for item in data]
    if isinstance(data, dict):
        return {key: english(value) if key in {"error", "message", "last_error", "error_message", "change_summary"}
                and isinstance(value, str) else localize(value) for key, value in data.items()}
    return data


def jsonify(data=None, **fields):
    language = request.accept_languages.best_match(["zh-CN", "zh", "en"], default="zh-CN")
    if data is None:
        data = fields
    response = flask_jsonify(localize(data) if language == "en" else data)
    response.headers["Content-Language"] = "en" if language == "en" else "zh-CN"
    response.vary.add("Accept-Language")
    return response

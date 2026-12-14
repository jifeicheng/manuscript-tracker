import os
from pathlib import Path
from urllib.parse import urlsplit

BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SETTINGS = {
    "default_interval_minutes": 120,
    "account_discovery_interval_minutes": 360,
    "proxy_url": "",
    "notification_language": "zh-CN",
}
SQLITE_INTEGER_MAX = (1 << 63) - 1
PROXY_SCHEMES = {"http", "https", "socks5", "socks5h"}


class AppError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def database_path():
    return os.environ.get("TRACKER_DB", str(BASE_DIR / "data" / "tracker.db"))


def validate_proxy(value):
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        if (not parsed.hostname or parsed.path not in ("", "/")
                or "?" in value or "#" in value or "\\" in value
                or any(char.isspace() or ord(char) < 32 for char in value)):
            raise ValueError
        _ = parsed.port
    except ValueError:
        raise AppError("代理地址必须包含协议和主机，且不能包含路径、查询或片段") from None
    if parsed.scheme not in PROXY_SCHEMES:
        raise AppError("代理协议仅支持 http、https、socks5、socks5h")
    return value

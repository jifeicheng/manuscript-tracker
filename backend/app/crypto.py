import base64
import binascii
import os
import re
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import select

from .config import AppError
from .models import SmtpConfig, SpringerAccount, SystemSetting


def load_key(database):
    environment_key = os.environ.get("AES_SECRET_KEY")
    if environment_key is not None and len(environment_key.encode()) != 32:
        raise RuntimeError("AES_SECRET_KEY 必须是 32 字节")
    with database.write() as session:
        stored = session.get(SystemSetting, "aes_secret_key")
        if stored and not re.fullmatch(r"hex:[0-9a-fA-F]{64}", stored.value):
            raise RuntimeError("数据库 AES 密钥格式损坏，请恢复原密钥")
        if environment_key is not None:
            return environment_key.encode()
        if stored:
            return bytes.fromhex(stored.value[4:])
        smtp = session.get(SmtpConfig, 1)
        if ((smtp and smtp.encrypted_smtp_pass)
                or session.scalar(select(SpringerAccount.id).limit(1)) is not None):
            raise RuntimeError("数据库已有加密凭据，请恢复原 AES_SECRET_KEY")
        key = secrets.token_bytes(32)
        session.add(SystemSetting(key="aes_secret_key", value="hex:" + key.hex()))
        return key


class Cipher:
    def __init__(self, key):
        self.aes = AESGCM(key)

    def encrypt(self, value):
        nonce = secrets.token_bytes(12)
        return base64.b64encode(nonce + self.aes.encrypt(nonce, value.encode(), None)).decode()

    def decrypt(self, value):
        try:
            data = base64.b64decode(value, validate=True)
            return self.aes.decrypt(data[:12], data[12:], None).decode()
        except (ValueError, InvalidTag, binascii.Error):
            raise AppError("凭据解密失败，请检查主密钥和已保存的配置") from None

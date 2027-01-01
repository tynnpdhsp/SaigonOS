# SPDX-License-Identifier: Apache-2.0
import hashlib
import hmac
import re
import secrets
from pathlib import Path

FOLDER = Path("openbao")
UNSEAL_KEY = FOLDER / "unseal.key"
KEY_ID = "OPENBAO_KEY_ID"
KEY_SIZE = 32
KEY_TEXT = re.compile(r"[0-9A-Fa-f]{64}")
ROLES = ("setup", "core", "agent", "installer")
LOST_KEY = "Nếu không còn bản nào, hãy chạy saigonos keys reset --new-openbao-key."


class UnsealKeyError(Exception):
    pass


def key_id(key: str) -> str:
    return hashlib.sha256(bytes.fromhex(key)).hexdigest()[:16]


# Khóa đăng nhập của từng role tính từ khóa mở, nên chỉ cần giữ một file khi chuyển sang máy khác
def role_secret(key: str, role: str) -> str:
    return hmac.new(bytes.fromhex(key), f"saigonos {role}".encode(), hashlib.sha256).hexdigest()


def read_key(path: Path) -> str | None:
    try:
        text = path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        return None
    except UnicodeDecodeError:
        text = ""
    if not KEY_TEXT.fullmatch(text):
        raise UnsealKeyError(
            f"File {path} không phải file khóa mở OpenBao. File này có đúng 64 chữ số hệ 16."
        )
    return text


def check_key(path: Path, expected: str | None) -> str | None:
    key = read_key(path)
    if not expected:
        return key
    if key is None:
        raise UnsealKeyError(
            f"Không có file khóa mở OpenBao {path}. Hãy chép bản đã giữ riêng của file này "
            "vào đúng chỗ."
        )
    if key_id(key) != expected:
        raise UnsealKeyError(
            f"File khóa {path} không phải khóa của hệ thống này. Hãy chép đúng bản đã giữ riêng."
        )
    return key


# File nằm trong thư mục 0700, và container đọc file bằng tài khoản khác nên file cần quyền đọc
def write_shared(path: Path, text: str) -> None:
    if path.is_file() and path.read_text(encoding="ascii") == text:
        path.chmod(0o444)
        return
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    temporary.write_text(text, encoding="ascii")
    temporary.chmod(0o444)
    temporary.replace(path)


def private_folder(home: Path) -> None:
    (home / FOLDER).mkdir(exist_ok=True)
    (home / FOLDER).chmod(0o700)


def put_key(home: Path, source: Path) -> None:
    key = read_key(source)
    if key is None:
        raise UnsealKeyError(f"Không tìm thấy file khóa {source}.")
    private_folder(home)
    write_shared(home / UNSEAL_KEY, key)


def prepare(home: Path, expected: str | None) -> str:
    key = check_key(home / UNSEAL_KEY, expected) or secrets.token_hex(KEY_SIZE)
    private_folder(home)
    write_shared(home / UNSEAL_KEY, key)
    for role in ROLES:
        write_shared(home / FOLDER / f"{role}.secret", role_secret(key, role))
    write_shared(home / FOLDER / "agent.role", "agent")
    return key_id(key)

# SPDX-License-Identifier: Apache-2.0
import json
import os
import re
import threading
from datetime import datetime
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from saigonos_core.outcome import describe

MOUNT = "saigonos"
ROLE = "core"
SECRET_FILE = Path("/run/openbao/core.secret")
TIMEOUT = 5
FRACTION = re.compile(r"(\.\d{6})\d*")


class OpenBaoError(Exception):
    pass


class OpenBaoUnavailableError(OpenBaoError):
    pass


class Stored(NamedTuple):
    data: dict[str, str]
    version: int


class Version(NamedTuple):
    number: int
    created_at: datetime
    usable: bool


def moment_of(text: str) -> datetime:
    return datetime.fromisoformat(FRACTION.sub(r"\1", text))


# File khóa đăng nhập mang tên của role
def from_environment() -> "OpenBao":
    secret_file = Path(os.environ.get("OPENBAO_SECRET_FILE", SECRET_FILE))
    return OpenBao(os.environ["OPENBAO_URL"], secret_file, secret_file.stem)


class OpenBao:
    def __init__(
        self,
        url: str,
        secret_file: Path = SECRET_FILE,
        role: str = ROLE,
        timeout: float = TIMEOUT,
    ) -> None:
        parts = urlsplit(url)
        self.host = parts.hostname or ""
        self.port = parts.port
        self.secret_file = secret_file
        self.role = role
        self.timeout = timeout
        self.token = ""
        self.lock = threading.Lock()

    def call(
        self, method: str, path: str, body: dict[str, Any] | None = None, token: str = ""
    ) -> tuple[int, dict[str, Any]]:
        headers = {"X-Vault-Token": token} if token else {}
        payload = None if body is None else json.dumps(body).encode()
        connection = HTTPConnection(self.host, self.port, timeout=self.timeout)
        try:
            connection.request(method, f"/v1/{path}", body=payload, headers=headers)
            response = connection.getresponse()
            status, content = response.status, response.read()
        except (OSError, HTTPException) as error:
            raise OpenBaoUnavailableError(f"Không gọi được OpenBao: {describe(error)}") from None
        finally:
            connection.close()
        try:
            answer = json.loads(content) if content else {}
        except ValueError:
            answer = {}
        if status >= 500:
            raise OpenBaoUnavailableError(f"OpenBao trả về mã {status}")
        return status, answer if isinstance(answer, dict) else {}

    def login(self) -> str:
        try:
            secret = self.secret_file.read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError) as error:
            raise OpenBaoError(f"Không đọc được file {self.secret_file}: {error}") from None
        status, answer = self.call(
            "POST", "auth/approle/login", {"role_id": self.role, "secret_id": secret}
        )
        token = (answer.get("auth") or {}).get("client_token")
        if status != 200 or not token:
            raise OpenBaoError(f"OpenBao không cho đăng nhập, mã {status}")
        return str(token)

    def send(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> tuple[int, dict[str, Any]]:
        with self.lock:
            token = self.token = self.token or self.login()
        status, answer = self.call(method, path, body, token)
        if status != 403:
            return status, answer
        # Token hết hạn hoặc OpenBao vừa được khôi phục từ bản sao lưu
        with self.lock:
            if self.token == token:
                self.token = self.login()
            token = self.token
        return self.call(method, path, body, token)

    def expect(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any] | None:
        status, answer = self.send(method, path, body)
        if status == 404:
            return None
        if status >= 300:
            raise OpenBaoError(f"OpenBao từ chối {method} {path}, mã {status}")
        return answer.get("data") or {}

    def read(self, path: str, version: int | None = None) -> Stored | None:
        query = f"?version={version}" if version else ""
        found = self.expect("GET", f"{MOUNT}/data/{path}{query}")
        if found is None or not isinstance(found.get("data"), dict):
            return None
        return Stored(found["data"], found["metadata"]["version"])

    def write(self, path: str, data: dict[str, str]) -> int:
        saved = self.expect("POST", f"{MOUNT}/data/{path}", {"data": data})
        if not saved:
            raise OpenBaoError(f"OpenBao không lưu được {path}")
        return int(saved["version"])

    def delete(self, path: str) -> None:
        self.expect("DELETE", f"{MOUNT}/data/{path}")

    def forget(self, path: str) -> None:
        self.expect("DELETE", f"{MOUNT}/metadata/{path}")

    def names(self, path: str) -> list[str]:
        found = self.expect("LIST", f"{MOUNT}/metadata/{path}")
        return list(found.get("keys", [])) if found else []

    def versions(self, path: str) -> list[Version]:
        found = self.expect("GET", f"{MOUNT}/metadata/{path}") or {}
        listed = [
            Version(
                int(number),
                moment_of(item["created_time"]),
                not item["deletion_time"] and not item["destroyed"],
            )
            for number, item in (found.get("versions") or {}).items()
        ]
        return sorted(listed, reverse=True)

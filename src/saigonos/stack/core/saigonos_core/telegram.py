# SPDX-License-Identifier: Apache-2.0
import json
import re
import socket
import ssl
from collections.abc import Mapping
from contextlib import suppress
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from typing import Any, NamedTuple
from urllib.parse import urlsplit

from saigonos_core.outcome import FAILED, RETRY, SENT, UNKNOWN, WAIT, Outcome, describe

DEFAULT_API_URL = "https://api.telegram.org"
TIMEOUT = 10
LONG_POLL = 50
ALLOWED_UPDATES = ("message", "my_chat_member")
RECEIVED = "received"
CONFLICT = "conflict"
BLOCKED = "blocked"
HEADERS = {"Content-Type": "application/json"}
TOKEN = re.compile(r"[0-9]+:[A-Za-z0-9_-]+")
CHAT = re.compile(r"-?[0-9]+|@[A-Za-z0-9_]+")
TOPIC = re.compile(r"[1-9][0-9]{0,15}")


class TelegramSettingsError(Exception):
    pass


class TelegramError(Exception):
    pass


class Updates(NamedTuple):
    result: str
    items: list[dict[str, Any]]
    detail: str = ""
    wait: int = 0


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def message_of(title: str, body: str | None, link: str | None, site_url: str) -> dict[str, Any]:
    heading = title.strip()
    lines = [heading]
    if body and body.strip():
        lines.append(body.strip())
    if link:
        lines.append(site_url + link)
    return {
        "text": "\n".join(lines),
        "entities": [{"type": "bold", "offset": 0, "length": utf16_length(heading)}],
        "link_preview_options": {"is_disabled": True},
    }


def number(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def data_of(content: bytes) -> dict[str, Any]:
    try:
        data = json.loads(content)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def detail_of(status: int, data: dict[str, Any]) -> str:
    description = data.get("description")
    detail = f"Telegram trả về mã {status}"
    if isinstance(description, str) and description:
        detail += f": {description}"
    return detail


def parameters_of(data: dict[str, Any]) -> dict[str, Any]:
    parameters = data.get("parameters")
    return parameters if isinstance(parameters, dict) else {}


def retry_after_of(data: dict[str, Any]) -> int | None:
    retry_after = number(parameters_of(data).get("retry_after"))
    return retry_after if retry_after is not None and retry_after >= 0 else None


def outcome_of(status: int, content: bytes) -> Outcome:
    data = data_of(content)
    detail = detail_of(status, data)
    if 200 <= status < 300:
        result = data.get("result")
        if data.get("ok") is True and isinstance(result, dict):
            return Outcome(SENT, str(result.get("message_id", "")))
        return Outcome(UNKNOWN, f"{detail} nhưng nội dung trả về không cho biết tin đã được gửi")
    if status == 429:
        retry_after = retry_after_of(data)
        if retry_after is not None:
            return Outcome(WAIT, detail, retry_after)
        return Outcome(RETRY, detail)
    if status >= 500:
        return Outcome(RETRY, detail)
    if status == 403:
        return Outcome(BLOCKED, detail)
    if status >= 400:
        moved = number(parameters_of(data).get("migrate_to_chat_id"))
        if moved is not None:
            detail += f". Nhóm đã được chuyển thành supergroup. Hãy đổi mã nhóm thành {moved}"
        return Outcome(FAILED, detail)
    return Outcome(UNKNOWN, detail)


def updates_of(status: int, content: bytes) -> Updates:
    data = data_of(content)
    detail = detail_of(status, data)
    if 200 <= status < 300:
        result = data.get("result")
        if data.get("ok") is True and isinstance(result, list):
            return Updates(RECEIVED, [item for item in result if isinstance(item, dict)])
        return Updates(RETRY, [], f"{detail} nhưng nội dung trả về không có danh sách tin")
    if status == 409:
        return Updates(CONFLICT, [], detail)
    if status == 429:
        retry_after = retry_after_of(data)
        if retry_after is not None:
            return Updates(WAIT, [], detail, retry_after)
        return Updates(RETRY, [], detail)
    if status >= 500:
        return Updates(RETRY, [], detail)
    return Updates(FAILED, [], detail)


def bot_name_of(status: int, content: bytes) -> str:
    data = data_of(content)
    result = data.get("result")
    name = result.get("username") if isinstance(result, dict) else None
    detail = detail_of(status, data)
    if 200 <= status < 300:
        if data.get("ok") is True and isinstance(name, str) and name:
            return name
        detail += " nhưng nội dung trả về không có tên của bot"
    raise TelegramError(detail)


class Telegram:
    def __init__(
        self,
        api_url: str,
        token: str,
        chat_id: str = "",
        topic_id: int | None = None,
        timeout: float = TIMEOUT,
    ) -> None:
        parts = urlsplit(api_url)
        self.secure = parts.scheme == "https"
        self.host = parts.hostname or ""
        self.port = parts.port
        self.base = f"{parts.path.rstrip('/')}/bot{token}"
        self.path = f"{self.base}/sendMessage"
        self.chat_id: int | str | None = None
        if chat_id:
            self.chat_id = int(chat_id) if chat_id.lstrip("-").isdigit() else chat_id
        self.topic_id = topic_id
        self.timeout = timeout
        self.username: str | None = None
        self.polling: HTTPConnection | None = None
        self.stopping = False

    def connection(self, timeout: float | None = None) -> HTTPConnection:
        timeout = self.timeout if timeout is None else timeout
        if self.secure:
            context = ssl.create_default_context()
            return HTTPSConnection(self.host, self.port, timeout=timeout, context=context)
        return HTTPConnection(self.host, self.port, timeout=timeout)

    def send(self, message: dict[str, Any]) -> Outcome:
        body = {"chat_id": self.chat_id, **message}
        if self.topic_id is not None:
            body["message_thread_id"] = self.topic_id
        return self.deliver(body)

    def send_to(self, chat_id: int, message: dict[str, Any]) -> Outcome:
        return self.deliver({"chat_id": chat_id, **message})

    def deliver(self, body: dict[str, Any]) -> Outcome:
        payload = json.dumps(body).encode()
        connection = self.connection()
        try:
            try:
                connection.connect()
                connection.request("POST", self.path, body=payload, headers=HEADERS)
            except (OSError, HTTPException) as error:
                return Outcome(RETRY, f"Không gửi được lời gọi tới Telegram: {describe(error)}")
            try:
                response = connection.getresponse()
                content = response.read()
            except (OSError, HTTPException) as error:
                return Outcome(UNKNOWN, f"Mất kết nối khi chờ Telegram trả lời: {describe(error)}")
        finally:
            connection.close()
        return outcome_of(response.status, content)

    def post(
        self, method: str, body: dict[str, Any], timeout: float | None = None, polling: bool = False
    ) -> tuple[int, bytes]:
        connection = self.connection(timeout)
        if polling:
            self.polling = connection
        try:
            connection.connect()
            if polling and self.stopping:
                raise OSError("service core đang dừng")
            payload = json.dumps(body).encode()
            connection.request("POST", f"{self.base}/{method}", body=payload, headers=HEADERS)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            if polling:
                self.polling = None
            connection.close()

    def bot_name(self) -> str:
        if self.username is None:
            try:
                status, content = self.post("getMe", {})
            except (OSError, HTTPException) as error:
                raise TelegramError(f"Không gọi được Telegram: {describe(error)}") from None
            self.username = bot_name_of(status, content)
        return self.username

    def updates(self, offset: int, wait: int = LONG_POLL) -> Updates:
        body = {"offset": offset, "timeout": wait, "allowed_updates": list(ALLOWED_UPDATES)}
        try:
            status, content = self.post("getUpdates", body, wait + self.timeout, polling=True)
        except (OSError, HTTPException) as error:
            return Updates(RETRY, [], f"Không nhận được tin từ Telegram: {describe(error)}")
        return updates_of(status, content)

    def abort(self) -> None:
        self.stopping = True
        connection = self.polling
        sock = connection.sock if connection is not None else None
        if sock is not None:
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)


class Personal:
    def __init__(self, telegram: Telegram) -> None:
        self.telegram = telegram

    def send(self, message: dict[str, Any]) -> Outcome:
        return self.telegram.deliver(message)


def receive_of(value: str) -> bool:
    choice = value.lower()
    if choice in ("", "true"):
        return True
    if choice == "false":
        return False
    raise TelegramSettingsError("việc đọc tin của bot chỉ nhận giá trị true hoặc false")


def configured(api_url: str, token: str, chat_id: str, topic_id: str) -> Telegram | None:
    if not (token or chat_id or topic_id):
        return None
    if not token:
        raise TelegramSettingsError("thiếu token của bot")
    if topic_id and not chat_id:
        raise TelegramSettingsError("thiếu mã nhóm")
    if not TOKEN.fullmatch(token):
        raise TelegramSettingsError(
            "token của bot không có dạng <số>:<chuỗi> như token do BotFather cấp"
        )
    if chat_id and not CHAT.fullmatch(chat_id):
        raise TelegramSettingsError(
            "mã nhóm phải là số, ví dụ -1001234567890, hoặc tên nhóm dạng @ten_nhom"
        )
    if topic_id and not TOPIC.fullmatch(topic_id):
        raise TelegramSettingsError("mã chủ đề phải là số nguyên dương")
    try:
        parts = urlsplit(api_url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
        valid = valid and parts.port != 0 and not (parts.query or parts.fragment)
        valid = valid and re.fullmatch(r"[!-~]+", api_url) is not None
    except ValueError:
        valid = False
    if not valid:
        raise TelegramSettingsError("TELEGRAM_API_URL phải có dạng https://tên-máy")
    return Telegram(api_url, token, chat_id, int(topic_id) if topic_id else None)


def checked(data: Mapping[str, str], api_url: str = DEFAULT_API_URL) -> Telegram | None:
    receive_of(data.get("receive", ""))
    return configured(
        api_url, data.get("bot_token", ""), data.get("chat_id", ""), data.get("topic_id", "")
    )

# SPDX-License-Identifier: Apache-2.0
import hashlib
import time
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import get_args
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from saigonos_core.downloads import LIFETIME, attachment
from saigonos_core.files import (
    ACCESS,
    ADD_SHARE,
    CREATE,
    FIND,
    FIND_OWN,
    FIND_SHARE,
    FINISH_UPLOAD,
    LIST_SHARES,
    LOCK_OWN,
    MB,
    NOT_DOWNLOADABLE,
    REMOVE_SHARE,
    ROLE_LENGTH,
    SEARCH,
    SEARCH_LENGTH,
    SEARCH_LIMIT,
    SPOOL_SIZE,
    FileInfo,
)
from saigonos_core.kinds import KINDS
from saigonos_core.main import create_app
from saigonos_core.storage import CLEAN, QUARANTINE, StorageError

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
PNG_SIZE = len(PNG)
RECIPIENT = "3d6f0c52-8a1e-4b7a-9c2d-5e8f1a2b3c4d"
ROLE = "nghi-phep.quan-ly"
CALLER = "người gọi"
SERVICE = "core_service"
BACKGROUND = "core_service, không có người gọi"
COLUMNS = [
    "id",
    "name",
    "type",
    "size",
    "sha256",
    "status",
    "malware",
    "created_at",
    "uploaded_at",
    "scanned_at",
]


class FakeConnection:
    def __init__(self, files, caller, kind):
        self.files = files
        self.caller = caller
        self.kind = kind

    async def fetchrow(self, query, *arguments):
        self.files.queries.append((self.kind, query))
        return self.files.answer(query, arguments, self.caller, self.kind)

    async def fetch(self, query, *arguments):
        self.files.queries.append((self.kind, query, *arguments))
        if query == LIST_SHARES:
            keys = sorted(key for key in self.files.shares if key[0] == arguments[0])
            return [self.files.share_row(key) for key in keys]
        assert query == SEARCH
        found = [row for row in self.files.rows.values() if self.files.readable(row, self.caller)]
        return [self.files.visible(row) for row in found][: arguments[1]]


class FakeFiles:
    def __init__(self):
        self.rows = {}
        self.shares = {}
        self.queries = []
        self.race = None

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def session(self, caller):
        yield FakeConnection(self, caller, CALLER)

    @asynccontextmanager
    async def service_session(self, caller):
        yield FakeConnection(self, caller, SERVICE)

    @asynccontextmanager
    async def transaction(self):
        yield FakeConnection(self, None, BACKGROUND)

    def readable(self, row, caller):
        subject = caller.claims.get("sub") if caller else None
        roles = caller.realm_roles if caller else frozenset()
        granted = {("user", subject), *(("role", role) for role in roles)}
        return row["owner"] == subject or any(
            file_id == row["id"] and (kind, target) in granted
            for file_id, kind, target in self.shares
        )

    def share_row(self, key):
        return {"kind": key[1], "target": key[2], "created_at": self.shares[key]}

    def answer_share(self, query, key):
        if query == ADD_SHARE:
            if key in self.shares:
                return None
            self.shares[key] = datetime.now(UTC)
            return self.share_row(key)
        if key not in self.shares:
            return None
        row = self.share_row(key)
        if query == REMOVE_SHARE:
            del self.shares[key]
        return row

    def answer(self, query, arguments, caller, kind):
        subject = caller.claims.get("sub") if caller else None
        if query in {ADD_SHARE, FIND_SHARE, REMOVE_SHARE}:
            return self.answer_share(query, arguments)
        if query == CREATE:
            name, type, size = arguments
            row = {"id": uuid4(), "owner": subject, "name": name, "type": type, "size": size}
            row |= {"sha256": None, "status": "pending_upload", "malware": None}
            row |= {"created_at": datetime.now(UTC), "uploaded_at": None, "scanned_at": None}
            self.rows[row["id"]] = row
            return self.visible(row)
        if query == LOCK_OWN and self.race:
            self.race(self.rows, arguments[0])
        row = self.rows.get(arguments[0])
        if query == ACCESS:
            found = row is not None and self.readable(row, caller)
            return {"owned": row["owner"] == subject} if found else None
        owned_only = query in {FIND_OWN, LOCK_OWN}
        if row is None or (owned_only and row["owner"] != subject):
            return None
        if kind == CALLER and not self.readable(row, caller):
            return None
        if query == LOCK_OWN:
            return {"status": row["status"]}
        if query == FINISH_UPLOAD:
            row |= {"status": "pending_scan", "sha256": arguments[1]}
            row["uploaded_at"] = datetime.now(UTC)
        assert query in {FIND, FIND_OWN, FINISH_UPLOAD}
        return self.visible(row)

    @staticmethod
    def visible(row):
        return {name: row[name] for name in COLUMNS}


class FakeStorage:
    def __init__(self):
        self.objects = {}
        self.reads = []
        self.failure = None

    def put(self, bucket, key, body, size, sha256, content_type):
        if self.failure:
            raise self.failure
        self.objects[bucket, key] = (body.read(), size, sha256, content_type)

    def get(self, bucket, key, sink):
        self.reads.append((bucket, key))
        if self.failure:
            raise self.failure
        if (bucket, key) not in self.objects:
            raise StorageError("Kho file trả về mã 404")
        content = self.objects[bucket, key][0]
        sink.write(content)
        return hashlib.sha256(content).hexdigest()


@pytest.fixture
def files():
    return FakeFiles()


@pytest.fixture
def storage():
    return FakeStorage()


@pytest.fixture
def client(settings, files, storage, scans, steps, deliveries):
    with TestClient(
        create_app(settings, files, storage, scans, steps=steps, deliveries=deliveries)
    ) as client:
        yield client


@pytest.fixture
def owner(realm):
    return {"Authorization": f"Bearer {realm.token()}"}


@pytest.fixture
def stranger(realm):
    return {"Authorization": f"Bearer {realm.token(sub='nguoi-khac')}"}


@pytest.fixture
def recipient(realm):
    return {"Authorization": f"Bearer {realm.token(sub=RECIPIENT)}"}


def with_roles(realm, *roles):
    access = {"roles": ["offline_access", "authenticated", *roles]}
    return {"Authorization": f"Bearer {realm.token(sub='nguoi-co-role', realm_access=access)}"}


def share_with(client, headers, file, kind, target):
    return client.put(f"/files/{file['id']}/shares/{kind}/{target}", headers=headers)


def unshare(client, headers, file, kind, target):
    return client.delete(f"/files/{file['id']}/shares/{kind}/{target}", headers=headers)


def declare(client, headers, name="anh-may-hong.png", type="image/png", size=PNG_SIZE):
    return client.post("/files", headers=headers, json={"name": name, "type": type, "size": size})


def declared(client, headers, content=PNG, **fields):
    reply = declare(client, headers, size=len(content), **fields)
    assert reply.status_code == 201, reply.text
    return reply.json()


def upload(client, headers, file, content=PNG):
    return client.put(f"/files/{file['id']}/content", headers=headers, content=content)


def scanned(files, storage, file, status, malware=None):
    files.rows[UUID(file["id"])] |= {
        "status": status,
        "malware": malware,
        "scanned_at": datetime.now(UTC),
    }
    if status == "clean":
        storage.objects[CLEAN, file["id"]] = storage.objects.pop((QUARANTINE, file["id"]))


def clean_file(client, files, storage, headers, content=PNG, **fields):
    file = declared(client, headers, content, **fields)
    assert upload(client, headers, file, content).status_code == 200
    scanned(files, storage, file, "clean")
    return file


def link_for(client, headers, file):
    return client.post(f"/files/{file['id']}/download-url", headers=headers)


def parts_of(url):
    parts = urlsplit(url)
    query = {name: value for name, [value] in parse_qs(parts.query).items()}
    return parts.path.removeprefix("/core"), query


def download(client, url, **changes):
    path, query = parts_of(url)
    return client.get(path, params=query | changes)


def test_declared_file_waits_for_upload_and_belongs_to_caller(client, files, owner, settings):
    reply = declare(client, owner)

    body = reply.json()
    row = files.rows[next(iter(files.rows))]
    assert reply.status_code == 201
    assert body["status"] == "pending_upload"
    assert (body["name"], body["type"], body["size"]) == ("anh-may-hong.png", "image/png", PNG_SIZE)
    assert (body["sha256"], body["uploaded_at"]) == (None, None)
    assert body["upload_url"] == f"{settings.public_url}/files/{row['id']}/content"
    assert row["owner"] == "4f1b0c0e-nguoi-dung"
    assert files.queries == [(SERVICE, CREATE)]


def test_declared_type_is_stored_in_lower_case(client, files, owner):
    body = declared(client, owner, type="IMAGE/PNG")

    assert body["type"] == "image/png"


def test_declared_name_is_stored_in_composed_form(client, owner):
    body = declared(client, owner, name="a\u0300nh.png")

    assert body["name"] == "\u00e0nh.png"


@pytest.mark.parametrize("type", ["application/x-msdownload", "text/html", "image/svg+xml", ""])
def test_type_outside_list_is_refused(client, files, owner, type):
    reply = declare(client, owner, name="a.png", type=type)

    assert reply.status_code == 415
    assert reply.json()["detail"].endswith(f"Các loại file được phép gồm {', '.join(KINDS)}")
    assert files.rows == {}


def test_size_up_to_limit_is_accepted(client, owner, settings):
    reply = declare(client, owner, size=settings.max_file_size * MB)

    assert reply.status_code == 201


@pytest.mark.parametrize("size", ["NaN", "Infinity", "-Infinity"])
def test_size_that_is_not_finite_number_is_refused(client, files, owner, size):
    headers = owner | {"Content-Type": "application/json"}
    content = f'{{"name": "anh-may-hong.png", "type": "image/png", "size": {size}}}'

    reply = client.post("/files", headers=headers, content=content)

    assert reply.status_code == 422
    assert [error["loc"] for error in reply.json()["detail"]] == [["body", "size"]]
    assert "input" not in reply.json()["detail"][0]
    assert files.queries == []


def test_size_over_limit_is_refused(client, files, owner, settings):
    reply = declare(client, owner, size=settings.max_file_size * MB + 1)

    assert reply.status_code == 413
    assert reply.json() == {"detail": "File vượt quá dung lượng tối đa 10 MB"}
    assert files.rows == {}


@pytest.mark.parametrize("size", [0, -1])
def test_size_must_be_positive(client, files, owner, size):
    assert declare(client, owner, size=size).status_code == 422
    assert files.rows == {}


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("anh.exe", "Tên file có loại image/png phải có phần mở rộng .png"),
        ("thu-muc/anh.png", "Tên file chứa ký tự điều khiển, dấu / hoặc dấu \\"),
        ("", "Tên file không được để trống"),
    ],
    ids=["sai-phan-mo-rong", "gach-cheo", "ten-rong"],
)
def test_name_that_breaks_a_rule_is_refused(client, files, owner, name, message):
    reply = declare(client, owner, name=name)

    assert (reply.status_code, reply.json()) == (422, {"detail": message})
    assert files.rows == {}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/files"),
        ("PUT", "/files/{id}/content"),
        ("GET", "/files/{id}"),
        ("POST", "/files/{id}/download-url"),
        ("GET", "/files?q=may"),
        ("GET", "/files/{id}/shares"),
        ("PUT", f"/files/{{id}}/shares/users/{RECIPIENT}"),
        ("DELETE", f"/files/{{id}}/shares/users/{RECIPIENT}"),
        ("PUT", f"/files/{{id}}/shares/roles/{ROLE}"),
        ("DELETE", f"/files/{{id}}/shares/roles/{ROLE}"),
    ],
)
def test_file_calls_need_token_of_logged_in_user(client, files, method, path):
    reply = client.request(method, path.format(id=uuid4()))

    assert reply.status_code == 401
    assert files.queries == []


def test_upload_puts_content_in_quarantine_and_waits_for_scan(client, files, storage, owner):
    file = declared(client, owner)

    reply = upload(client, owner, file)

    body = reply.json()
    digest = hashlib.sha256(PNG).hexdigest()
    assert reply.status_code == 200
    assert (body["status"], body["sha256"]) == ("pending_scan", digest)
    assert body["uploaded_at"] is not None
    assert storage.objects == {(QUARANTINE, file["id"]): (PNG, len(PNG), digest, "image/png")}
    assert files.queries[1:] == [
        (SERVICE, FIND_OWN),
        (SERVICE, LOCK_OWN),
        (SERVICE, FINISH_UPLOAD),
    ]


def test_upload_asks_for_scan_once_content_is_stored(client, scans, owner):
    file = declared(client, owner)

    rejected = upload(client, owner, file, b"\x00" * len(PNG))
    asked_before = scans.notified
    accepted = upload(client, owner, file)

    assert (rejected.status_code, accepted.status_code) == (422, 200)
    assert (asked_before, scans.notified) == (0, 1)


def test_upload_larger_than_memory_buffer_is_kept_whole(client, storage, owner):
    content = PNG + b"\x01" * (SPOOL_SIZE * 2)
    file = declared(client, owner, content=content)

    assert upload(client, owner, file, content).status_code == 200
    assert storage.objects[QUARANTINE, file["id"]][0] == content


@pytest.mark.parametrize("change", [1, -1], ids=["dai-hon", "ngan-hon"])
def test_content_with_other_size_is_refused(client, files, storage, owner, change):
    content = PNG + b"\x00" * 100
    file = declared(client, owner, content=content)

    reply = upload(client, owner, file, content[:change] if change < 0 else content + b"\x00")

    assert reply.status_code == 422
    assert reply.json() == {
        "detail": f"Dung lượng của nội dung khác dung lượng đã khai báo là {len(content)} byte"
    }
    assert storage.objects == {}
    assert files.rows[next(iter(files.rows))]["status"] == "pending_upload"


@pytest.mark.parametrize(
    "content",
    [b"MZ\x90\x00\x03\x00\x00\x00\x04\x00\x00\x00\xff\xff\x00\x00\xb8\x00", b"GIF89a" + PNG[6:]],
    ids=["file-chay-windows", "anh-gif"],
)
def test_content_of_other_type_is_refused(client, files, storage, owner, content):
    file = declared(client, owner, content=content)

    reply = upload(client, owner, file, content)

    assert (reply.status_code, reply.json()) == (
        422,
        {"detail": "Phần đầu của nội dung không đúng định dạng image/png"},
    )
    assert storage.objects == {}
    assert files.rows[next(iter(files.rows))]["status"] == "pending_upload"


def test_rejected_upload_can_be_sent_again(client, storage, owner):
    file = declared(client, owner)

    first = upload(client, owner, file, b"\x00" * len(PNG))
    second = upload(client, owner, file)

    assert (first.status_code, second.status_code) == (422, 200)
    assert storage.objects[QUARANTINE, file["id"]][0] == PNG


def test_file_of_other_user_cannot_be_uploaded(client, storage, owner, stranger):
    file = declared(client, owner)

    reply = upload(client, stranger, file)

    assert (reply.status_code, reply.json()) == (404, {"detail": "Không tìm thấy file"})
    assert storage.objects == {}


def test_unknown_file_cannot_be_uploaded(client, owner):
    reply = upload(client, owner, {"id": uuid4()})

    assert reply.status_code == 404


def test_uploaded_file_cannot_be_replaced(client, storage, owner):
    file = declared(client, owner)
    upload(client, owner, file)

    reply = upload(client, owner, file, PNG[:-1] + b"X")

    assert (reply.status_code, reply.json()) == (409, {"detail": "File đã được tải lên"})
    assert storage.objects[QUARANTINE, file["id"]][0] == PNG


@pytest.mark.parametrize(
    ("race", "code", "message"),
    [
        (lambda rows, key: rows[key].update(status="pending_scan"), 409, "File đã được tải lên"),
        (lambda rows, key: rows.pop(key), 404, "Không tìm thấy file"),
    ],
    ids=["da-tai-len", "da-bi-xoa"],
)
def test_upload_that_loses_race_writes_nothing(client, files, storage, owner, race, code, message):
    file = declared(client, owner)
    files.race = race

    reply = upload(client, owner, file)

    assert (reply.status_code, reply.json()) == (code, {"detail": message})
    assert storage.objects == {}


def test_upload_waits_when_storage_is_down(client, files, storage, owner):
    file = declared(client, owner)
    storage.failure = StorageError("Không kết nối được kho file")

    reply = upload(client, owner, file)
    storage.failure = None

    assert (reply.status_code, reply.json()) == (
        503,
        {"detail": "Chưa lưu được file vì kho file chưa sẵn sàng"},
    )
    assert files.rows[next(iter(files.rows))]["status"] == "pending_upload"
    assert upload(client, owner, file).status_code == 200


def test_search_runs_as_caller_and_returns_files_in_order_of_query(client, files, owner, stranger):
    first = declared(client, owner, name="ảnh máy hỏng.png")
    second = declared(client, owner, name="biên bản sửa máy.pdf", type="application/pdf")
    declared(client, stranger, name="máy của người khác.png")

    reply = client.get("/files", params={"q": "may"}, headers=owner)

    assert reply.status_code == 200
    assert [file["id"] for file in reply.json()] == [first["id"], second["id"]]
    assert files.queries[-1] == (CALLER, SEARCH, "may", 20)


def test_search_passes_limit_to_query(client, files, owner):
    for _ in range(3):
        declared(client, owner)

    reply = client.get("/files", params={"q": "may", "limit": 2}, headers=owner)

    assert reply.status_code == 200
    assert len(reply.json()) == 2
    assert files.queries[-1] == (CALLER, SEARCH, "may", 2)


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"q": ""},
        {"q": "a" * (SEARCH_LENGTH + 1)},
        {"q": "may", "limit": 0},
        {"q": "may", "limit": SEARCH_LIMIT + 1},
    ],
    ids=["thieu-q", "q-rong", "q-qua-dai", "limit-0", "limit-qua-lon"],
)
def test_search_refuses_missing_text_and_limit_out_of_range(client, files, owner, params):
    reply = client.get("/files", params=params, headers=owner)

    assert reply.status_code == 422
    assert all(query[1] != SEARCH for query in files.queries)


def test_owner_reads_file_as_caller(client, files, owner):
    file = declared(client, owner)
    upload(client, owner, file)

    reply = client.get(f"/files/{file['id']}", headers=owner)

    assert reply.status_code == 200
    assert reply.json()["status"] == "pending_scan"
    assert files.queries[-1] == (CALLER, FIND)


def test_owner_sees_name_of_malware_found_in_file(client, files, owner):
    file = declared(client, owner)
    upload(client, owner, file)
    scanned_at = datetime.now(UTC)
    files.rows[next(iter(files.rows))] |= {
        "status": "infected",
        "malware": "Eicar-Test-Signature",
        "scanned_at": scanned_at,
    }

    body = client.get(f"/files/{file['id']}", headers=owner).json()

    assert (body["status"], body["malware"]) == ("infected", "Eicar-Test-Signature")
    assert datetime.fromisoformat(body["scanned_at"]) == scanned_at


def test_file_hidden_from_caller_is_not_found(client, owner, stranger):
    file = declared(client, owner)

    reply = client.get(f"/files/{file['id']}", headers=stranger)

    assert (reply.status_code, reply.json()) == (404, {"detail": "Không tìm thấy file"})


def test_owner_gets_download_link_of_clean_file(client, files, storage, owner, settings):
    file = clean_file(client, files, storage, owner)
    before = time.time()

    reply = link_for(client, owner, file)

    body = reply.json()
    _, query = parts_of(body["download_url"])
    expires = datetime.fromisoformat(body["expires_at"]).timestamp()
    assert reply.status_code == 200
    assert body["download_url"].startswith(f"{settings.public_url}/files/{file['id']}/content?")
    assert set(query) == {"expires", "signature"}
    assert int(query["expires"]) == expires
    assert before + LIFETIME - 1 < expires <= time.time() + LIFETIME
    assert files.queries[-1] == (CALLER, FIND)
    assert storage.reads == []


@pytest.mark.parametrize(
    ("status", "message"),
    [
        ("pending_upload", "File chưa có nội dung nên chưa tải về được"),
        ("pending_scan", "File đang chờ quét mã độc nên chưa tải về được"),
        ("infected", "File có mã độc nên không tải về được"),
    ],
    ids=["pending_upload", "pending_scan", "infected"],
)
def test_file_that_is_not_clean_has_no_download_link(
    client, files, storage, owner, status, message
):
    file = declared(client, owner)
    if status != "pending_upload":
        upload(client, owner, file)
    if status == "infected":
        scanned(files, storage, file, "infected", "Eicar-Test-Signature")

    reply = link_for(client, owner, file)

    assert (reply.status_code, reply.json()) == (409, {"detail": message})


def test_every_status_except_clean_has_a_reason_for_no_download():
    statuses = set(get_args(FileInfo.model_fields["status"].annotation))

    assert set(NOT_DOWNLOADABLE) == statuses - {"clean"}


def test_file_hidden_from_caller_has_no_download_link(client, files, storage, owner, stranger):
    file = clean_file(client, files, storage, owner)

    reply = link_for(client, stranger, file)

    assert (reply.status_code, reply.json()) == (404, {"detail": "Không tìm thấy file"})
    assert files.queries[-1] == (CALLER, FIND)


def test_download_link_sends_file_without_token(client, files, storage, owner):
    name = "ảnh máy hỏng.png"
    file = clean_file(client, files, storage, owner, name=name)
    url = link_for(client, owner, file).json()["download_url"]

    reply = download(client, url)

    assert reply.status_code == 200
    assert reply.content == PNG
    assert reply.headers["content-type"] == "image/png"
    assert reply.headers["content-length"] == str(PNG_SIZE)
    assert reply.headers["content-disposition"] == attachment(name)
    assert reply.headers["x-content-type-options"] == "nosniff"
    assert reply.headers["cache-control"] == "no-store"
    assert files.queries[-1] == (BACKGROUND, FIND)
    assert storage.reads == [(CLEAN, file["id"])]


def test_text_file_is_sent_with_declared_type_only(client, files, storage, owner):
    content = "Máy 12 không lên màn hình\n".encode()
    file = clean_file(client, files, storage, owner, content, name="ghi-chu.txt", type="text/plain")
    url = link_for(client, owner, file).json()["download_url"]

    reply = download(client, url)

    assert reply.content == content
    assert reply.headers["content-type"] == "text/plain"


def test_download_link_opens_again_until_it_expires(client, files, storage, owner):
    file = clean_file(client, files, storage, owner)
    link = link_for(client, owner, file).json()
    expires = datetime.fromisoformat(link["expires_at"]).timestamp()
    links = client.app.state.downloads

    first = download(client, link["download_url"])
    client.app.state.downloads = replace(links, clock=lambda: expires)
    last_second = download(client, link["download_url"])
    client.app.state.downloads = replace(links, clock=lambda: expires + 0.001)
    expired = download(client, link["download_url"])

    assert (first.status_code, last_second.status_code) == (200, 200)
    assert (expired.status_code, expired.json()) == (403, {"detail": "Đường dẫn tải về đã hết hạn"})


@pytest.mark.parametrize(
    "changes",
    [
        {"expires": "9999999999"},
        {"signature": "0" * 64},
        {"signature": ""},
        {"expires": "", "signature": ""},
    ],
    ids=["keo-dai-han", "sua-chu-ky", "thieu-chu-ky", "thieu-ca-hai"],
)
def test_changed_download_link_is_refused(client, files, storage, owner, changes):
    file = clean_file(client, files, storage, owner)
    url = link_for(client, owner, file).json()["download_url"]

    reply = download(client, url, **changes)

    assert (reply.status_code, reply.json()) == (403, {"detail": "Đường dẫn tải về không hợp lệ"})
    assert (BACKGROUND, FIND) not in files.queries
    assert storage.reads == []


def test_download_link_of_one_file_does_not_open_another(client, files, storage, owner, stranger):
    mine = clean_file(client, files, storage, stranger)
    other = clean_file(client, files, storage, owner)
    url = link_for(client, stranger, mine).json()["download_url"]

    reply = download(client, url.replace(mine["id"], other["id"]))

    assert (reply.status_code, reply.json()) == (403, {"detail": "Đường dẫn tải về không hợp lệ"})
    assert storage.reads == []


@pytest.mark.parametrize(
    ("status", "message"),
    [
        ("pending_scan", "File đang chờ quét mã độc nên chưa tải về được"),
        ("infected", "File có mã độc nên không tải về được"),
    ],
    ids=["pending_scan", "infected"],
)
def test_signed_link_of_file_that_is_not_clean_sends_nothing(
    client, files, storage, owner, status, message
):
    file = declared(client, owner)
    upload(client, owner, file)
    if status == "infected":
        scanned(files, storage, file, "infected", "Eicar-Test-Signature")
    query, _ = client.app.state.downloads.query(UUID(file["id"]))

    reply = client.get(f"/files/{file['id']}/content?{query}")

    assert (reply.status_code, reply.json()) == (409, {"detail": message})
    assert storage.reads == []


def test_download_waits_when_storage_is_down(client, files, storage, owner):
    file = clean_file(client, files, storage, owner)
    url = link_for(client, owner, file).json()["download_url"]
    storage.failure = StorageError("Không kết nối được kho file")

    refused = download(client, url)
    storage.failure = None
    accepted = download(client, url)

    assert (refused.status_code, refused.json()) == (
        503,
        {"detail": "Chưa tải được file vì kho file chưa sẵn sàng"},
    )
    assert accepted.status_code == 200


def test_content_that_does_not_match_hash_is_not_sent(client, files, storage, owner, caplog):
    file = clean_file(client, files, storage, owner)
    url = link_for(client, owner, file).json()["download_url"]
    storage.objects[CLEAN, file["id"]] = (PNG[:-1] + b"X", PNG_SIZE, "", "image/png")

    reply = download(client, url)

    assert (reply.status_code, reply.json()) == (
        500,
        {"detail": "Nội dung của file không khớp mã băm đã ghi"},
    )
    assert f"Nội dung của file {file['id']} trong bucket clean không khớp mã băm" in caplog.text


def test_download_larger_than_memory_buffer_is_sent_whole(client, files, storage, owner):
    content = PNG + b"\x01" * (SPOOL_SIZE * 2)
    file = clean_file(client, files, storage, owner, content)
    url = link_for(client, owner, file).json()["download_url"]

    reply = download(client, url)

    assert reply.content == content
    assert reply.headers["content-length"] == str(len(content))


def test_owner_shares_file_with_user_who_then_reads_it_and_gets_link(
    client, files, storage, owner, recipient
):
    file = clean_file(client, files, storage, owner)
    before = client.get(f"/files/{file['id']}", headers=recipient)

    reply = share_with(client, owner, file, "users", RECIPIENT)

    assert before.status_code == 404
    assert reply.status_code == 201
    assert (reply.json()["kind"], reply.json()["target"]) == ("user", RECIPIENT)
    assert files.queries[-2:] == [(SERVICE, ACCESS), (SERVICE, ADD_SHARE)]
    assert client.get(f"/files/{file['id']}", headers=recipient).json()["id"] == file["id"]
    assert link_for(client, recipient, file).status_code == 200
    assert files.queries[-1] == (CALLER, FIND)


def test_sharing_again_keeps_first_share(client, files, owner):
    file = declared(client, owner)
    first = share_with(client, owner, file, "users", RECIPIENT)

    again = share_with(client, owner, file, "users", RECIPIENT)

    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert files.queries[-1] == (SERVICE, FIND_SHARE)
    assert len(files.shares) == 1


def test_revoked_user_no_longer_finds_file(client, files, storage, owner, recipient):
    file = clean_file(client, files, storage, owner)
    share_with(client, owner, file, "users", RECIPIENT)

    reply = unshare(client, owner, file, "users", RECIPIENT)

    again = unshare(client, owner, file, "users", RECIPIENT)
    assert reply.status_code == 204
    assert files.queries[-2:] == [(SERVICE, ACCESS), (SERVICE, REMOVE_SHARE)]
    assert client.get(f"/files/{file['id']}", headers=recipient).status_code == 404
    assert link_for(client, recipient, file).status_code == 404
    assert (again.status_code, again.json()) == (
        404,
        {"detail": "File chưa được chia sẻ cho người dùng hoặc role này"},
    )


def test_file_shared_with_role_is_read_only_by_users_with_that_role(
    client, files, storage, realm, owner
):
    file = clean_file(client, files, storage, owner)
    holder, other = with_roles(realm, ROLE), with_roles(realm, "nghi-phep.nhan-vien")

    reply = share_with(client, owner, file, "roles", ROLE)

    assert reply.status_code == 201
    assert (reply.json()["kind"], reply.json()["target"]) == ("role", ROLE)
    assert link_for(client, holder, file).status_code == 200
    assert link_for(client, other, file).status_code == 404
    assert unshare(client, owner, file, "roles", ROLE).status_code == 204
    assert link_for(client, holder, file).status_code == 404


def test_only_owner_shares_file_and_sees_its_shares(client, files, owner, recipient, stranger):
    file = declared(client, owner)
    share_with(client, owner, file, "users", RECIPIENT)
    calls = [
        ("PUT", f"/files/{file['id']}/shares/roles/{ROLE}"),
        ("DELETE", f"/files/{file['id']}/shares/users/{RECIPIENT}"),
        ("GET", f"/files/{file['id']}/shares"),
    ]

    for method, path in calls:
        shared = client.request(method, path, headers=recipient)
        hidden = client.request(method, path, headers=stranger)
        assert (shared.status_code, shared.json()) == (
            403,
            {"detail": "Chỉ chủ file mới chia sẻ được file"},
        )
        assert (hidden.status_code, hidden.json()) == (404, {"detail": "Không tìm thấy file"})
    assert len(files.shares) == 1


def test_owner_lists_shares_of_file(client, files, owner):
    file = declared(client, owner)
    share_with(client, owner, file, "users", RECIPIENT)
    share_with(client, owner, file, "roles", ROLE)

    reply = client.get(f"/files/{file['id']}/shares", headers=owner)

    assert reply.status_code == 200
    assert sorted((share["kind"], share["target"]) for share in reply.json()) == [
        ("role", ROLE),
        ("user", RECIPIENT),
    ]
    assert files.queries[-1] == (SERVICE, LIST_SHARES, UUID(file["id"]))


@pytest.mark.parametrize(
    ("kind", "target"),
    [
        ("users", "khong-phai-uuid"),
        ("roles", "co%20dau%20cach"),
        ("roles", "-bat-dau-bang-gach"),
        ("roles", "a" * (ROLE_LENGTH + 1)),
    ],
    ids=["user-khong-phai-uuid", "role-co-dau-cach", "role-bat-dau-bang-gach", "role-qua-dai"],
)
def test_share_target_must_be_user_id_or_role_name(client, files, owner, kind, target):
    file = declared(client, owner)
    count = len(files.queries)

    reply = share_with(client, owner, file, kind, target)

    assert reply.status_code == 422
    assert len(files.queries) == count


def test_search_finds_file_shared_with_caller(client, files, owner, recipient):
    file = declared(client, owner, name="bao-cao-thang.pdf", type="application/pdf")
    declared(client, owner, name="ban-nhap.pdf", type="application/pdf")
    share_with(client, owner, file, "users", RECIPIENT)

    reply = client.get("/files", params={"q": "bao cao"}, headers=recipient)

    assert [found["id"] for found in reply.json()] == [file["id"]]


def test_api_document_describes_share_calls(client):
    paths = client.get("/openapi.json").json()["paths"]

    for target in ("users/{user_id}", "roles/{role}"):
        share = paths[f"/files/{{file_id}}/shares/{target}"]
        assert set(share["put"]["responses"]) >= {"200", "201", "401", "403", "404", "422"}
        assert set(share["delete"]["responses"]) >= {"204", "401", "403", "404", "422"}
    assert set(paths["/files/{file_id}/shares"]["get"]["responses"]) >= {"200", "401", "403"}


def test_api_document_describes_file_calls(client):
    paths = client.get("/openapi.json").json()["paths"]

    upload_body = paths["/files/{file_id}/content"]["put"]["requestBody"]
    assert set(paths["/files"]["post"]["responses"]) >= {"201", "401", "413", "415", "422"}
    assert set(paths["/files/{file_id}/content"]["put"]["responses"]) >= {"200", "404", "409"}
    assert upload_body["content"] == {
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
    }
    assert set(paths["/files/{file_id}"]["get"]["responses"]) >= {"200", "401", "404"}
    assert set(paths["/files"]["get"]["responses"]) >= {"200", "401", "422"}


def test_api_document_describes_download_calls(client):
    paths = client.get("/openapi.json").json()["paths"]

    link = paths["/files/{file_id}/download-url"]["post"]
    sent = paths["/files/{file_id}/content"]["get"]
    assert set(link["responses"]) >= {"200", "401", "404", "409"}
    assert "security" in link
    assert set(sent["responses"]) >= {"200", "403", "404", "409", "500", "503"}
    assert sent["responses"]["200"]["content"] == {
        "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
    }
    assert {parameter["name"] for parameter in sent["parameters"]} == {
        "file_id",
        "expires",
        "signature",
    }
    assert "security" not in sent

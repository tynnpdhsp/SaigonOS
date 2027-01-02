# SPDX-License-Identifier: Apache-2.0
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from saigonos_core import console, system
from saigonos_core.clamav import ClamAVUnavailableError
from saigonos_core.console import (
    ADMIN_ONLY,
    LARGEST_PACKAGE,
    NO_INSTALLER,
    NO_JOB,
    NO_PACKAGE,
    NOT_CHECKED,
    NOT_SCANNED,
    PART_SIZE,
    PARTIAL,
    TOO_LARGE,
)
from saigonos_core.main import create_app

NOW = datetime.now(UTC)
CALLS = [
    ("GET", "/console/api/apps"),
    ("POST", "/console/api/packages"),
    ("PUT", f"/console/api/packages/{uuid4()}/parts/0"),
    ("POST", "/console/api/jobs"),
    ("GET", "/console/api/jobs"),
    ("GET", "/console/api/jobs/1"),
    ("GET", "/console/api/system"),
]
MANIFEST = {
    "name": "don-tu",
    "title": "Đơn từ",
    "version": "1.2.0",
    "ui": "ui",
    "processes": "processes",
    "roles": [{"name": "don-tu.can-bo", "description": "Xử lý đơn"}],
    "services": [
        {"name": "ai", "url": "https://ai.example.com", "key": "DON_TU_AI_KEY"},
        {"name": "sms", "url": "https://sms.example.com", "key": "DON_TU_SMS_KEY"},
        {"name": "ban-do", "url": "https://bando.example.com"},
    ],
}
PROCESS = """<?xml version="1.0" encoding="UTF-8"?>
<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL">
  <bpmn:process id="don_tu.duyet" name="Duyệt đơn" isExecutable="true" />
</bpmn:definitions>
"""


def app_row(**changes):
    row = {
        "name": "don-tu",
        "title": "Đơn từ",
        "version": "1.2.0",
        "manifest": json.dumps(MANIFEST),
        "applied_at": NOW,
        "removed_at": None,
    }
    return row | changes


class FakeConsole:
    def __init__(self):
        self.apps = [app_row()]
        self.packages = {}
        self.jobs = {}
        self.tokens = {}
        self.checked = set()
        self.callers = []
        self.state = {
            "seen_at": datetime.now(UTC),
            "disk_free": 5,
            "disk_total": 9,
            "backups": json.dumps(
                [{"name": "saigonos-1.tar.gz", "size": 7, "created_at": NOW.isoformat()}]
            ),
        }

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        self.callers.append(caller.claims["sub"])
        yield self

    async def fetch(self, query, *values):
        if query == console.APPS:
            return self.apps
        if query == console.PARTS:
            return [{"part": part} for part in sorted(self.packages[values[0]]["parts"])]
        assert query == console.JOBS
        kept = [job for job in self.jobs.values() if job["action"] != "check"]
        return [
            {name: job[name] for name in job if name not in ("lines", "plan")}
            for job in reversed(kept)
        ][: values[0]]

    async def fetchrow(self, query, *values):
        if query == system.STATE:
            return self.state
        if query == console.FIND_PACKAGE:
            return self.packages.get(values[0])
        assert query == console.JOB
        return self.jobs.get(values[0])

    async def fetchval(self, query, *values):
        if query == console.ADD_PACKAGE:
            package_id = uuid4()
            self.packages[package_id] = {"id": package_id, "size": values[1], "parts": {}}
            return package_id
        if query == console.PART:
            return self.packages[values[0]]["parts"][values[1]]
        if query == console.CHECKED:
            return values[0] in self.checked
        assert query == console.ADD_JOB
        job_id = len(self.jobs) + 1
        self.jobs[job_id] = {
            "id": job_id,
            "action": values[0],
            "app": values[1],
            "package_id": values[2],
            "status": "waiting",
            "requested_name": values[4],
            "created_at": NOW,
            "finished_at": None,
            "keys": values[5],
            "lines": [],
            "plan": None,
        }
        return job_id

    async def execute(self, query, *values):
        if query == console.ADD_PART:
            self.packages[values[0]]["parts"].setdefault(values[1], values[2])
        elif query == console.DROP_PACKAGE:
            del self.packages[values[0]]
        else:
            assert query == console.SIGN_JOB
            self.tokens[values[0]] = values[1]


class FakeClamAV:
    def __init__(self):
        self.malware = None
        self.failure = None
        self.scanned = []

    def scan(self, content):
        if self.failure:
            raise self.failure
        self.scanned.append(content.read())
        return self.malware


@pytest.fixture
def database():
    return FakeConsole()


@pytest.fixture
def clamav():
    return FakeClamAV()


@pytest.fixture
def client(settings, database, clamav, scans, steps, deliveries, vault, keys, channels, tmp_path):
    vault.write("apps/don-tu/DON_TU_AI_KEY", {"value": "khoa"})
    app = create_app(
        settings,
        database,
        scans=scans,
        steps=steps,
        deliveries=deliveries,
        keys=keys,
        channels=channels,
    )
    app.state.clamav = clamav
    app.state.apps_folder = tmp_path
    folder = tmp_path / "don-tu" / "processes"
    folder.mkdir(parents=True)
    (folder / "duyet.bpmn").write_text(PROCESS, encoding="utf-8")
    with TestClient(app, follow_redirects=False) as client:
        yield client


def token_of(realm, **changes):
    claims = {
        "azp": "console",
        "amr": ["pwd", "otp"],
        "realm_access": {"roles": ["authenticated", "admin"]},
        "family_name": "Lê Gia",
        "given_name": "Bảo",
    }
    return realm.token(**(claims | changes))


@pytest.fixture
def admin(realm):
    return {"Authorization": f"Bearer {token_of(realm)}"}


@pytest.mark.parametrize(("method", "path"), CALLS)
def test_call_needs_token(client, method, path):
    assert client.request(method, path).status_code == 401


@pytest.mark.parametrize(("method", "path"), CALLS)
@pytest.mark.parametrize(
    "changes",
    [
        {"realm_access": {"roles": ["authenticated"]}},
        {"amr": ["pwd"]},
        {"azp": "don-tu"},
    ],
    ids=["khong-phai-admin", "khong-otp", "client-khac"],
)
def test_call_needs_admin_signed_in_to_console_with_otp(
    client, realm, database, method, path, changes
):
    headers = {"Authorization": f"Bearer {token_of(realm, **changes)}"}

    reply = client.request(method, path, headers=headers)

    assert (reply.status_code, reply.json()["detail"]) == (403, ADMIN_ONLY)
    assert database.callers == []


def test_apps_come_with_roles_processes_and_state_of_keys(client, admin):
    [app] = client.get("/console/api/apps", headers=admin).json()

    assert (app["name"], app["title"], app["version"]) == ("don-tu", "Đơn từ", "1.2.0")
    assert (app["installed"], app["ui"], app["processes"]) == (True, True, ["Duyệt đơn"])
    assert app["roles"] == MANIFEST["roles"]
    assert {item["name"]: item["ready"] for item in app["services"]} == {
        "ai": True,
        "sms": False,
        "ban-do": True,
    }


def test_app_with_entities_has_pages_without_ui_folder(client, admin, database):
    manifest = {key: MANIFEST[key] for key in ("name", "title", "version", "roles")}
    database.apps = [
        app_row(manifest=json.dumps(manifest | {"entities": [{"name": "loai_don"}]})),
        app_row(name="don-la", manifest=json.dumps(manifest)),
    ]

    found = client.get("/console/api/apps", headers=admin).json()

    assert [app["ui"] for app in found] == [True, False]
    assert [app["editable"] for app in found] == [True, False]


def test_app_with_code_of_its_own_is_not_editable(client, admin, database):
    database.apps = [app_row(manifest=json.dumps(MANIFEST | {"entities": [{"name": "loai_don"}]}))]

    [app] = client.get("/console/api/apps", headers=admin).json()

    assert (app["ui"], app["editable"]) == (True, False)


def test_removed_app_stays_in_list_and_unfinished_app_does_not(client, admin, database):
    database.apps = [
        app_row(applied_at=None, removed_at=NOW),
        app_row(name="do-dang", title=None, version=None, manifest=None, applied_at=None),
    ]

    [app] = client.get("/console/api/apps", headers=admin).json()

    assert (app["installed"], app["ui"], app["processes"]) == (False, False, [])
    assert app["removed_at"] is not None


def test_app_with_unreadable_process_is_still_listed(client, admin, tmp_path):
    (tmp_path / "don-tu" / "processes" / "hong.bpmn").write_text("<bpmn", encoding="utf-8")

    [app] = client.get("/console/api/apps", headers=admin).json()

    assert app["processes"] == ["Duyệt đơn"]


def upload(client, admin, content, size=None):
    reply = client.post(
        "/console/api/packages",
        headers=admin,
        json={"name": "don-tu.zip", "size": size or len(content)},
    )
    assert reply.status_code == 201
    package = reply.json()
    assert package["part_size"] == PART_SIZE
    for part, at in enumerate(range(0, len(content), PART_SIZE)):
        sent = client.put(
            f"/console/api/packages/{package['id']}/parts/{part}",
            headers=admin,
            content=content[at : at + PART_SIZE],
        )
        assert sent.status_code == 204
    return package["id"]


def test_package_is_uploaded_in_parts_scanned_and_checked(client, admin, database, clamav, realm):
    content = bytes(range(256)) * 5000

    package_id = upload(client, admin, content)
    job = {"action": "check", "package_id": package_id}
    reply = client.post("/console/api/jobs", headers=admin, json=job)

    assert (reply.status_code, reply.json()) == (202, {"id": 1})
    assert clamav.scanned == [content]
    assert database.tokens == {1: admin["Authorization"].removeprefix("Bearer ")}
    assert database.jobs[1]["requested_name"] == "Lê Gia Bảo"
    assert set(database.callers) == {realm.subject}


def test_same_part_sent_again_is_kept_once(client, admin, database):
    package_id = upload(client, admin, b"goi")

    again = client.put(
        f"/console/api/packages/{package_id}/parts/0", headers=admin, content=b"khac"
    )

    assert again.status_code == 204
    [package] = database.packages.values()
    assert package["parts"] == {0: b"goi"}


@pytest.mark.parametrize(
    ("part", "content", "status", "detail"),
    [
        (0, bytes(PART_SIZE + 1), 413, TOO_LARGE),
        (0, b"", 422, PARTIAL),
        (LARGEST_PACKAGE // PART_SIZE, b"x", 422, PARTIAL),
        (-1, b"x", 422, PARTIAL),
        (0, b"x", 404, NO_PACKAGE),
    ],
    ids=["qua-lon", "rong", "qua-nhieu-phan", "so-am", "khong-co-goi"],
)
def test_wrong_part_is_refused(client, admin, part, content, status, detail):
    reply = client.put(
        f"/console/api/packages/{uuid4()}/parts/{part}", headers=admin, content=content
    )

    assert (reply.status_code, reply.json()["detail"]) == (status, detail)


@pytest.mark.parametrize("size", [0, LARGEST_PACKAGE + 1])
def test_size_of_package_is_limited(client, admin, size):
    reply = client.post("/console/api/packages", headers=admin, json={"name": "a", "size": size})

    assert reply.status_code == 422


def test_package_with_malware_is_dropped(client, admin, database, clamav):
    clamav.malware = "Eicar-Signature"
    package_id = upload(client, admin, b"goi")

    reply = client.post(
        "/console/api/jobs", headers=admin, json={"action": "check", "package_id": package_id}
    )

    assert reply.status_code == 422
    assert reply.json()["detail"] == "Gói ứng dụng có mã độc Eicar-Signature nên bị từ chối"
    assert (database.packages, database.jobs) == ({}, {})


@pytest.mark.parametrize(
    ("size", "failure", "status", "detail"),
    [(9, None, 409, PARTIAL), (None, ClamAVUnavailableError("tắt"), 503, NOT_SCANNED)],
    ids=["thieu-phan", "clamav-tat"],
)
def test_package_not_scanned_is_not_checked(
    client, admin, database, clamav, size, failure, status, detail
):
    clamav.failure = failure
    package_id = upload(client, admin, b"goi", size)

    reply = client.post(
        "/console/api/jobs", headers=admin, json={"action": "check", "package_id": package_id}
    )

    assert (reply.status_code, reply.json()["detail"]) == (status, detail)
    assert database.jobs == {}


def test_check_of_missing_package_is_refused(client, admin):
    job = {"action": "check", "package_id": str(uuid4())}

    reply = client.post("/console/api/jobs", headers=admin, json=job)

    assert (reply.status_code, reply.json()["detail"]) == (404, NO_PACKAGE)


def test_install_needs_plan_without_problems(client, admin, database):
    package_id = upload(client, admin, b"goi")
    job = {"action": "install", "package_id": package_id}

    early = client.post("/console/api/jobs", headers=admin, json=job)
    database.checked = set(database.packages)
    later = client.post("/console/api/jobs", headers=admin, json=job)

    assert (early.status_code, early.json()["detail"]) == (409, NOT_CHECKED)
    assert later.status_code == 202


@pytest.mark.parametrize(
    "job",
    [
        {"action": "purge", "app": "don-tu"},
        {"action": "remove"},
        {"action": "remove", "app": "Don Tu"},
        {"action": "install"},
        {"action": "check", "package_id": str(uuid4()), "app": "don-tu"},
    ],
    ids=["xoa-han", "thieu-ten", "ten-sai", "thieu-goi", "thua-ten"],
)
def test_wrong_job_is_refused(client, admin, database, job):
    assert client.post("/console/api/jobs", headers=admin, json=job).status_code == 422
    assert database.jobs == {}


@pytest.mark.parametrize("seen", [None, NOW - timedelta(minutes=3)], ids=["chua-chay", "da-dung"])
def test_job_is_refused_while_installer_is_silent(client, admin, database, seen):
    database.state["seen_at"] = seen
    job = {"action": "remove", "app": "don-tu"}

    reply = client.post("/console/api/jobs", headers=admin, json=job)

    assert (reply.status_code, reply.json()["detail"]) == (503, NO_INSTALLER)


def test_job_list_leaves_out_checks_and_job_has_lines_and_plan(client, admin, database):
    for job in (
        {"action": "remove", "app": "don-tu"},
        {"action": "check", "package_id": upload(client, admin, b"goi")},
    ):
        assert client.post("/console/api/jobs", headers=admin, json=job).status_code == 202
    database.jobs[2] |= {"status": "done", "plan": json.dumps({"problems": []})}
    database.jobs[1]["lines"] = ["Đã gỡ route app-don-tu."]

    listed = client.get("/console/api/jobs", headers=admin).json()
    removal = client.get("/console/api/jobs/1", headers=admin).json()
    check = client.get("/console/api/jobs/2", headers=admin).json()
    missing = client.get("/console/api/jobs/3", headers=admin)

    assert [(job["id"], job["action"], job["app"]) for job in listed] == [(1, "remove", "don-tu")]
    assert (removal["lines"], removal["plan"]) == (["Đã gỡ route app-don-tu."], None)
    assert (check["status"], check["plan"]) == ("done", {"problems": []})
    assert (missing.status_code, missing.json()["detail"]) == (404, NO_JOB)


def test_page_is_open_and_runs_only_its_own_scripts(client):
    root = client.get("/console")
    page = client.get("/console/")
    script = client.get("/console/assets/console/js/app/main.js")

    assert (root.status_code, root.headers["location"]) == (308, "/console/")
    assert (page.status_code, page.headers["cache-control"]) == (200, "no-store")
    assert (script.status_code, script.headers["cache-control"]) == (200, "no-cache")
    for reply in (root, page, script):
        policy = reply.headers["content-security-policy"]
        assert "default-src 'none'" in policy
        assert "unsafe" not in policy
        assert "frame-ancestors 'none'" in policy


@pytest.mark.parametrize("path", ["ung-dung", "nguoi-dung", "he-thong"])
def test_path_of_page_returns_index(client, path):
    reply = client.get(f"/console/{path}")

    assert (reply.status_code, reply.text) == (200, client.get("/console/").text)


@pytest.mark.parametrize(
    "path",
    [
        "assets/console/js/khong-co.js",
        "assets/model/js/app/main.js",
        "assets/console/index.html",
        "js/app/main.js",
        "api/khong-co",
        "%2e%2e/console.py",
        ".git/config",
    ],
)
def test_missing_or_hidden_file_is_not_found(client, path):
    assert client.get(f"/console/{path}").status_code == 404

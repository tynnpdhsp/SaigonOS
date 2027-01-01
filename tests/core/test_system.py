# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from saigonos_core import __version__, system
from saigonos_core.clamav import ClamAVUnavailableError
from saigonos_core.storage import CLEAN, StorageError
from saigonos_core.system import Page, system_of

NOW = datetime.now(UTC)
STATE = {
    "disk_free": 5,
    "disk_total": 9,
    "backups": json.dumps(
        [{"name": "saigonos-1.tar.gz", "size": 7, "created_at": NOW.isoformat()}]
    ),
}


class FakeService:
    def __init__(self):
        self.failure = None
        self.moment = datetime(2026, 12, 28, 8, 30)

    def signatures(self):
        if self.failure:
            raise self.failure
        return self.moment

    def check(self, bucket):
        assert bucket == CLEAN
        if self.failure:
            raise self.failure


@pytest.fixture
def clamav():
    return FakeService()


@pytest.fixture
def storage():
    return FakeService()


@pytest.fixture
def pages(gateway, monkeypatch):
    gateway.routes["/tot", False] = (200, b"")
    gateway.routes["/hong", False] = (503, b"")
    names = {page.name: "/tot" for page in system.PAGES}

    def use(**changes):
        paths = names | changes
        found = tuple(
            Page(page.name, page.purpose, f"{gateway.url}{paths[page.name]}")
            for page in system.PAGES
        )
        monkeypatch.setattr(system, "PAGES", found)
        grafana = Page("grafana", "Theo dõi", f"{gateway.url}/tot")
        monkeypatch.setattr(system, "GRAFANA", grafana)

    use()
    return use


def seen(ago=timedelta()):
    return STATE | {"seen_at": datetime.now(UTC) - ago}


def read(storage, clamav, row):
    state = SimpleNamespace(storage=storage, clamav=clamav)
    request = SimpleNamespace(app=SimpleNamespace(state=state))
    return asyncio.run(system_of(request, row))


def states(found):
    return {service.name: (service.ok, service.detail) for service in found.services}


def test_working_system_lists_every_service(pages, storage, clamav):
    found = read(storage, clamav, seen())

    assert found.version == __version__
    assert {ok for ok, _ in states(found).values()} == {True}
    assert set(states(found)) == {
        "apisix",
        "centrifugo",
        "clamav",
        "core",
        "etcd",
        "installer",
        "keycloak",
        "opa",
        "openbao",
        "operaton",
        "postgres",
        "postgrest",
        "seaweedfs",
    }
    assert states(found)["clamav"][1] == "mẫu nhận diện ngày 28/12/2026"
    assert (found.disk_free, found.disk_total) == (5, 9)
    assert [backup.name for backup in found.backups] == ["saigonos-1.tar.gz"]
    assert [link.url for link in found.links] == [
        "/auth/admin/saigonos/console/",
        "/operaton/app/cockpit/",
    ]


def test_service_that_does_not_answer_comes_first(pages, storage, clamav):
    pages(operaton="/hong")
    storage.failure = StorageError("mã 500")
    clamav.failure = ClamAVUnavailableError("tắt")

    found = read(storage, clamav, seen(timedelta(minutes=5)))

    assert [service.name for service in found.services[:4]] == [
        "clamav",
        "installer",
        "operaton",
        "seaweedfs",
    ]
    assert states(found)["operaton"] == (False, "không trả lời")
    assert states(found)["installer"] == (False, "không báo trạng thái trong 90 giây qua")
    assert sum(service.ok for service in found.services) == 9


def test_refused_connection_and_unknown_signatures(pages, storage, clamav, monkeypatch, closed_url):
    monkeypatch.setattr(system, "PAGES", (Page("etcd", "Cấu hình", f"{closed_url}/health"),))
    clamav.moment = None

    found = read(storage, clamav, None)

    assert states(found)["etcd"] == (False, "không trả lời")
    assert states(found)["clamav"] == (True, None)
    assert states(found)["installer"][0] is False
    assert (found.disk_free, found.backups) == (None, [])


def test_grafana_is_checked_and_linked_only_when_monitoring_is_on(
    pages, storage, clamav, monkeypatch
):
    monkeypatch.setenv("SAIGONOS_PROFILES", "caddy,monitoring")

    found = read(storage, clamav, seen())

    assert states(found)["grafana"] == (True, None)
    assert found.links[-1].url == "/grafana/"

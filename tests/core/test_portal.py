# SPDX-License-Identifier: Apache-2.0
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient

from saigonos_core.main import create_app
from saigonos_core.portal import MINE

ROWS = [
    {"name": "nghi-phep", "title": "Nghỉ phép", "color": "teal", "logo": True},
    {"name": "phong-may", "title": "Phòng máy", "color": None, "logo": False},
]


class FakeDirectory:
    def __init__(self):
        self.calls = []

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def session(self, caller):
        assert caller.authenticated
        yield self

    async def fetch(self, query):
        self.calls.append(query)
        return ROWS


@pytest.fixture
def directory():
    return FakeDirectory()


@pytest.fixture
def client(settings, directory, scans, steps, deliveries):
    app = create_app(settings, directory, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app) as client:
        yield client


def test_signed_in_user_gets_address_logo_and_color_of_own_apps(client, directory, realm):
    refused = client.get("/me/apps")
    found = client.get("/me/apps", headers={"Authorization": f"Bearer {realm.token()}"})

    assert refused.status_code == 401
    assert found.json() == [
        {
            "name": "nghi-phep",
            "title": "Nghỉ phép",
            "url": "/apps/nghi-phep/",
            "logo": "/apps/nghi-phep/logo",
            "color": "teal",
        },
        {
            "name": "phong-may",
            "title": "Phòng máy",
            "url": "/apps/phong-may/",
            "logo": None,
            "color": "green",
        },
    ]
    assert directory.calls == [MINE]


def test_portal_page_opens_without_token(client, directory):
    page = client.get("/portal/")
    script = client.get("/portal/assets/portal/js/app/main.js")

    assert (page.status_code, script.status_code) == (200, 200)
    assert "/portal/assets/portal/js/app/main.js" in page.text
    assert "script-src 'self'" in page.headers["Content-Security-Policy"]
    assert client.get("/portal", follow_redirects=False).headers["Location"] == "/portal/"
    assert client.get("/portal/khac.js").status_code == 404
    assert directory.calls == []

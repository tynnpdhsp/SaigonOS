# SPDX-License-Identifier: Apache-2.0
import gzip
import io
import json
import re
import zipfile
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from asyncpg import UniqueViolationError
from fastapi.testclient import TestClient

from saigonos_core import console, drafts
from saigonos_core.app_templates import TEMPLATES
from saigonos_core.console import ADMIN_ONLY
from saigonos_core.drafts import SCHEMA_URL, next_version, problems_of
from saigonos_core.main import create_app
from saigonos_core.manifest import LOGO_SIZE, MANIFEST, Manifest

NOW = datetime(2026, 12, 30, 9, 0, tzinfo=UTC)
OLD = {
    "name": "don-tu",
    "title": "Đơn từ",
    "version": "1.2.0",
    "roles": [{"name": "don-tu.can-bo", "description": "Xử lý đơn"}],
    "entities": [
        {
            "name": "loai_don",
            "title": "Loại đơn",
            "fields": [{"name": "ten", "title": "Tên"}],
            "access": [{"roles": ["don-tu.can-bo"], "allow": ["read"]}],
        }
    ],
}
HIDDEN = {"name": "ghi_chu", "title": "Ghi chú", "type": "long_text"}
STORED = [
    {"entity": OLD["entities"][0], "hidden_fields": [HIDDEN]},
    {"entity": OLD["entities"][0] | {"name": "cu", "title": "Bảng cũ"}, "hidden": True},
]
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
SVG = b'<?xml version="1.0"?>\n<!-- logo -->\n<svg xmlns="http://www.w3.org/2000/svg"/>'
CODED = {"name": "viet-tay", "title": "Viết tay", "version": "0.3.0", "ui": "ui"}
SAMPLE_DAY = r"[+-]?\d+|\d{4}-\d\d-\d\d"
CALLS = [
    ("GET", "templates"),
    ("GET", "drafts"),
    ("POST", "drafts"),
    ("GET", "drafts/1"),
    ("GET", "drafts/1/model"),
    ("PUT", "drafts/1"),
    ("DELETE", "drafts/1"),
    ("POST", "drafts/1/name"),
    ("POST", "drafts/1/package"),
    ("GET", "drafts/1/package"),
    ("PUT", "drafts/1/files/sheet/abc"),
    ("GET", "drafts/1/files/sheet/abc"),
    ("PUT", "drafts/1/logo"),
    ("GET", "drafts/1/logo/logo-0123456789ab.png"),
    ("GET", "apps/don-tu/package"),
    ("GET", "apps/don-tu/versions"),
]


class FakeDrafts:
    def __init__(self):
        self.drafts = {}
        self.packages = {}
        self.files = {}
        self.apps = {
            "don-tu": {"version": "1.2.0", "manifest": json.dumps(OLD), "removed": False},
            "viet-tay": {"version": "0.3.0", "manifest": json.dumps(CODED), "removed": False},
        }
        self.versions = {
            7: json.dumps(OLD | {"title": "Đơn từ cũ"}),
            8: json.dumps(CODED | {"name": "don-tu"}),
        }

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def service_session(self, caller):
        yield self

    async def fetch(self, query, *values):
        if query == drafts.TAKEN:
            return [{"name": name} for name in [*self.apps, *(d["app"] for d in self.kept())]]
        if query == drafts.VERSIONS:
            row = {"version": "1.2.0", "installed_at": NOW, "installed_name": "Lê Gia Bảo"}
            return [{"id": 7} | row]
        assert query == drafts.DRAFTS
        names = ("id", "app", "updated_at", "updated_name")
        return [
            {name: draft[name] for name in names}
            | {
                "title": json.loads(draft["manifest"])["title"],
                "installed": self.apps.get(draft["app"], {}).get("version"),
            }
            for draft in self.kept()
        ]

    def kept(self):
        return list(self.drafts.values())

    async def fetchrow(self, query, *values):
        if query == drafts.FIND:
            return self.drafts.get(values[0])
        if query == drafts.INSTALLED:
            return self.apps.get(values[0])
        assert query == drafts.SAVE
        draft_id, revision, app, manifest, _, name = values
        if any(other["app"] == app for key, other in self.drafts.items() if key != draft_id):
            raise UniqueViolationError("trùng")
        draft = self.drafts[draft_id]
        if draft["revision"] != revision:
            return None
        draft.update(app=app, manifest=manifest, revision=revision + 1, updated_name=name)
        return {"revision": draft["revision"], "updated_at": NOW}

    async def fetchval(self, query, *values):
        if query == drafts.MODEL:
            return json.dumps(STORED) if values[0] == "don-tu" else None
        if query == drafts.OF_APP:
            return next((d["id"] for d in self.kept() if d["app"] == values[0]), None)
        if query == drafts.VERSION:
            return self.versions.get(values[0]) if values[1] == "don-tu" else None
        if query == drafts.FILE:
            return self.files.get(values)
        if query == console.ADD_PACKAGE:
            package_id = uuid4()
            self.packages[package_id] = {"name": values[0], "size": values[1], "parts": {}}
            return package_id
        assert query == drafts.ADD
        draft_id = len(self.drafts) + 1
        self.drafts[draft_id] = {
            "id": draft_id,
            "app": values[0],
            "manifest": values[1],
            "revision": 1,
            "updated_at": NOW,
            "updated_name": values[3],
            "template": values[4],
        }
        return draft_id

    async def execute(self, query, *values):
        if query == console.ADD_PART:
            self.packages[values[0]]["parts"][values[1]] = values[2]
        elif query == drafts.KEEP_FILE:
            self.files[values[:2]] = values[2]
        elif query == drafts.REPLACE:
            draft = self.drafts[values[0]]
            draft.update(manifest=values[1], revision=draft["revision"] + 1)
        else:
            assert query == drafts.DELETE
            self.drafts.pop(values[0], None)


@pytest.fixture
def database():
    return FakeDrafts()


@pytest.fixture
def client(settings, database, scans, steps, deliveries):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)
    with TestClient(app) as client:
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
def call(client, realm):
    headers = {"Authorization": f"Bearer {token_of(realm)}"}

    def send(method, path, **options):
        return client.request(method, f"/console/api/{path}", headers=headers, **options)

    return send


def new(call, **wanted):
    reply = call("POST", "drafts", json=wanted)
    assert reply.status_code == 201, reply.text
    return call("GET", f"drafts/{reply.json()['id']}").json()


def refused(reply):
    return reply.status_code, reply.json()["detail"]


@pytest.mark.parametrize(("method", "path"), CALLS)
def test_call_needs_admin_signed_in_with_otp(client, realm, method, path):
    url = f"/console/api/{path}"
    weak = {"Authorization": f"Bearer {token_of(realm, amr=['pwd'])}"}

    assert client.request(method, url).status_code == 401
    assert refused(client.request(method, url, headers=weak)) == (403, ADMIN_ONLY)


def test_blank_draft_has_name_and_roles_but_waits_for_a_table(call):
    draft = new(call, title="Nghỉ phép")

    manifest = draft["manifest"]
    assert (manifest["name"], manifest["title"]) == ("nghi-phep", "Nghỉ phép")
    assert [role["name"] for role in manifest["roles"]] == [
        "nghi-phep.quan-ly",
        "nghi-phep.nhan-vien",
    ]
    assert draft["problems"] == [{"path": ["entities"], "message": "Ứng dụng chưa có bảng nào."}]
    assert (draft["published"], draft["revision"]) == (None, 1)
    assert new(call, title="Nghỉ phép")["manifest"]["name"] == "nghi-phep-2"


@pytest.mark.parametrize("name", TEMPLATES)
def test_template_gives_draft_that_can_be_published(call, name):
    template = TEMPLATES[name]

    draft = new(call, template=name, title="Tên của tôi")

    assert draft["problems"] == []
    assert draft["manifest"]["name"] == "ten-cua-toi"
    assert draft["manifest"]["title"] == "Tên của tôi"
    assert draft["template"] == name
    assert new(call, template=name)["manifest"]["title"] == template.title


@pytest.mark.parametrize("name", TEMPLATES)
def test_samples_of_template_fit_its_tables(name):
    template = TEMPLATES[name]
    manifest = Manifest.model_validate(template.manifest | {"version": "1.0.0"})
    sizes = {entity: len(rows) for entity, rows in template.samples.items()}

    assert set(sizes) == {entity.name for entity in manifest.entities}
    for entity in manifest.entities:
        fields = {field.name: field for field in entity.fields}
        assert sizes[entity.name] >= 3
        for row in template.samples[entity.name]:
            states = {state.name for state in entity.workflow.states} if entity.workflow else set()
            known = {"parent"} if entity.part_of else {"owner", "state", "created_at"}
            assert set(row) <= {*fields, *known}
            assert row.get("state") in (states or {None})
            needed = {name for name, field in fields.items() if field.needed}
            assert {name for name in needed if fields[name].default is None} <= set(row)
            assert row.get("parent", 1) <= sizes[entity.part_of or entity.name]
            for key in row.keys() & fields.keys():
                field, value = fields[key], row[key]
                if field.type == "reference":
                    assert 1 <= value <= sizes[field.entity]
                if field.type == "choice":
                    assert value in {choice.value for choice in field.choices}
                if field.type == "date":
                    assert re.fullmatch(SAMPLE_DAY, value), (key, value)
                if field.type == "datetime":
                    assert re.fullmatch(rf"(?:{SAMPLE_DAY}) \d\d:\d\d", value), (key, value)


def test_templates_are_listed_with_their_tables(call):
    found = {item["name"]: item for item in call("GET", "templates").json()}

    assert set(found) == set(TEMPLATES)
    assert found["thiet-bi"]["tables"] == ["Thiết bị", "Phòng", "Phiếu báo hỏng"]
    assert len(found["thiet-bi"]["samples"]["thiet_bi"]) == 10


def test_installed_app_is_edited_in_one_draft_that_knows_dropped_parts(call):
    first = new(call, app="don-tu")
    again = new(call, app="don-tu")

    assert again["id"] == first["id"]
    assert first["manifest"] == OLD
    published = first["published"]
    assert (published["version"], published["manifest"]) == ("1.2.0", OLD)
    assert [item["name"] for item in published["hidden"]["fields"]["loai_don"]] == ["ghi_chu"]
    assert [item["title"] for item in published["hidden"]["entities"]] == ["Bảng cũ"]
    [listed] = call("GET", "drafts").json()
    assert (listed["title"], listed["installed"]) == ("Đơn từ", "1.2.0")
    assert listed["updated_name"] == "Lê Gia Bảo"


def test_copy_of_app_gets_its_own_name_and_roles(call):
    draft = new(call, app="don-tu", title="Đơn của phòng khác")

    assert draft["published"] is None
    assert draft["manifest"]["name"] == "don-cua-phong-khac"
    assert draft["manifest"]["version"] == "1.0.0"
    assert draft["manifest"]["entities"][0]["access"][0]["roles"] == ["don-cua-phong-khac.can-bo"]


def test_old_version_replaces_draft_only_when_asked(call):
    new(call, app="don-tu")

    asked = call("POST", "drafts", json={"app": "don-tu", "version": 7})
    replaced = new(call, app="don-tu", version=7, replace=True)

    assert refused(asked) == (409, drafts.HAS_DRAFT)
    assert (replaced["id"], replaced["revision"]) == (1, 2)
    assert replaced["manifest"]["title"] == "Đơn từ cũ"
    [version] = call("GET", "apps/don-tu/versions").json()
    assert (version["id"], version["installed_name"]) == (7, "Lê Gia Bảo")


@pytest.mark.parametrize(
    ("wanted", "expected"),
    [
        ({}, (422, drafts.NEEDS_TITLE)),
        ({"template": "khong-co"}, (404, drafts.NO_TEMPLATE)),
        ({"app": "khong-co"}, (404, drafts.NO_APP)),
        ({"app": "viet-tay"}, (409, drafts.HAS_CODE)),
        ({"app": "viet-tay", "title": "Bản sao"}, (409, drafts.HAS_CODE)),
        ({"app": "don-tu", "version": 99}, (404, drafts.NO_VERSION)),
        ({"app": "don-tu", "version": 8}, (409, drafts.HAS_CODE)),
    ],
)
def test_draft_that_has_no_source_is_refused(call, wanted, expected):
    assert refused(call("POST", "drafts", json=wanted)) == expected


def test_saving_returns_problems_with_their_place(call):
    draft = new(call, template="thiet-bi")
    manifest = draft["manifest"]
    manifest["entities"][0]["fields"][1]["title"] = ""
    manifest["ui"] = "ui"

    reply = call("PUT", f"drafts/{draft['id']}", json={"revision": 1, "manifest": manifest})

    saved = reply.json()
    assert (reply.status_code, saved["revision"]) == (200, 2)
    assert [problem["path"] for problem in saved["problems"]] == [
        ["ui"],
        ["entities", 0, "fields", 1, "title"],
    ]
    assert call("GET", f"drafts/{draft['id']}").json()["manifest"] == manifest


def test_model_for_preview_is_complete_and_waits_for_valid_draft(call):
    draft = new(call, template="thiet-bi")

    model = call("GET", f"drafts/{draft['id']}/model").json()

    assert (model["name"], model["title"]) == ("quan-ly-thiet-bi", "Quản lý thiết bị")
    assert model["roles"][0]["description"].startswith("Quản lý thiết bị")
    assert model["entities"][0]["fields"][1]["max_length"] == 200
    assert model["entities"][0]["access"][0]["own"] is False
    empty = new(call, title="Nghỉ phép")
    assert refused(call("GET", f"drafts/{empty['id']}/model")) == (409, drafts.NOT_VALID)


def test_later_save_of_old_revision_is_refused(call):
    draft = new(call, title="Nghỉ phép")
    path = f"drafts/{draft['id']}"
    body = {"revision": 1, "manifest": draft["manifest"] | {"title": "Phép năm"}}

    assert call("PUT", path, json=body).status_code == 200
    assert refused(call("PUT", path, json=body)) == (
        409,
        "Lê Gia Bảo vừa sửa bản nháp này ở nơi khác",
    )
    assert call("GET", path).json()["manifest"]["title"] == "Phép năm"


def test_saving_never_changes_name_of_app(call):
    draft = new(call, title="Nghỉ phép")
    manifest = draft["manifest"] | {"name": "don-tu"}

    call("PUT", f"drafts/{draft['id']}", json={"revision": 1, "manifest": manifest})

    assert call("GET", f"drafts/{draft['id']}").json()["manifest"]["name"] == "nghi-phep"


def test_address_changes_until_app_is_published(call):
    draft = new(call, title="Nghỉ phép")
    path = f"drafts/{draft['id']}/name"

    assert call("POST", path, json={"name": "phep-nam"}).status_code == 200
    manifest = call("GET", f"drafts/{draft['id']}").json()["manifest"]
    assert (manifest["name"], manifest["roles"][0]["name"]) == ("phep-nam", "phep-nam.quan-ly")
    assert call("POST", path, json={"name": "phep-nam"}).status_code == 200
    assert call("POST", path, json={"name": "Phép"}).status_code == 422
    for name in ("don-tu", "core", "pg-x"):
        assert refused(call("POST", path, json={"name": name})) == (409, drafts.NAME_TAKEN)
    installed = new(call, app="don-tu")
    assert refused(call("POST", f"drafts/{installed['id']}/name", json={"name": "khac"})) == (
        409,
        drafts.NAME_FIXED,
    )


def test_draft_becomes_package_of_next_version(call, database):
    draft = new(call, app="don-tu")

    reply = call("POST", f"drafts/{draft['id']}/package")

    assert reply.status_code == 201
    [package] = database.packages.values()
    content = b"".join(package["parts"].values())
    assert (package["name"], package["size"]) == ("don-tu-1.3.0.zip", len(content))
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.namelist() == [MANIFEST]
        packed = json.loads(archive.read(MANIFEST))
    assert list(packed)[:4] == ["$schema", "name", "title", "version"]
    assert (packed["$schema"], packed["version"]) == (SCHEMA_URL, "1.3.0")
    assert packed["entities"] == OLD["entities"]


def test_package_is_downloaded_from_draft_and_from_installed_app(call):
    draft = new(call, template="cong-viec")

    fresh = call("GET", f"drafts/{draft['id']}/package")
    installed = call("GET", "apps/don-tu/package")

    assert "du-an-va-cong-viec-1.0.0.zip" in fresh.headers["Content-Disposition"]
    assert "don-tu-1.2.0.zip" in installed.headers["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(installed.content)) as archive:
        assert Manifest.model_validate_json(archive.read(MANIFEST)).version == "1.2.0"
    assert refused(call("GET", "apps/viet-tay/package")) == (409, drafts.HAS_CODE)
    assert refused(call("GET", "apps/Sai_Ten/package")) == (404, drafts.NO_APP)


def test_draft_with_problems_is_not_packed(call, database):
    draft = new(call, title="Nghỉ phép")

    assert refused(call("POST", f"drafts/{draft['id']}/package")) == (409, drafts.NOT_READY)
    assert database.packages == {}


def test_deleted_draft_is_gone(call):
    draft = new(call, title="Nghỉ phép")
    path = f"drafts/{draft['id']}"

    assert call("DELETE", path).status_code == 204
    assert refused(call("GET", path)) == (404, drafts.NO_DRAFT)
    assert refused(call("PUT", path, json={"revision": 1, "manifest": {}})) == (
        404,
        drafts.NO_DRAFT,
    )


@pytest.mark.parametrize(
    ("installed", "expected"),
    [(None, "1.0.0"), ("0.1.0", "0.2.0"), ("1.9.3", "1.10.0"), ("2.0.0-beta.1", "2.1.0")],
)
def test_next_version_raises_the_middle_number(installed, expected):
    assert next_version(installed) == expected


def test_each_folder_of_code_is_a_problem():
    manifest = OLD | {"database": "database", "processes": "processes"}

    assert [problem.path for problem in problems_of(manifest)] == [["database"], ["processes"]]


def test_kinds_of_computed_fields_are_told_even_when_another_table_is_wrong(call):
    draft = new(call, template="mua-sam")
    manifest = draft["manifest"]
    order, line, goods = manifest["entities"]
    order["fields"].append(
        {"name": "han", "title": "Hạn", "type": "formula", "formula": "ngay_can + 7"}
    )
    order["fields"].append(
        {"name": "sai", "title": "Sai", "type": "formula", "formula": "khong_co * 2"}
    )
    goods["title"] = " "

    saved = call("PUT", f"drafts/{draft['id']}", json={"revision": 1, "manifest": manifest}).json()

    assert draft["kinds"] == {
        **{"de_nghi.so_dong": "number", "de_nghi.tong_tien": "number"},
        **{"dong_hang.don_gia": "number", "dong_hang.thanh_tien": "number"},
        "mat_hang.da_dat": "number",
    }
    assert saved["kinds"]["de_nghi.han"] == "date"
    assert "de_nghi.sai" not in saved["kinds"]
    assert line["fields"][2]["formula"] == "mat_hang.don_gia"


ROWS = [{"ten": "Đơn xin nghỉ"}, {"ten": "Đơn đề nghị"}]


def with_sheet(call):
    draft = new(call, title="Đơn mới")
    table = OLD["entities"][0] | {
        "access": [{"roles": ["don-moi.nhan-vien"], "allow": ["read"]}],
        "rows_from": {"sheet": "abc", "file": "don.xlsx", "count": 2, "columns": {"ten": 0}},
    }
    manifest = draft["manifest"] | {"entities": [table]}
    saved = call("PUT", f"drafts/{draft['id']}", json={"revision": 1, "manifest": manifest})
    assert (saved.status_code, saved.json()["problems"]) == (200, [])
    return draft["id"]


def test_rows_of_sheet_go_into_package_with_their_table(call):
    draft = with_sheet(call)
    path = f"drafts/{draft}"

    assert refused(call("GET", f"{path}/package")) == (
        409,
        "Dữ liệu từ Excel của bảng Loại đơn chưa sẵn sàng. Hãy mở lại mục Phát hành",
    )
    sent = call(
        "PUT", f"{path}/files/data/loai_don", content=gzip.compress(json.dumps(ROWS).encode())
    )
    assert sent.status_code == 204
    package = zipfile.ZipFile(io.BytesIO(call("GET", f"{path}/package").content))
    assert json.loads(package.read("data/loai_don.json")) == ROWS
    manifest = json.loads(package.read(MANIFEST))
    assert manifest["data"] == "data/"
    assert "rows_from" not in manifest["entities"][0]
    assert call("GET", f"{path}/model").json()["entities"][0]["name"] == "loai_don"

    call("PUT", f"{path}/files/data/loai_don", content=gzip.compress(b"[]"))
    package = zipfile.ZipFile(io.BytesIO(call("GET", f"{path}/package").content))
    assert package.namelist() == [MANIFEST]
    assert "data" not in json.loads(package.read(MANIFEST))


def test_sheet_is_kept_with_draft_and_read_back(call, monkeypatch):
    path = f"drafts/{with_sheet(call)}/files/sheet"
    rows = [[2, ["Đơn xin nghỉ", None]]]

    assert call("PUT", f"{path}/abc", content=gzip.compress(json.dumps(rows).encode())).is_success
    assert call("GET", f"{path}/abc").json() == rows
    assert refused(call("GET", f"{path}/khac")) == (
        404,
        "Không tìm thấy dữ liệu từ Excel của bản nháp",
    )
    assert refused(call("PUT", "drafts/99/files/sheet/abc", content=gzip.compress(b"[]")))[0] == 404
    assert call("PUT", f"{path}/A..b", content=gzip.compress(b"[]")).status_code == 422
    for content in (b"[]", gzip.compress(b"[]")[:-6], b""):
        assert refused(call("PUT", f"{path}/abc", content=content)) == (422, drafts.NOT_GZIP)
    monkeypatch.setattr(drafts, "LARGEST", 100)
    large = gzip.compress(b" " * 101)
    assert refused(call("PUT", f"{path}/abc", content=large)) == (413, drafts.FILE_TOO_LARGE)
    monkeypatch.setattr(console, "PART_SIZE", 10)
    assert refused(call("PUT", f"{path}/abc", content=large)) == (413, drafts.FILE_TOO_LARGE)


def logo_app(database, client, folder, logo="anh/logo.svg"):
    client.app.state.apps_folder = folder
    file = folder / "don-tu" / logo
    file.parent.mkdir(parents=True)
    file.write_bytes(SVG)
    database.apps["don-tu"]["manifest"] = json.dumps(OLD | {"logo": logo, "color": "teal"})


def content_of_package(reply):
    with zipfile.ZipFile(io.BytesIO(reply.content)) as archive:
        found = {name: archive.read(name) for name in archive.namelist()}
    return Manifest.model_validate_json(found.pop(MANIFEST)), found


def test_logo_is_kept_with_draft_and_goes_into_its_package(call):
    draft = new(call, template="thiet-bi")
    path = f"drafts/{draft['id']}"

    name = call("PUT", f"{path}/logo", content=PNG).json()["logo"]
    shown = call("GET", f"{path}/logo/{name}")
    manifest = draft["manifest"] | {"logo": name, "color": "blue"}
    call("PUT", path, json={"revision": 1, "manifest": manifest})
    model = call("GET", f"{path}/model").json()
    packed, files = content_of_package(call("GET", f"{path}/package"))

    assert name.startswith("logo-") and name.endswith(".png")
    assert (shown.content, shown.headers["Content-Type"]) == (PNG, "image/png")
    assert (model["logo"], model["color"]) == (name, "blue")
    assert (packed.logo, files) == (name, {name: PNG})


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"GIF89a", (422, drafts.NOT_LOGO)),
        (b"<html><svg></svg></html>", (422, drafts.NOT_LOGO)),
        (b"<!-- -->" * 2000, (422, drafts.NOT_LOGO)),
        (b"", (422, drafts.NOT_LOGO)),
        (PNG + b"\0" * LOGO_SIZE, (413, drafts.LOGO_TOO_LARGE)),
    ],
    ids=["gif", "html", "chu-thich", "rong", "qua-lon"],
)
def test_logo_that_is_not_a_small_image_is_refused(call, content, expected):
    draft = new(call, title="Nghỉ phép")

    assert refused(call("PUT", f"drafts/{draft['id']}/logo", content=content)) == expected


def test_draft_whose_logo_is_missing_is_not_packed(call):
    draft = new(call, template="thiet-bi")
    path = f"drafts/{draft['id']}"
    manifest = draft["manifest"] | {"logo": "logo-0123456789ab.png"}

    call("PUT", path, json={"revision": 1, "manifest": manifest})

    assert refused(call("GET", f"{path}/package")) == (409, drafts.NO_LOGO)
    assert refused(call("GET", f"{path}/logo/logo-0123456789ab.png")) == (404, drafts.NO_LOGO)


def test_draft_copy_and_package_take_logo_of_installed_app(call, client, database, tmp_path):
    logo_app(database, client, tmp_path)

    edited, copied = new(call, app="don-tu"), new(call, app="don-tu", title="Bản sao")
    installed, files = content_of_package(call("GET", "apps/don-tu/package"))

    for draft in (edited, copied):
        name = draft["manifest"]["logo"]
        assert name.startswith("logo-") and name.endswith(".svg")
        assert call("GET", f"drafts/{draft['id']}/logo/{name}").content == SVG
    assert files == {installed.logo: SVG}


def test_app_whose_logo_is_gone_is_still_edited_and_packed(call, client, database, tmp_path):
    logo_app(database, client, tmp_path)
    (tmp_path / "don-tu/anh/logo.svg").unlink()

    draft = new(call, app="don-tu")
    installed, files = content_of_package(call("GET", "apps/don-tu/package"))

    assert "logo" not in draft["manifest"]
    assert (installed.logo, files) == (None, {})

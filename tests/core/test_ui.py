# SPDX-License-Identifier: Apache-2.0
import gzip
import json
import os
from contextlib import asynccontextmanager

import asyncpg
import pytest
from fastapi.testclient import TestClient

from saigonos_core import ui as ui_module
from saigonos_core.main import create_app
from saigonos_core.ui import FIND, POLICY, STRICT

INDEX = "<!doctype html><title>Nghỉ phép</title>\n"
SCRIPT = "console.log('nghỉ phép');\n"
LARGE = "console.log('đơn nghỉ phép số', 12);\n" * 200
LARGE_PATH = "/apps/nghi-phep/thu-vien.js"
MANIFEST = '{"name": "nghi-phep"}'
ENTITY = {
    "name": "phong",
    "title": "Phòng",
    "fields": [{"name": "ten", "title": "Tên"}],
    "access": [{"roles": ["thiet-bi.quan-ly"], "allow": ["update"]}],
}


class FakeConnection:
    def __init__(self, database):
        self.database = database

    async def fetchrow(self, query, name):
        self.database.queries.append((query, name))
        if self.database.down:
            raise asyncpg.CannotConnectNowError("the database system is starting up")
        return self.database.installed.get(name)


def app_row(title, ui=None, entities=None, **look):
    modeled = entities is not None
    manifest = json.dumps({"entities": entities} | look)
    look = {"color": None, "logo": None} | look
    return {"title": title, "ui": ui, "modeled": modeled, "manifest": manifest} | look


class FakeDatabase:
    def __init__(self):
        self.installed = {
            "nghi-phep": app_row("Nghỉ phép", "web/dist/"),
            "khong-giao-dien": app_row("Không giao diện"),
            "thiet-bi": app_row("Thiết bị & phòng", entities=[ENTITY]),
            "ca-hai": app_row("Cả hai", "ui", [ENTITY]),
            "co-logo": app_row("Có logo", entities=[ENTITY], color="blue", logo="anh/logo.svg"),
        }
        self.queries = []
        self.down = False

    async def open(self):
        pass

    async def close(self):
        pass

    @asynccontextmanager
    async def transaction(self):
        yield FakeConnection(self)


@pytest.fixture
def database():
    return FakeDatabase()


@pytest.fixture
def apps(tmp_path):
    root = tmp_path / "apps"
    app = root / "nghi-phep"
    ui = app / "web" / "dist"
    (ui / "css").mkdir(parents=True)
    (ui / "con" / "sau").mkdir(parents=True)
    (ui / "index.html").write_text(INDEX, encoding="utf-8")
    (ui / "app.js").write_text(SCRIPT, encoding="utf-8")
    (ui / "thu-vien.js").write_text(LARGE, encoding="utf-8")
    (ui / "anh-lon.png").write_bytes(b"\x89PNG" + bytes(4000))
    (ui / "css" / "site.css").write_text("body { margin: 0; }\n")
    (ui / "LOGO.PNG").write_bytes(b"\x89PNG")
    (ui / "du-lieu.bin").write_bytes(b"\x00\x01")
    (ui / "con" / "sau" / "trang.html").write_text("<p>Trang</p>\n")
    (ui / ".an.js").write_text("bí mật\n")
    (app / "saigonos-app.json").write_text(MANIFEST)
    (tmp_path / "ngoai.js").write_text("ngoài thư mục\n")
    (ui / "lien-ket.js").symlink_to(tmp_path / "ngoai.js")
    (ui / "thu-muc-lien-ket").symlink_to(app, target_is_directory=True)
    os.mkfifo(ui / "ong.js")
    return root


@pytest.fixture
def client(settings, database, scans, steps, deliveries, apps):
    app = create_app(settings, database, scans=scans, steps=steps, deliveries=deliveries)
    app.state.apps_folder = apps
    with TestClient(app) as client:
        yield client


def assert_secured(reply):
    assert reply.headers["Content-Security-Policy"] == POLICY
    assert reply.headers["X-Content-Type-Options"] == "nosniff"
    assert reply.headers["Referrer-Policy"] == "same-origin"


def test_root_of_app_serves_index_without_caching(client, database):
    reply = client.get("/apps/nghi-phep/")

    assert (reply.status_code, reply.text) == (200, INDEX)
    assert reply.headers["Content-Type"] == "text/html; charset=utf-8"
    assert reply.headers["Cache-Control"] == "no-store"
    assert_secured(reply)
    assert database.queries == [(FIND, "nghi-phep")]


def test_address_without_slash_moves_to_root_of_app(client):
    reply = client.get("/apps/nghi-phep", follow_redirects=False)

    assert (reply.status_code, reply.headers["Location"]) == (308, "/apps/nghi-phep/")
    assert_secured(reply)


@pytest.mark.parametrize(
    ("path", "kind", "content"),
    [
        ("app.js", "text/javascript; charset=utf-8", SCRIPT.encode()),
        ("css/site.css", "text/css; charset=utf-8", b"body { margin: 0; }\n"),
        ("LOGO.PNG", "image/png", b"\x89PNG"),
        ("du-lieu.bin", "application/octet-stream", b"\x00\x01"),
        ("con/sau/trang.html", "text/html; charset=utf-8", b"<p>Trang</p>\n"),
    ],
    ids=["js", "css", "png", "khong-ro-loai", "thu-muc-con"],
)
def test_file_of_app_is_served_with_its_type_and_revalidated(client, path, kind, content):
    reply = client.get(f"/apps/nghi-phep/{path}")

    assert (reply.status_code, reply.content) == (200, content)
    assert reply.headers["Content-Type"] == kind
    assert reply.headers["Cache-Control"] == "no-cache"
    assert reply.headers["ETag"]
    assert reply.headers["Last-Modified"].endswith(" GMT")
    assert_secured(reply)


def test_unchanged_file_answers_304(client):
    tag = client.get("/apps/nghi-phep/app.js").headers["ETag"]

    same = client.get("/apps/nghi-phep/app.js", headers={"If-None-Match": tag})
    weak = client.get("/apps/nghi-phep/app.js", headers={"If-None-Match": f'"x", W/{tag}'})
    other = client.get("/apps/nghi-phep/app.js", headers={"If-None-Match": '"khac"'})

    assert (same.status_code, same.content) == (304, b"")
    assert weak.status_code == 304
    assert (other.status_code, other.text) == (200, SCRIPT)


def test_changed_file_gets_new_tag(client, apps):
    first = client.get("/apps/nghi-phep/app.js").headers["ETag"]
    (apps / "nghi-phep" / "web" / "dist" / "app.js").write_text(SCRIPT + "// mới\n")

    reply = client.get("/apps/nghi-phep/app.js", headers={"If-None-Match": first})

    assert reply.status_code == 200
    assert reply.headers["ETag"] != first


@pytest.mark.parametrize(
    "accepted",
    ["gzip", "gzip, deflate, br, zstd", "br;q=1.0, gzip;q=0.8", "*", "identity, *;q=0.5"],
)
def test_large_text_file_is_sent_gzipped_when_browser_accepts_it(client, accepted):
    reply = client.get(LARGE_PATH, headers={"Accept-Encoding": accepted})

    assert (reply.status_code, reply.content) == (200, LARGE.encode())
    assert reply.headers["Content-Encoding"] == "gzip"
    assert reply.headers["Vary"] == "Accept-Encoding"
    assert reply.headers["ETag"].endswith('-gzip"')
    assert int(reply.headers["Content-Length"]) < len(LARGE.encode()) // 10
    assert reply.headers["Content-Type"] == "text/javascript; charset=utf-8"
    assert_secured(reply)


@pytest.mark.parametrize("accepted", ["", "identity", "br, zstd", "gzip;q=0", "*;q=0", "gzip;q=x"])
def test_large_text_file_is_sent_plain_when_gzip_is_not_accepted(client, accepted):
    reply = client.get(LARGE_PATH, headers={"Accept-Encoding": accepted})

    assert (reply.status_code, reply.content) == (200, LARGE.encode())
    assert "Content-Encoding" not in reply.headers
    assert reply.headers["Vary"] == "Accept-Encoding"
    assert not reply.headers["ETag"].endswith('-gzip"')
    assert int(reply.headers["Content-Length"]) == len(LARGE.encode())


@pytest.mark.parametrize("path", ["app.js", "anh-lon.png"], ids=["file-nho", "anh"])
def test_small_file_and_image_are_not_gzipped(client, path):
    reply = client.get(f"/apps/nghi-phep/{path}", headers={"Accept-Encoding": "gzip"})

    assert reply.status_code == 200
    assert "Content-Encoding" not in reply.headers
    assert "Vary" not in reply.headers


def test_gzipped_and_plain_copies_have_their_own_tags(client):
    zipped = client.get(LARGE_PATH, headers={"Accept-Encoding": "gzip"})
    plain = client.get(LARGE_PATH, headers={"Accept-Encoding": "identity"})

    same = client.get(
        LARGE_PATH, headers={"Accept-Encoding": "gzip", "If-None-Match": zipped.headers["ETag"]}
    )
    other = client.get(
        LARGE_PATH, headers={"Accept-Encoding": "gzip", "If-None-Match": plain.headers["ETag"]}
    )

    assert zipped.headers["ETag"] != plain.headers["ETag"]
    assert (same.status_code, same.content) == (304, b"")
    assert same.headers["Vary"] == "Accept-Encoding"
    assert other.status_code == 200
    assert other.headers["Content-Encoding"] == "gzip"


def test_file_is_compressed_once_until_it_changes(client, apps, monkeypatch):
    sizes = []
    compress = gzip.compress

    def counted(data, **options):
        sizes.append(len(data))
        return compress(data, **options)

    ui_module.PACKED.clear()
    monkeypatch.setattr(gzip, "compress", counted)
    replies = [client.get(LARGE_PATH, headers={"Accept-Encoding": "gzip"}) for _ in range(3)]
    newer = LARGE + "// bản mới\n"
    (apps / "nghi-phep" / "web" / "dist" / "thu-vien.js").write_text(newer, encoding="utf-8")
    changed = client.get(LARGE_PATH, headers={"Accept-Encoding": "gzip"})

    assert [reply.content for reply in replies] == [LARGE.encode()] * 3
    assert changed.content == newer.encode()
    assert sizes == [len(LARGE.encode()), len(newer.encode())]


def test_cache_keeps_only_the_latest_files(client, apps):
    ui_module.PACKED.clear()
    folder = apps / "nghi-phep" / "web" / "dist"
    for number in range(ui_module.PACKED_FILES + 5):
        (folder / f"goi-{number}.js").write_text(LARGE + f"// {number}\n", encoding="utf-8")
        client.get(f"/apps/nghi-phep/goi-{number}.js", headers={"Accept-Encoding": "gzip"})

    assert len(ui_module.PACKED) == ui_module.PACKED_FILES


@pytest.mark.parametrize("path", ["don/12", "don/", "css", "con/sau/"])
def test_address_without_extension_serves_index(client, path):
    reply = client.get(f"/apps/nghi-phep/{path}")

    assert (reply.status_code, reply.text) == (200, INDEX)
    assert reply.headers["Cache-Control"] == "no-store"


def test_index_is_not_answered_with_304(client):
    tag = client.get("/apps/nghi-phep/").headers["ETag"]

    reply = client.get("/apps/nghi-phep/", headers={"If-None-Match": tag})

    assert (reply.status_code, reply.text) == (200, INDEX)


@pytest.mark.parametrize(
    "path",
    [
        "thieu.js",
        "css/thieu.css",
        "%2e%2e/saigonos-app.json",
        "..%2fsaigonos-app.json",
        "%2e%2e%2f%2e%2e%2fngoai.js",
        "con/%2e%2e/%2e%2e/%2e%2e/saigonos-app.json",
        "%2e/index.html",
        "%2ean.js",
        "css//site.css",
        "css%5csite.css",
        "app.js%00.html",
        "lien-ket.js",
        "thu-muc-lien-ket/saigonos-app.json",
        "ong.js",
        "api/notes",
        "api",
    ],
)
def test_path_outside_ui_or_through_links_is_not_found(client, path):
    reply = client.get(f"/apps/nghi-phep/{path}")

    assert reply.status_code == 404
    assert "nghi-phep" not in reply.text
    assert "ngoài thư mục" not in reply.text
    assert_secured(reply)


@pytest.mark.parametrize("name", ["chua-cai-dat", "khong-giao-dien"])
def test_app_not_installed_or_without_ui_is_not_found(client, name):
    reply = client.get(f"/apps/{name}/")
    moved = client.get(f"/apps/{name}", follow_redirects=False)

    assert (reply.status_code, reply.json()) == (
        404,
        {"detail": "Không tìm thấy giao diện của ứng dụng"},
    )
    assert moved.status_code == 404


@pytest.mark.parametrize("name", ["Nghi-Phep", "nghi_phep", "%2e%2e", "-nghi"])
def test_invalid_name_is_not_looked_up(client, database, name):
    reply = client.get(f"/apps/{name}/index.html")

    assert (reply.status_code, reply.json()) == (404, {"detail": "Không tìm thấy ứng dụng"})
    assert database.queries == []


def test_missing_index_is_reported(client, apps):
    (apps / "nghi-phep" / "web" / "dist" / "index.html").unlink()

    reply = client.get("/apps/nghi-phep/don/12")

    assert (reply.status_code, reply.json()) == (
        404,
        {"detail": "Không tìm thấy file index.html của ứng dụng"},
    )


def test_unreachable_database_gives_503(client, database):
    database.down = True

    reply = client.get("/apps/nghi-phep/")

    assert reply.status_code == 503
    assert reply.json() == {"detail": "Không kết nối được cơ sở dữ liệu"}


def test_missing_apps_folder_gives_404(client, apps):
    client.app.state.apps_folder = apps / "khong-co"

    reply = client.get("/apps/nghi-phep/")

    assert (reply.status_code, reply.json()) == (
        404,
        {"detail": "Không tìm thấy file index.html của ứng dụng"},
    )


def test_head_is_answered(client):
    reply = client.head("/apps/nghi-phep/app.js")

    assert reply.status_code == 200
    assert reply.headers["Content-Type"] == "text/javascript; charset=utf-8"


def test_other_methods_are_refused(client):
    assert client.post("/apps/nghi-phep/app.js").status_code == 405


def test_ui_routes_stay_out_of_api_document(client):
    paths = client.get("/openapi.json").json()["paths"]

    assert not [path for path in paths if path.startswith("/apps")]


@pytest.mark.parametrize("path", ["", "du-lieu/phong", "du-lieu/phong/12/sua", "assets/model/js"])
def test_app_with_entities_gets_pages_of_core(client, path):
    reply = client.get(f"/apps/thiet-bi/{path}")

    assert reply.status_code == 200
    assert "<title>Thiết bị &amp; phòng</title>" in reply.text
    assert 'src="/apps/thiet-bi/assets/model/js/app/main.js"' in reply.text
    assert "{{" not in reply.text
    assert reply.headers["Cache-Control"] == "no-store"
    assert reply.headers["Content-Security-Policy"] == STRICT["Content-Security-Policy"]


@pytest.mark.parametrize(
    "path", ["assets/model/js/app/main.js", "assets/shared/css/base.css", "assets/shared/logo.svg"]
)
def test_pages_of_core_come_with_their_files(client, path):
    reply = client.get(f"/apps/thiet-bi/{path}")

    assert reply.status_code == 200
    assert reply.headers["ETag"]
    assert reply.headers["Content-Security-Policy"] == STRICT["Content-Security-Policy"]


@pytest.mark.parametrize(
    "path",
    [
        "assets/console/js/app/main.js",
        "assets/model/index.html",
        "assets/khac.js",
        "main.js",
        "api/phong",
        "assets/../ui.py",
    ],
)
def test_other_files_of_core_are_not_served(client, path):
    assert client.get(f"/apps/thiet-bi/{path}").status_code == 404


def test_model_of_app_is_described_for_its_pages(client):
    reply = client.get("/apps/thiet-bi/model.json")

    assert reply.status_code == 200
    assert reply.headers["Cache-Control"] == "no-store"
    assert (reply.json()["name"], reply.json()["title"]) == ("thiet-bi", "Thiết bị & phòng")
    [entity] = reply.json()["entities"]
    assert (entity["name"], entity["label"]) == ("phong", "ten")
    assert entity["access"][0]["allow"] == ["read", "update"]


def test_pages_get_home_and_menu_of_the_app(client, database):
    block = {"kind": "number", "title": "Số phòng", "table": "phong"}
    row = app_row("Trường", entities=[ENTITY], home=[block], menu=[{"show": "home"}])
    database.installed["truong"] = row

    model = client.get("/apps/truong/model.json").json()

    assert model["home"] == [
        block | {"take": "count", "roles": [], "where": [], "rows": 5, "chart": "bar"}
    ]
    assert model["menu"] == [{"show": "home"}]
    assert client.get("/apps/thiet-bi/model.json").json()["home"] == []


def test_pages_wear_the_color_and_logo_of_the_app(client, apps):
    logo = '<svg xmlns="http://www.w3.org/2000/svg"/>'
    (apps / "co-logo" / "anh").mkdir(parents=True)
    (apps / "co-logo" / "anh" / "logo.svg").write_text(logo, encoding="utf-8")

    page, plain = client.get("/apps/co-logo/").text, client.get("/apps/thiet-bi/").text
    found = client.get("/apps/co-logo/logo")

    assert 'data-color="blue"' in page
    assert '<img src="/apps/co-logo/logo" alt="">' in page
    assert (found.text, found.headers["Content-Type"]) == (logo, "image/svg+xml")
    assert found.headers["Content-Security-Policy"] == STRICT["Content-Security-Policy"]
    assert 'data-color="green"' in plain
    assert '<img src="/apps/thiet-bi/assets/shared/logo.svg" alt="">' in plain
    assert client.get("/apps/thiet-bi/logo").status_code == 404
    (apps / "co-logo" / "anh" / "logo.svg").unlink()
    assert client.get("/apps/co-logo/logo").status_code == 404


def test_app_with_entities_and_its_own_ui_uses_its_own_ui(client, apps):
    (apps / "ca-hai" / "ui").mkdir(parents=True)
    (apps / "ca-hai" / "ui" / "index.html").write_text(INDEX, encoding="utf-8")

    assert client.get("/apps/ca-hai/du-lieu/phong").text == INDEX
    assert client.get("/apps/ca-hai/model.json").status_code == 404
    assert client.get("/apps/nghi-phep/model.json").status_code == 404

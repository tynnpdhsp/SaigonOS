# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path
from urllib.parse import quote

import pytest
from app_api import AppApi, claims_of, install, named, refresh

pytestmark = pytest.mark.integration

TOLD = json.loads(
    (Path(__file__).resolve().parents[1] / "screens.json").read_text(encoding="utf-8")
)
SAFE = "=&*.,()!:@"


class Desk:
    def __init__(self, stack, folder):
        roles = [{"name": name, "description": text} for name, text in TOLD["roles"].items()]
        manifest = {"name": TOLD["app"], "title": TOLD["title"], "version": "1.0.0"}
        manifest |= {"roles": roles} | {key: TOLD[key] for key in ("entities", "home", "menu")}
        (folder / "saigonos-app.json").write_text(json.dumps(manifest), encoding="utf-8")
        install(stack, folder)
        self.people = {}
        for name, person in TOLD["people"].items():
            last, _, first = person["name"].partition(" ")
            made = stack.new_user(person["unit"], person["role"])
            self.people[name] = named(stack, made, first, last)
        refresh(stack)
        self.stack = stack
        self.api = AppApi(stack, TOLD["app"])
        self.clerk, self.officer = self.people["ha"], self.people["dat"]
        self.api.wait(self.clerk, "ho_so?select=id")
        for place in TOLD["places"]:
            self.api.add(self.clerk, "noi_gui", ten=place)
        for row in TOLD["rows"]:
            someone = row.get("nguoi")
            self.api.add(
                self.clerk, "ho_so", **row | ({"nguoi": self.id(someone)} if someone else {})
            )

    def id(self, name):
        return self.people[name.removeprefix("@")].id

    def real(self, value):
        if isinstance(value, str) and value.startswith("@"):
            return self.id(value)
        if isinstance(value, list):
            return [self.real(item) for item in value]
        return value

    def query(self, text):
        for name in self.people:
            text = text.replace(f"@{name}", self.id(name))
        return quote(text, safe=SAFE)

    def rows(self, query, order="id.desc"):
        links = "noiRow:noi_gui!ho_so_noi_ref(ten)"
        path = f"ho_so?select=id,{links}&{self.query(query)}&order={quote(order, safe=SAFE)}"
        reply = self.api.call(self.clerk, "GET", path)
        assert reply.status == 200, (query, reply.body)
        return [row["id"] for row in json.loads(reply.body)]

    def ask(self, user, **ask):
        return self.api.call(user, "POST", "rpc/figures_ho_so", {"ask": ask})

    def figures(self, user, ask):
        filters = [
            {"field": name, "op": op, "value": self.real(value)}
            for name, op, value in ask.get("filters", [])
        ]
        rest = {key: value for key, value in ask.items() if key != "filters"}
        reply = self.ask(user, **{"take": [{"take": "count"}], "where": filters} | rest)
        assert reply.status == 200, (ask, reply.body)
        return json.loads(reply.body)


@pytest.fixture(scope="module")
def desk(stack, tmp_path_factory):
    return Desk(stack, tmp_path_factory.mktemp("so-ho-so"))


def whole(value):
    return int(value) if isinstance(value, float) and value.is_integer() else value


def in_order(rows):
    return sorted(json.dumps([whole(value) for value in row]) for row in rows)


def test_queries_of_the_pages_find_the_rows_of_the_preview(desk):
    found = {case["query"]: desk.rows(case["query"]) for case in TOLD["filters"]}
    assert found == {case["query"]: case["found"] for case in TOLD["filters"]}


def test_rows_are_sorted_as_in_the_preview(desk):
    found = {case["order"]: desk.rows("id=gt.0", case["order"]) for case in TOLD["sorts"]}
    assert found == {case["order"]: case["found"] for case in TOLD["sorts"]}


def test_figures_are_the_ones_of_the_preview(desk):
    for case in TOLD["figures"]:
        found = desk.figures(desk.clerk, case["ask"])
        assert in_order(found) == in_order(map(desk.real, case["found"])), case["ask"]


def test_figures_follow_the_rights_of_the_caller(desk):
    assert desk.figures(desk.officer, {}) == [[2]]
    reply = desk.stack.call(
        "POST",
        f"{desk.stack.url}/apps/{TOLD['app']}/api/rpc/figures_ho_so",
        body={"ask": {"take": [{"take": "count"}]}},
    )
    assert reply.status == 401


def test_figures_refuse_what_is_not_a_field(desk):
    for ask in TOLD["wrong"]:
        reply = desk.ask(desk.clerk, **{"take": [{"take": "count"}]} | ask)
        assert reply.status in (403, 422), (ask, reply.body)


def test_everyone_keeps_their_own_columns_and_filters(desk):
    api, mine = (
        desk.api,
        {"columns": ["loai", "han"], "filters": [{"title": "Gấp", "query": "loc=nhan.eq.gap"}]},
    )
    path = "/screens/ho_so.dang_mo"
    assert json.loads(api.core(desk.clerk, "GET", "/screens").body) == {}
    assert api.core(desk.clerk, "PUT", path, body=mine).status == 204
    assert api.core(desk.clerk, "PUT", path, body=mine | {"columns": ["han"]}).status == 204
    kept = json.loads(api.core(desk.clerk, "GET", "/screens").body)
    assert kept == {"ho_so.dang_mo": mine | {"columns": ["han"]}}
    assert json.loads(api.core(desk.officer, "GET", "/screens").body) == {}
    assert api.core(desk.clerk, "PUT", path, body={}).status == 204
    assert json.loads(api.core(desk.clerk, "GET", "/screens").body) == {}
    assert api.core(desk.clerk, "PUT", "/screens/ho_so.dang_mo;x", body={}).status == 422
    stranger = desk.stack.new_user()
    assert api.core(stranger, "GET", "/screens").status == 403


def test_portal_lists_only_apps_of_the_person_and_its_token_opens_none_of_them(desk):
    stack, app = desk.stack, TOLD["app"]

    def open_portal(user):
        reply, _ = stack.browser_login("portal", f"{stack.url}/portal/", user)
        token = json.loads(reply.body)["access_token"]
        found = stack.call("GET", f"{stack.url}/core/me/apps", token=token)
        return token, json.loads(found.body)

    token, apps = open_portal(desk.clerk)
    refused = stack.call("GET", f"{stack.url}/apps/{app}/api/ho_so?select=id", token=token)

    address = {"name": app, "title": TOLD["title"], "url": f"/apps/{app}/"}
    assert apps == [address | {"logo": None, "color": "green"}]
    assert claims_of(token)["realm_access"]["roles"] == ["authenticated"]
    assert refused.status in (401, 403)
    assert open_portal(stack.new_user())[1] == []


def test_number_of_documents_restarts_each_year_without_year_in_it(desk):
    [[schema]] = desk.stack.sql(f"SELECT schema_name FROM core.apps WHERE name = '{TOLD['app']}'")
    ask = "core.next_code('thu', '{{number:2:year}}/QD', '{day}T12:00:00+07:00')"
    days = ("2026-12-30", "2026-12-31", "2027-01-01")
    calls = ", ".join(ask.format(day=day) for day in days)
    found = desk.stack.sql(f"BEGIN; SET LOCAL ROLE {schema}; SELECT {calls}; ROLLBACK")
    assert ["01/QD", "02/QD", "01/QD"] in found

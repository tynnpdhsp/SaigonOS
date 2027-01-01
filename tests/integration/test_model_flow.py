# SPDX-License-Identifier: Apache-2.0
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from app_api import AppApi, install, named, refresh
from console_api import Console

pytestmark = pytest.mark.integration

TESTS = Path(__file__).resolve().parents[1]
FLOWS, LOANS = (
    json.loads((TESTS / f"{name}.json").read_text(encoding="utf-8"))
    for name in ("flows", "automations")
)
ENGINE = "http://127.0.0.1:8080/operaton/engine-rest"
NEVER_SEEN = "2026-01-01T00:00:00+07:00"
DAILY = "SELECT status FROM core.automation_runs WHERE automation = 'tong_hop' AND row_id IS NULL"
ODD = "Giá > 5 triệu & 'đã gồm VAT' -- <b>gấp</b>; select báo giá từ 2 nơi rồi union lại"
LEAVE = "nghi-phep"
STAFF, HEAD, CHIEF = (f"{LEAVE}.{role}" for role in ("nhan-vien", "truong-phong", "giam-doc"))


class RefusedError(Exception):
    def __init__(self, code, message):
        super().__init__(f"{code}: {message}")
        self.code = code


def wait_for(found, message, timeout=60):
    deadline = time.monotonic() + timeout
    while not (result := found()):
        assert time.monotonic() < deadline, message
        time.sleep(0.5)
    return result


def engine(stack, path):
    account = f"core:{stack.password('CORE_OPERATON_PASSWORD')}"
    command = ["exec", "-T", "operaton", "curl", "--silent", "--fail", "--user", account]
    result = stack.compose_result(*command, f"{ENGINE}{path}")
    return json.loads(result.stdout) if result.returncode == 0 else None


def steps_on_engine(stack, app, table, row):
    query = f"processInstanceBusinessKey={table}:{row}&tenantIdIn={app}"
    tasks = engine(stack, f"/task?{query}")
    return None if tasks is None else [task["taskDefinitionKey"] for task in tasks]


def zone_of(stack):
    return ZoneInfo(stack.sql("SELECT core.system_timezone()")[0][0])


def account(stack, name, unit, role):
    last, _, first = name.partition(" ")
    return named(stack, stack.new_user(unit, role), first, last)


class Office:
    def __init__(self, stack, told, folder):
        self.stack = stack
        self.told = told
        self.name = told["app"]
        self.schema = self.name.replace("-", "_")
        self.folder = folder / self.name
        self.folder.mkdir()
        self.install("1.0.0", told["entities"])
        self.api = AppApi(stack, self.name)
        self.people = {
            key: account(stack, person["name"], person["unit"], *person["roles"])
            for key, person in told["people"].items()
        }
        self.rows = {}
        refresh(stack)

    def install(self, version, entities):
        roles = [{"name": name, "description": text} for name, text in self.told["roles"].items()]
        manifest = {"name": self.name, "title": self.told["title"], "version": version}
        content = json.dumps(manifest | {"roles": roles, "entities": entities}, ensure_ascii=False)
        (self.folder / "saigonos-app.json").write_text(content, encoding="utf-8")
        return install(self.stack, self.folder)

    def clear(self):
        tables = ", ".join(f"{self.schema}.{entity['name']}" for entity in self.told["entities"])
        self.stack.sql(
            f"TRUNCATE {tables}; UPDATE core.delegations SET ended_at = now(); "
            "DELETE FROM core.app_counters; DELETE FROM core.notifications; "
            "DELETE FROM core.deleted_rows"
        )
        self.rows = {}

    def real(self, value):
        if isinstance(value, list):
            return [self.real(item) for item in value]
        if isinstance(value, str) and value.startswith("@"):
            return self.rows[value[1:]][1]
        return self.people[value].id if value in self.people else value

    def given(self, values):
        return {name: self.real(value) for name, value in values.items()}

    def call(self, key, method, path, body=None):
        reply = self.api.call(self.people[key], method, path, body)
        found = json.loads(reply.body) if reply.body else None
        if reply.status >= 400:
            raise RefusedError(found["code"], found["message"])
        return found

    def kept(self, name):
        table, row = self.rows[name]
        query = f"SELECT to_json(row) FROM {self.schema}.{table} AS row WHERE id = {row}"
        [[text]] = self.stack.sql(query)
        return json.loads(text)

    def holds(self, row, wanted):
        assert {name: row[name] for name in wanted} == self.given(wanted)

    def names(self, rows):
        known = {row: name for name, (_, row) in self.rows.items()}
        return sorted(known[row["id"]] for row in rows)

    def perform(self, step):
        verb = next(name for name in VERBS if name in step)
        getattr(self, f"do_{verb}")(step.get("as"), step)

    def do_add(self, who, step):
        table = step["add"] if "values" in step else self.told["entities"][0]["name"]
        values = step["values"] if "values" in step else step["add"]
        [added] = self.call(who, "POST", f"{table}?select=id", self.given(values))
        self.rows[step["row"]] = (table, added["id"])

    def do_act(self, who, step):
        table, row = self.rows[step["row"]]
        seen = self.call(who, "GET", f"{table}?id=eq.{row}&select=updated_at")
        body = {"item": row, "action": step["act"]}
        body |= {"seen": seen[0]["updated_at"] if seen else NEVER_SEEN}
        body |= {name: step[name] for name in ("note", "data") if name in step}
        done = self.call(who, "POST", f"rpc/act_{table}", body)
        assert done["state"] == step.get("state", done["state"])
        self.holds(self.kept(step["row"]), step.get("values", {}))

    def do_change(self, who, step):
        table, row = self.rows[step["row"]]
        path = f"{table}?id=eq.{row}&select=id"
        changed = self.call(who, "PATCH", path, self.given(step["change"]))
        assert changed == ([] if step.get("kept") else [{"id": row}])

    def do_drop(self, who, step):
        table, row = self.rows[step["drop"]]
        gone = self.call(who, "DELETE", f"{table}?id=eq.{row}&select=id")
        assert gone == [{"id": row}]

    def do_restore(self, who, step):
        table, row = self.rows[step["restore"]]
        assert self.call(who, "POST", f"rpc/restore_{table}", {"item": row}) == row

    def do_gone(self, who, step):
        named = isinstance(step["gone"], str)
        table = step["gone"] if named else self.told["entities"][0]["name"]
        rows = self.call(who, "GET", f"rpc/deleted_{table}?select=item")
        found = self.names([{"id": row["item"]} for row in rows])
        assert found == sorted(step["rows"] if named else step["gone"])

    def do_turns(self, who, step):
        table, row = self.rows[step["turns"]]
        found = self.call(who, "GET", f"rpc/turns_{table}?item={row}")
        assert [action["name"] for action in found["actions"]] == step["actions"]
        assert found["waiting"] == step["waiting"]
        if "votes" in step:
            [vote] = found["votes"]
            assert [len(vote["done"]), vote["needed"]] == step["votes"]

    def do_steps(self, who, step):
        table, row = self.rows[step["steps"]]
        found = self.call(who, "GET", f"rpc/steps_{table}?item={row}")
        assert [item["title"] for item in found] == step["titles"]
        assert [item["on_behalf"] for item in found] == step.get("behalf", [None] * len(found))

    def do_pass(self, who, step):
        table, row = self.rows[step["row"]]
        body = {"item": row, "person": self.people[step["pass"]].id}
        self.call(who, "POST", f"rpc/pass_{table}", body)

    def do_delegate(self, who, step):
        [[today]] = self.stack.sql("SELECT core.today()")
        body = {"receiver": self.people[step["delegate"]].id, "from_day": today, "to_day": today}
        reply = self.api.core(self.people[who], "POST", "/delegations", body=body)
        assert reply.status == 201, reply.body

    def do_waits(self, who, step):
        table = self.told["entities"][0]["name"]
        found = self.call(who, "GET", f"rpc/waiting_{table}?select=id")
        assert self.names(found) == sorted(step["waits"])

    def do_sees(self, who, step):
        table = self.told["entities"][0]["name"]
        assert self.names(self.call(who, "GET", f"{table}?select=id")) == sorted(step["sees"])

    def do_has(self, _, step):
        self.holds(self.kept(step["row"]), step["has"])

    def do_count(self, _, step):
        query = f"SELECT to_json(row) FROM {self.schema}.{step['count']} AS row ORDER BY id"
        found = [json.loads(line[0]) for line in self.stack.sql(query)]
        assert len(found) == step["is"]
        self.holds(found[-1] if found else {}, step.get("last", {}))

    def do_told(self, _, step):
        found = [item for item in self.notices(step["told"]) if item["title"] == step["title"]]
        assert len(found) == (0 if step.get("none") else 1)
        if "body" in step:
            assert found[0]["body"] == step["body"]

    def notices(self, who):
        reply = self.api.core(self.people[who], "GET", "/notifications?limit=50")
        assert reply.status == 200, reply.body
        return json.loads(reply.body)

    def play(self, steps):
        self.clear()
        for index, step in enumerate(steps, 1):
            refused = None
            try:
                self.perform(step)
            except RefusedError as error:
                refused = error.code
            except AssertionError as error:
                raise AssertionError(f"Bước {index} {step}: {error}") from error
            assert refused == step.get("refused"), f"Bước {index} {step}"


VERBS = ("add", "act", "change", "drop", "restore", "gone", "turns", "steps", "pass")
VERBS += ("delegate", "waits", "sees", "has", "count", "told")


@pytest.fixture(scope="module")
def office(stack, tmp_path_factory):
    return Office(stack, FLOWS, tmp_path_factory.mktemp("quy-trinh"))


@pytest.fixture(scope="module")
def loans(stack, tmp_path_factory):
    loans = Office(stack, LOANS, tmp_path_factory.mktemp("tu-dong"))
    loans.api.wait(loans.people["ql"], "nhat_ky")
    wait_for(lambda: stack.sql(DAILY) == [["done"]], "Lịch hằng ngày chưa chạy")
    return loans


@pytest.fixture(scope="module")
def console(stack):
    return Console(stack)


@pytest.mark.parametrize("place", range(len(FLOWS["cases"])))
def test_workflow_gives_the_same_result_as_the_preview(office, place):
    office.play(FLOWS["cases"][place]["steps"])


@pytest.mark.parametrize("place", range(len(LOANS["cases"])))
def test_automations_give_the_same_result_as_the_preview(loans, place):
    loans.play(LOANS["cases"][place]["steps"])


def test_second_person_pressing_from_an_old_page_is_told(office):
    office.play(FLOWS["cases"][0]["steps"][:4])
    table, row = office.rows["a"]
    [old] = office.call("bao", "GET", f"{table}?id=eq.{row}&select=updated_at")
    office.stack.sql(f"UPDATE {office.schema}.{table} SET noi_dung = 'Khác' WHERE id = {row}")
    body = {"item": row, "action": "duyet", "seen": old["updated_at"]}

    with pytest.raises(RefusedError, match="PT409"):
        office.call("bao", "POST", f"rpc/act_{table}", body)


def test_api_never_writes_the_state(office):
    office.play(FLOWS["cases"][0]["steps"][:1])
    table, row = office.rows["a"]

    for column, value in (("state", "da_duyet"), ("due_at", None), ("state_at", NEVER_SEEN)):
        with pytest.raises(RefusedError, match="42501"):
            office.call("anh", "PATCH", f"{table}?id=eq.{row}", {column: value})
    with pytest.raises(RefusedError, match="42501"):
        office.call("anh", "POST", table, {"noi_dung": "x", "so_tien": 1, "state": "da_duyet"})


def test_watching_still_names_who_a_row_waits_for_after_a_field_is_dropped(office):
    office.play(FLOWS["cases"][0]["steps"][:4])
    table, row = office.rows["a"]
    [entity] = office.told["entities"]
    kept = [field for field in entity["fields"] if field["name"] != "so_phieu"]
    office.install("1.1.0", [entity | {"fields": kept}])

    waited = lambda who: office.call(who, "POST", f"rpc/waited_{table}", {"items": [row]})  # noqa: E731
    try:
        office.api.wait(office.people["bao"], f"{table}?select=id,state")
        with pytest.raises(RefusedError, match="42501"):
            office.call("bao", "GET", f"{table}?select=id,so_phieu")
        assert waited("anh") == [{"id": row, "names": "Đỗ Gia Bảo"}]
        assert waited("nam") == []
    finally:
        office.install("1.2.0", office.told["entities"])


def test_people_talk_about_a_row_they_all_see(office):
    office.play(FLOWS["cases"][0]["steps"][:4])
    table, row = office.rows["a"]
    path = f"/rows/{table}/{row}/comments"
    api, people = office.api, office.people
    file = api.upload(people["bao"], "bao-gia.png")

    sent = api.core(
        people["bao"],
        "POST",
        path,
        body={"body": ODD, "mentions": [people["anh"].id], "files": [file]},
    )
    assert sent.status == 201, sent.body
    [comment] = json.loads(api.core(people["anh"], "GET", path).body)
    assert (comment["body"], comment["author_name"], comment["mine"]) == (ODD, "Đỗ Gia Bảo", False)
    assert [item["name"] for item in comment["files"]] == ["bao-gia.png"]
    assert api.link_of(people["anh"], file).status in (200, 409)
    assert api.link_of(people["nam"], file).status == 404
    assert api.core(people["nam"], "GET", path).status == 404
    assert "Đỗ Gia Bảo nhắc tới bạn trong một trao đổi" in [
        item["title"] for item in office.notices("anh")
    ]
    assert api.core(people["anh"], "DELETE", f"/comments/{comment['id']}").status == 404
    assert api.core(people["bao"], "DELETE", f"/comments/{comment['id']}").status == 204
    assert api.link_of(people["bao"], file).status == 404
    assert api.core(people["anh"], "POST", "/notifications/read-all").status == 204
    assert all(item["read_at"] for item in office.notices("anh"))


def test_colleagues_come_from_the_app_only(office):
    found = json.loads(office.api.core(office.people["anh"], "GET", "/people?q=bao").body)

    assert [(person["full_name"], person["unit"]) for person in found] == [("Đỗ Gia Bảo", "KT")]


def test_timed_automations_run_once_a_day(stack, loans):
    loans.play(LOANS["cases"][0]["steps"][:1])
    [[tomorrow]] = stack.sql("SELECT core.today() + 1")
    due = {"do_dung": "@chieu", "han_tra": tomorrow}
    loans.perform({"as": "nv", "add": "phieu", "values": due, "row": "mai"})
    loans.perform({"as": "kho", "act": "giao", "row": "mai"})
    stack.sql("SELECT pg_notify('automation_runs', '')")

    titles = lambda: [item["title"] for item in loans.notices("nv")]  # noqa: E731
    wait_for(lambda: "Mai tới hạn trả Máy chiếu" in titles(), "Chưa nhắc trước hạn")
    stack.sql("SELECT pg_notify('automation_runs', '')")
    time.sleep(2)
    assert titles().count("Mai tới hạn trả Máy chiếu") == 1
    assert stack.sql(DAILY) == [["done"]]


def test_admin_reads_the_log_retries_and_turns_an_automation_off(stack, loans, console):
    stack.sql("DELETE FROM core.automation_runs WHERE automation <> 'tong_hop'")
    [broken] = [case for case in LOANS["cases"] if case["title"].startswith("việc tự động bị lỗi")]
    loans.play(broken["steps"])
    runs = f"apps/{loans.name}/automation-runs"

    [failed] = console.json("GET", f"{runs}?status=failed")
    assert (failed["automation"], failed["code"]) == ("gia_am", "23514")
    assert '"do_dung_gia_range"' in failed["error"]
    stack.sql(f"UPDATE {loans.schema}.do_dung SET gia = 0")
    assert console.json("POST", f"{runs}/retry", {"run": failed["id"]}) == [failed["id"]]
    wait_for(lambda: console.json("GET", f"{runs}?status=failed") == [], "Chưa chạy lại")
    loans.perform({"count": "nhat_ky", "is": 1, "last": {"noi_dung": "Không được giữ lại"}})

    states = f"apps/{loans.name}/automations"
    assert console.call("PUT", f"{states}/nhat_ky/tu_them", {"off": True}).status == 204
    loans.perform({"as": "ql", "add": "nhat_ky", "values": {"noi_dung": "lặp"}, "row": "n"})
    loans.perform({"count": "nhat_ky", "is": 2})
    found = {item["name"]: item for item in console.json("GET", states)["automations"]}
    assert (found["tu_them"]["off"], found["gia_am"]["failed"]) == (True, 0)


@pytest.fixture(scope="module")
def leave(stack, console):
    calendar = console.json("GET", "workdays")
    today = datetime.now(zone_of(stack)).date()
    ahead = [today + timedelta(days=count) for count in range(1, 15)]
    holiday = next(day for day in ahead if day.isoweekday() < 6)
    days = [{"day": holiday.isoformat(), "title": "Ngày nghỉ thử"}]
    console.json("PUT", "workdays", {"weekly_off": [6, 7], "days": days})
    console.publish(console.draft(template=LEAVE, title="Nghỉ phép"))
    api = AppApi(stack, LEAVE)
    people = {
        "staff": account(stack, "Trần Minh Anh", "KT", STAFF),
        "mate": account(stack, "Lê Quốc Đạt", "KT", STAFF),
        "head": account(stack, "Đỗ Gia Bảo", "KT", HEAD),
        "other": account(stack, "Vũ Hoài Nam", "HC", HEAD),
        "chief": account(stack, "Hồ Đăng Khoa", "BGD", CHIEF),
    }
    refresh(stack)
    api.wait(people["staff"], "don_nghi")
    yield api, people, holiday
    console.json("PUT", "workdays", calendar)


def ask_leave(api, people, start, days):
    values = {"tu_ngay": f"{start}-01", "den_ngay": f"{start}-{days:02d}", "so_ngay_nghi": days}
    values |= {"ly_do": "Việc gia đình", "nguoi_nhan_ban_giao": people["mate"].id}
    row = api.add(people["staff"], "don_nghi", **values)
    press(api, people["staff"], row, "gui")
    return row


def press(api, user, row, action, **more):
    seen = api.row(user, "don_nghi", row)["updated_at"]
    body = {"item": row, "action": action, "seen": seen} | more
    reply = api.call(user, "POST", "rpc/act_don_nghi", body)
    assert reply.status == 200, reply.body
    return json.loads(reply.body)["state"]


def after_workdays(start, count, holiday):
    day = start
    while count:
        day += timedelta(days=1)
        count -= day.isoweekday() < 6 and day.date() != holiday
    return day


def test_leave_template_goes_through_two_levels(stack, leave):
    api, people, holiday = leave
    row = ask_leave(api, people, "2027-03", 5)

    def at(step):
        return lambda: steps_on_engine(stack, LEAVE, "don_nghi", row) == [f"s_{step}"]

    wait_for(at("cho_cap_1"), "Operaton chưa tới bước trưởng phòng")
    found = api.row(people["head"], "don_nghi", row)
    began, due = (datetime.fromisoformat(found[name]) for name in ("state_at", "due_at"))
    zone = zone_of(stack)
    assert due.astimezone(zone) == after_workdays(began.astimezone(zone), 2, holiday)
    assert api.rows(people["other"], "don_nghi") == []
    seen = {"item": row, "action": "duyet", "seen": found["updated_at"]}
    assert api.refused(people["head"], "POST", "rpc/act_don_nghi", seen)[0] == 422

    assert press(api, people["head"], row, "trinh") == "cho_cap_2"
    wait_for(at("cho_cap_2"), "Operaton chưa tới bước giám đốc")
    assert press(api, people["chief"], row, "duyet_lan_2", note="Đồng ý") == "dong_y"
    wait_for(lambda: steps_on_engine(stack, LEAVE, "don_nghi", row) == [], "Chưa kết thúc")
    notices = json.loads(api.core(people["mate"], "GET", "/notifications").body)
    assert [item["title"] for item in notices] == ["Trần Minh Anh nhờ bạn nhận bàn giao"]


def test_process_catches_up_after_operaton_was_stopped(stack, leave):
    api, people, _ = leave
    done, kept = (ask_leave(api, people, month, 2) for month in ("2027-05", "2027-06"))
    waiting = lambda row: steps_on_engine(stack, LEAVE, "don_nghi", row)  # noqa: E731
    for row in (done, kept):
        wait_for(lambda row=row: waiting(row) == ["s_cho_cap_1"], "Chưa tới bước đầu")
    due = api.row(people["head"], "don_nghi", kept)["due_at"]

    stack.compose("stop", "operaton")
    assert press(api, people["head"], done, "duyet") == "dong_y"
    stack.compose("start", "operaton")

    wait_for(lambda: waiting(done) == [], "Quy trình chưa theo kịp", timeout=180)
    assert waiting(kept) == ["s_cho_cap_1"]
    assert api.row(people["head"], "don_nghi", kept)["due_at"] == due


def test_drawing_of_the_process_is_ready_for_cockpit(stack, leave):
    key = f"/process-definition/key/{LEAVE.replace('-', '_')}.flow_don_nghi/tenant-id/{LEAVE}"

    drawing = engine(stack, f"{key}/xml")["bpmn20Xml"]

    assert drawing.count("<bpmndi:BPMNShape") > 6
    assert "Chờ giám đốc duyệt" in drawing


def test_removed_app_leaves_no_process_behind(stack, office):
    office.play(FLOWS["cases"][0]["steps"][:4])
    _, row = office.rows["a"]
    wait_for(
        lambda: steps_on_engine(stack, office.name, "phieu", row) == ["s_cho_phong"],
        "Chưa tới bước trưởng phòng",
    )
    removed = stack.saigonos("remove", office.name, "--purge", "--yes")

    assert removed.returncode == 0, removed.stdout + removed.stderr
    assert engine(stack, f"/process-instance?tenantIdIn={office.name}") == []
    for table in ("row_flows", "row_moves", "row_steps", "row_comments"):
        assert stack.sql(f"SELECT count(*) FROM core.{table} WHERE app = '{office.name}'") == [
            ["0"]
        ]

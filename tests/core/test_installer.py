# SPDX-License-Identifier: Apache-2.0
import asyncio
import io
import json
import os
import shutil
import tarfile
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

from saigonos_core import apps, installer
from saigonos_core.app_database import ApplyError
from saigonos_core.installer import (
    NO_KEYS,
    NO_PACKAGE,
    REFUSED,
    STOPPED,
    TOO_LATE,
    UNEXPECTED,
    WORK,
    Installer,
    PasswordsChangedError,
    bundles,
)
from saigonos_core.manifest import MANIFEST
from saigonos_core.rotation import KEYS, SCHEDULE
from saigonos_core.tokens import TokenVerifier

MANIFEST_DATA = {
    "name": "don-tu",
    "title": "Đơn từ",
    "version": "1.2.0",
    "roles": [{"name": "don-tu.can-bo", "description": "Xử lý đơn"}],
    "ui": "ui",
}
PART = 1000


def package(**changes):
    files = {
        f"don-tu/{MANIFEST}": json.dumps(MANIFEST_DATA | changes).encode(),
        "don-tu/ui/index.html": b"<!doctype html>\n",
        "don-tu/ghi-chu.txt": b"khong chep",
    }
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return output.getvalue()


class FakeDatabase:
    def __init__(self):
        self.jobs = {}
        self.tokens = {}
        self.packages = {}
        self.signed = []
        self.state = None
        self.people = []
        self.listeners = {}
        self.due = False
        self.closed = 0

    async def add_listener(self, channel, callback):
        self.listeners[channel] = callback

    async def close(self):
        self.closed += 1

    def add_package(self, content, size=None):
        package_id = uuid4()
        parts = [content[at : at + PART] for at in range(0, len(content), PART)]
        self.packages[package_id] = SimpleNamespace(size=size or len(content), parts=parts)
        return package_id

    def add_job(self, action, token=None, sub="", app=None, package_id=None, age=0, keys=None):
        job_id = len(self.jobs) + 1
        self.jobs[job_id] = {
            "id": job_id,
            "action": action,
            "app": app,
            "package_id": package_id,
            "requested_by": sub,
            "requested_name": "Lê Gia Bảo",
            "created_at": datetime.now(UTC) - timedelta(seconds=age),
            "keys": keys,
            "status": "waiting",
            "lines": [],
            "plan": None,
        }
        self.tokens[job_id] = token
        if "app_jobs" in self.listeners:
            self.listeners["app_jobs"]()
        return self.jobs[job_id]

    async def execute(self, query, *values):
        if query == installer.BREAK:
            for job in self.jobs.values():
                if job["status"] == "running":
                    job["status"] = "failed"
                    job["lines"].append(values[0])
        elif query == installer.FORGET:
            del self.tokens[values[0]]
        elif query == installer.WRITE:
            self.jobs[values[0]]["lines"] += values[1]
        elif query == installer.FINISH:
            job_id, status, app, plan = values
            job = self.jobs[job_id]
            job["status"], job["app"] = status, app or job["app"]
            job["plan"] = plan and json.loads(plan)
        elif query == installer.DROP:
            del self.packages[values[0]]
        elif query == installer.SIGN:
            self.signed.append(values[:2])
        elif query == installer.SEEN:
            self.state = values
        elif query == installer.PEOPLE_SEEN:
            self.people.append(values[0])
        else:
            assert query == installer.CLEAN

    async def fetchrow(self, query, *values):
        if query == installer.PLANNED:
            keys, name = values
            self.add_job("rotate", sub="schedule", keys=keys)["requested_name"] = name
        else:
            assert query == installer.TAKE
        waiting = [job for job in self.jobs.values() if job["status"] == "waiting"]
        if not waiting:
            return None
        waiting[0]["status"] = "running"
        kept = ("id", "action", "app", "package_id", "requested_by", "requested_name")
        kept += ("created_at", "keys")
        return {name: waiting[0][name] for name in kept} | {"token": self.tokens[waiting[0]["id"]]}

    async def fetchval(self, query, package_id, *part):
        if query == installer.DUE:
            assert package_id == installer.ROTATE_AT
            due, self.due = self.due, False
            return due or None
        found = self.packages.get(package_id)
        if found is None:
            return None
        return found.parts[part[0]] if query == installer.PART else found.size

    async def fetch(self, query, package_id):
        assert query == installer.PARTS
        found = self.packages.get(package_id)
        return [{"part": index} for index in range(len(found.parts))] if found else []


@pytest.fixture
def database(monkeypatch):
    fake = FakeDatabase()

    async def connect():
        return fake

    monkeypatch.setattr(installer, "connect", connect)
    return fake


@pytest.fixture
def folder(tmp_path):
    path = tmp_path / "apps"
    path.mkdir()
    return path


@pytest.fixture
def backups(tmp_path):
    path = tmp_path / "backups"
    path.mkdir()
    return path


@pytest.fixture
def worker(realm, folder, backups, tmp_path):
    verifier = TokenVerifier(realm.issuer, realm.url)
    passwords = tmp_path / "env"
    passwords.write_text("POSTGRES_PASSWORD='mot'\n", encoding="utf-8")
    return Installer(verifier, folder, backups, tmp_path / "alive", beat=0.05, passwords=passwords)


@pytest.fixture
def calls(monkeypatch, folder):
    found = SimpleNamespace(installed=[], removed=[], done=True, failure=None, conflict=None)

    def install(name, services, say):
        copied = sorted(path.relative_to(folder).as_posix() for path in (folder / name).rglob("*"))
        found.installed.append((name, copied))
        say("Đã chạy file 0001_don.sql.")
        if found.failure:
            raise found.failure
        return found.done

    def remove(name, purge, yes, say):
        found.removed.append((name, purge, yes))
        say(f"Đã gỡ route app-{name}.")
        return 0 if found.done else 1

    def check_services(services, manifest):
        if found.conflict:
            raise ApplyError(found.conflict)

    async def state(name):
        return None

    monkeypatch.setattr(apps, "install", install)
    monkeypatch.setattr(apps, "remove", remove)
    monkeypatch.setattr(apps, "admin_settings", lambda: None)
    monkeypatch.setattr(apps, "check_services", check_services)
    monkeypatch.setattr(installer, "app_state", state)
    return found


def admin_token(realm, **changes):
    claims = {
        "azp": "console",
        "amr": ["pwd", "otp"],
        "realm_access": {"roles": ["authenticated", "admin"]},
    }
    return realm.token(**(claims | changes))


def run(worker, database, *jobs):
    async def wait():
        task = asyncio.create_task(worker.run())
        deadline = time.monotonic() + 10
        while any(job["status"] in ("waiting", "running") for job in jobs):
            assert time.monotonic() < deadline, jobs
            assert not task.done(), task.exception()
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(wait())


def test_check_gives_plan_and_changes_nothing(realm, worker, database, calls, folder):
    job = database.add_job(
        "check", admin_token(realm), realm.subject, package_id=database.add_package(package())
    )

    run(worker, database, job)

    assert (job["status"], job["app"], job["lines"]) == ("done", "don-tu", [])
    assert job["plan"]["version"] == "1.2.0"
    assert job["plan"]["problems"] == []
    assert [role["name"] for role in job["plan"]["roles"]] == ["don-tu.can-bo"]
    assert (calls.installed, len(database.packages), database.tokens) == ([], 1, {})
    assert list((folder / WORK).iterdir()) == []


def test_check_lists_problems_of_manifest_and_conflicts(realm, worker, database, calls):
    broken = database.add_job(
        "check",
        admin_token(realm),
        realm.subject,
        package_id=database.add_package(package(version="1.2")),
    )
    calls.conflict = "Client don-tu đã có trong Keycloak."
    taken = database.add_job(
        "check", admin_token(realm), realm.subject, package_id=database.add_package(package())
    )

    run(worker, database, broken, taken)

    assert broken["status"] == "done"
    assert broken["plan"]["problems"][0].startswith("version: Phiên bản phải theo")
    assert taken["plan"]["problems"] == ["Client don-tu đã có trong Keycloak."]


def test_install_copies_app_then_drops_package(realm, worker, database, calls, folder):
    job = database.add_job(
        "install", admin_token(realm), realm.subject, package_id=database.add_package(package())
    )

    run(worker, database, job)

    assert (job["status"], job["app"]) == ("done", "don-tu")
    assert job["lines"] == ["Đã chạy file 0001_don.sql."]
    assert calls.installed == [
        ("don-tu", [f"don-tu/{MANIFEST}", "don-tu/ui", "don-tu/ui/index.html"])
    ]
    assert database.packages == {}
    assert database.signed == [("don-tu", "Lê Gia Bảo")]
    assert (folder / "don-tu" / "ui" / "index.html").is_file()
    assert not (folder / ".don-tu.old").exists()


@pytest.mark.parametrize("failure", [None, RuntimeError("hỏng")], ids=["bao-loi", "ngoai-le"])
def test_failed_install_keeps_last_good_version(realm, worker, database, calls, folder, failure):
    first = database.add_job(
        "install",
        admin_token(realm),
        realm.subject,
        package_id=database.add_package(package(version="1.0.0")),
    )
    run(worker, database, first)
    calls.done, calls.failure = False, failure
    second = database.add_job(
        "install", admin_token(realm), realm.subject, package_id=database.add_package(package())
    )

    run(worker, database, second)

    assert second["status"] == "failed"
    assert second["lines"][-1] == (UNEXPECTED if failure else "Đã chạy file 0001_don.sql.")
    assert json.loads((folder / "don-tu" / MANIFEST).read_text())["version"] == "1.0.0"
    assert len(database.packages) == 1


def test_install_refuses_package_with_problems(realm, worker, database, calls):
    job = database.add_job(
        "install",
        admin_token(realm),
        realm.subject,
        package_id=database.add_package(package(version="1.2")),
    )

    run(worker, database, job)

    assert job["status"] == "failed"
    assert job["lines"][0] == "Ứng dụng có 1 lỗi:"
    assert calls.installed == []


@pytest.mark.parametrize("done", [True, False], ids=["xong", "loi"])
def test_remove_keeps_data_and_clears_folder_only_when_done(
    realm, worker, database, calls, folder, done
):
    (folder / "don-tu").mkdir()
    calls.done = done
    job = database.add_job("remove", admin_token(realm), realm.subject, app="don-tu")

    run(worker, database, job)

    assert job["status"] == ("done" if done else "failed")
    assert job["lines"] == ["Đã gỡ route app-don-tu."]
    assert calls.removed == [("don-tu", False, True)]
    assert (folder / "don-tu").exists() is not done


@pytest.mark.parametrize(
    "changes",
    [
        {"realm_access": {"roles": ["authenticated"]}},
        {"amr": ["pwd"]},
        {"amr": None},
        {"azp": "don-tu"},
        {"sub": "nguoi-khac"},
        {"exp": int(time.time()) - 30},
        {"iat": int(time.time()) + 600, "exp": int(time.time()) + 660},
    ],
    ids=[
        "khong-phai-admin",
        "khong-otp",
        "thieu-amr",
        "client-khac",
        "nguoi-khac",
        "het-han-luc-gui",
        "chua-toi-gio",
    ],
)
def test_job_without_valid_admin_token_is_refused(realm, worker, database, calls, changes):
    job = database.add_job("remove", admin_token(realm, **changes), realm.subject, app="don-tu")

    run(worker, database, job)

    assert (job["status"], job["lines"], calls.removed) == ("failed", [REFUSED], [])


def test_job_without_token_or_with_forged_token_is_refused(realm, worker, database, calls):
    jobs = [
        database.add_job("remove", token, realm.subject, app="don-tu")
        for token in (None, *realm.forged_tokens().values())
    ]

    run(worker, database, *jobs)

    assert {job["status"] for job in jobs} == {"failed"}
    assert calls.removed == []


def test_token_that_expired_while_waiting_is_accepted(realm, worker, database, calls):
    now = int(time.time())
    token = admin_token(realm, iat=now - 130, exp=now - 70)
    job = database.add_job("remove", token, realm.subject, app="don-tu", age=100)

    run(worker, database, job)

    assert job["status"] == "done"


def test_old_job_and_job_without_signing_keys_are_refused(realm, worker, database, calls):
    old = database.add_job("remove", admin_token(realm), realm.subject, app="don-tu", age=700)
    run(worker, database, old)
    realm.stop()
    unsure = database.add_job("remove", admin_token(realm), realm.subject, app="don-tu")
    worker.verifier = TokenVerifier(realm.issuer, realm.url)

    run(worker, database, unsure)

    assert (old["lines"], unsure["lines"]) == ([TOO_LATE], [NO_KEYS])
    assert calls.removed == []


def test_missing_or_partial_package_is_refused(realm, worker, database, calls):
    content = package()
    partial = database.add_job(
        "check",
        admin_token(realm),
        realm.subject,
        package_id=database.add_package(content, len(content) + 1),
    )
    missing = database.add_job("check", admin_token(realm), realm.subject, package_id=uuid4())

    run(worker, database, partial, missing)

    assert (partial["lines"], missing["lines"]) == ([NO_PACKAGE], [NO_PACKAGE])


def test_job_left_running_by_stopped_service_is_closed(realm, worker, database, folder):
    left = database.add_job("install", None, realm.subject)
    left["status"] = "running"
    (folder / WORK / "7").mkdir(parents=True)

    async def serve():
        task = asyncio.create_task(worker.run())
        while database.state is None:
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(serve())

    assert (left["status"], left["lines"]) == ("failed", [STOPPED])
    assert not (folder / WORK).exists()
    assert worker.alive.exists()
    assert database.closed == 1


def test_state_has_disk_and_newest_backups_first(worker, database, folder, backups):
    for day in (1, 3, 2):
        bundle = backups / f"saigonos-2026120{day}-080000.tar.gz"
        bundle.write_bytes(bytes(day))
        moment = datetime(2026, 12, day, 8, tzinfo=UTC).timestamp()
        os.utime(bundle, (moment, moment))
    (backups / "ghi-chu.txt").write_text("khac", encoding="utf-8")

    asyncio.run(worker.report(database))

    free, total, listed = database.state
    assert 0 < free <= total == shutil.disk_usage(folder).total
    assert [(item["size"], item["created_at"][:10]) for item in json.loads(listed)] == [
        (3, "2026-12-03"),
        (2, "2026-12-02"),
        (1, "2026-12-01"),
    ]
    assert bundles(backups / "khong-co") == []


def test_service_connects_again_after_database_error(realm, worker, database, calls, monkeypatch):
    monkeypatch.setattr(installer, "RETRY", 0)
    failures = [ApplyError("PostgreSQL chưa sẵn sàng"), OSError("mất kết nối")]
    connect = installer.connect

    async def flaky():
        if failures:
            raise failures.pop()
        return await connect()

    monkeypatch.setattr(installer, "connect", flaky)
    job = database.add_job("remove", admin_token(realm), realm.subject, app="don-tu")

    run(worker, database, job)

    assert job["status"] == "done"


def test_main_reads_settings_of_realm(monkeypatch):
    seen = []

    async def run(self):
        seen.append((self.verifier.issuer, self.folder, self.keycloak, self.change))

    monkeypatch.setattr(Installer, "run", run)
    monkeypatch.setattr(apps, "admin_settings", lambda: SimpleNamespace(keycloak="keycloak"))
    monkeypatch.setenv("JWT_ISSUER", "https://dx.example.com/auth/realms/saigonos")
    monkeypatch.setenv("JWKS_URL", "http://keycloak:8080/certs")
    monkeypatch.setenv("OPERATON_URL", "http://operaton:8080/operaton/engine-rest")
    monkeypatch.setenv("OPENBAO_URL", "http://openbao:8200")
    monkeypatch.setenv("OPENBAO_SECRET_FILE", "/run/openbao/installer.secret")

    installer.main()

    [(issuer, folder, keycloak, change)] = seen
    assert (issuer, folder) == ("https://dx.example.com/auth/realms/saigonos", apps.APPS)
    holders = change.keywords["holders"]
    assert (keycloak, holders.keycloak) == ("keycloak", "keycloak")
    assert holders.operaton_url == "http://operaton:8080/operaton/engine-rest"
    assert change.keywords["vault"].role == "installer"


@pytest.mark.parametrize("done", [True, False], ids=["xong", "loi"])
def test_passwords_are_changed_for_admin_who_asked(realm, worker, database, done):
    asked = []

    def change(names, actor, say):
        asked.append((names, actor))
        say("Đã đổi CORE_DOWNLOAD_KEY")
        return done

    worker.change = change
    job = database.add_job("rotate", admin_token(realm), realm.subject, keys=["CORE_DOWNLOAD_KEY"])

    run(worker, database, job)

    assert asked == [(["CORE_DOWNLOAD_KEY"], (realm.subject, "Lê Gia Bảo"))]
    assert job["lines"] == ["Đã đổi CORE_DOWNLOAD_KEY"]
    assert job["status"] == ("done" if done else "failed")


def test_passwords_are_not_changed_without_valid_token(realm, worker, database):
    worker.change = lambda *_, **__: pytest.fail("không được đổi")
    job = database.add_job("rotate", None, realm.subject, keys=["CORE_DOWNLOAD_KEY"])

    run(worker, database, job)

    assert (job["status"], job["lines"]) == ("failed", [REFUSED])


def finished(worker):
    return asyncio.run(asyncio.wait_for(worker.run(), 10))


def test_schedule_changes_every_password_then_service_restarts_with_new_ones(worker, database):
    asked = []

    def change(names, actor, say):
        asked.append((names, actor))
        worker.passwords.write_text("POSTGRES_PASSWORD='hai'\n", encoding="utf-8")
        return True

    worker.change, database.due = change, True
    with pytest.raises(PasswordsChangedError):
        finished(worker)

    assert asked == [(list(KEYS), SCHEDULE)]
    [job] = database.jobs.values()
    assert (job["status"], job["requested_name"]) == ("done", "Lịch tự đổi")


@pytest.mark.parametrize("text", ["POSTGRES_PASSWORD='hai'\n", ""], ids=["doi", "trong"])
def test_service_restarts_only_when_file_has_other_passwords(worker, database, text):
    worker.passwords.write_text(text, encoding="utf-8")

    if text:
        with pytest.raises(PasswordsChangedError):
            finished(worker)
    else:
        with pytest.raises(TimeoutError):
            asyncio.run(asyncio.wait_for(worker.run(), 0.3))


def followed(worker, database, *notes):
    async def wait():
        task = asyncio.create_task(worker.run())
        deadline = time.monotonic() + 10
        for count, note in enumerate(notes, 1):
            while len(database.people) < count:
                assert time.monotonic() < deadline, database.people
                assert not task.done(), task.exception()
                await asyncio.sleep(0.01)
            if note:
                database.listeners["people"]()
        await asyncio.sleep(0.12)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    asyncio.run(wait())


def test_people_are_read_at_start_and_when_console_asks(worker, database, monkeypatch):
    asked = []

    async def refresh(connection, keycloak):
        asked.append(keycloak)

    monkeypatch.setattr(installer, "refresh", refresh)
    worker.keycloak = "keycloak"

    followed(worker, database, True, False)

    assert asked == ["keycloak"] * 2
    assert database.people == [None, None]


def test_unreachable_keycloak_is_noted_and_worker_keeps_working(
    realm, worker, database, calls, monkeypatch
):
    async def refresh(connection, keycloak):
        raise ApplyError("Không kết nối được Keycloak.")

    monkeypatch.setattr(installer, "refresh", refresh)
    worker.keycloak = "keycloak"
    job = database.add_job("remove", admin_token(realm), realm.subject, app="don-tu")

    run(worker, database, job)
    followed(worker, database, False)

    assert job["status"] == "done"
    assert database.people[0] == "Không kết nối được Keycloak."

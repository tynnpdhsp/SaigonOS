# SPDX-License-Identifier: Apache-2.0
import base64
import json
import re
import secrets
import time
from datetime import date
from urllib.parse import urlencode

KEEP = {"Prefer": "return=representation"}
TOKEN_AGE = 60
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"


def claims_of(token):
    payload = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))


def install(stack, folder, *options):
    result = stack.saigonos("apply", *options, str(folder))
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def refusal(reply):
    error = json.loads(reply.body)
    return reply.status, error["code"], re.findall(r'constraint "([^"]+)"', error["message"])


def named(stack, user, first, last):
    found = json.loads(stack.admin("GET", f"/users/{user.id}").body)
    reply = stack.admin("PUT", f"/users/{user.id}", found | {"firstName": first, "lastName": last})
    assert reply.status == 204, reply.body
    return user


def today_of(stack):
    [[today]] = stack.sql("SELECT (now() AT TIME ZONE core.system_timezone())::date")
    return date.fromisoformat(today)


def refresh(stack):
    before = stack.sql("SELECT people_at FROM core.installer_state")[0][0]
    stack.sql("SELECT pg_notify('people', '')")
    deadline = time.monotonic() + 30
    while stack.sql("SELECT people_at FROM core.installer_state")[0][0] == before:
        error = stack.sql("SELECT people_error FROM core.installer_state")
        assert time.monotonic() < deadline, error
        time.sleep(0.3)


class AppApi:
    def __init__(self, stack, app):
        self.stack = stack
        self.app = app
        self.tokens = {}

    def token(self, user):
        token, at = self.tokens.get(user.id, (None, 0))
        if time.monotonic() - at > TOKEN_AGE:
            token = self.stack.app_token(user, self.app)
            self.tokens[user.id] = (token, time.monotonic())
        return token

    def call(self, user, method, path, body=None):
        url = f"{self.stack.url}/apps/{self.app}/api/{path}"
        return self.stack.call(method, url, token=self.token(user), body=body, headers=KEEP)

    def wait(self, user, path, status=200, timeout=30):
        deadline = time.monotonic() + timeout
        while (reply := self.call(user, "GET", path)).status != status:
            assert time.monotonic() < deadline, reply.body
            time.sleep(0.5)
        return json.loads(reply.body)

    def rows(self, user, table, **query):
        reply = self.call(user, "GET", f"{table}?{urlencode(query)}")
        assert reply.status == 200, reply.body
        return json.loads(reply.body)

    def row(self, user, table, row, **query):
        [found] = self.rows(user, table, id=f"eq.{row}", **query)
        return found

    def add(self, user, table, **values):
        reply = self.call(user, "POST", f"{table}?select=id", values)
        assert reply.status == 201, reply.body
        return json.loads(reply.body)[0]["id"]

    def change(self, user, table, row, **values):
        reply = self.call(user, "PATCH", f"{table}?id=eq.{row}&select=id", values)
        assert (reply.status, json.loads(reply.body)) == (200, [{"id": row}]), reply.body

    def refused(self, user, method, path, body=None):
        reply = self.call(user, method, path, body)
        assert reply.status >= 400, reply.body
        return reply.status, json.loads(reply.body)["message"]

    def core(self, user, method, path, **options):
        url = f"{self.stack.url}/core{path}"
        return self.stack.call(method, url, token=self.token(user), **options)

    def upload(self, user, name="giay-kham.png"):
        content = PNG + secrets.token_bytes(180)
        created = self.core(
            user, "POST", "/files", body={"name": name, "type": "image/png", "size": len(content)}
        )
        assert created.status == 201, created.body
        file = json.loads(created.body)
        sent = self.stack.call("PUT", file["upload_url"], token=self.token(user), content=content)
        assert sent.status == 200, sent.body
        return file["id"]

    def link_of(self, user, file):
        return self.core(user, "POST", f"/files/{file}/download-url")

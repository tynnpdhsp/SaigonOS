# SPDX-License-Identifier: Apache-2.0
import json
import re
import time
from urllib.parse import urlencode

KEEP = {"Prefer": "return=representation"}
TOKEN_AGE = 60


def install(stack, folder, *options):
    result = stack.saigonos("apply", *options, str(folder))
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


def refusal(reply):
    error = json.loads(reply.body)
    return reply.status, error["code"], re.findall(r'constraint "([^"]+)"', error["message"])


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

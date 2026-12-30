# SPDX-License-Identifier: Apache-2.0
import json
import time

CLIENT = "console"
FRESH = 40


class Console:
    def __init__(self, stack):
        self.stack = stack
        self.user = stack.new_user(role="admin")
        redirect = f"{stack.url}/console/"
        first, otp = stack.browser_login(CLIENT, redirect, self.user)
        assert first.status == 200, first.body
        self.without_otp = json.loads(first.body)["access_token"]
        reply, _ = stack.browser_login(CLIENT, redirect, self.user, otp)
        self.keep(reply)

    def keep(self, reply):
        assert reply.status == 200, reply.body
        self.tokens = json.loads(reply.body)
        self.at = time.monotonic()

    @property
    def token(self):
        if time.monotonic() - self.at > FRESH:
            form = {
                "grant_type": "refresh_token",
                "client_id": CLIENT,
                "refresh_token": self.tokens["refresh_token"],
            }
            url = f"{self.stack.url}/auth/realms/saigonos/protocol/openid-connect/token"
            self.keep(self.stack.call("POST", url, form=form))
        return self.tokens["access_token"]

    def call(self, method, path, body=None, content=None, token=None):
        return self.stack.call(
            method,
            f"{self.stack.url}/console/api/{path}",
            token=token or self.token,
            body=body,
            content=content,
        )

    def json(self, method, path, body=None):
        reply = self.call(method, path, body)
        assert 200 <= reply.status < 300, reply.body
        return json.loads(reply.body)

    def upload(self, content, name="goi.tar.gz"):
        package = self.json("POST", "packages", {"name": name, "size": len(content)})
        for part, at in enumerate(range(0, len(content), package["part_size"])):
            piece = content[at : at + package["part_size"]]
            reply = self.call("PUT", f"packages/{package['id']}/parts/{part}", content=piece)
            assert reply.status == 204, reply.body
        return package["id"]

    def run(self, timeout=90, **job):
        return self.wait(self.json("POST", "jobs", job)["id"], timeout)

    def wait(self, job_id, timeout=90):
        deadline = time.monotonic() + timeout
        while (job := self.json("GET", f"jobs/{job_id}"))["status"] in ("waiting", "running"):
            assert time.monotonic() < deadline, job
            time.sleep(0.5)
        return job

    def draft(self, **wanted):
        return self.json("GET", f"drafts/{self.json('POST', 'drafts', wanted)['id']}")

    def publish(self, draft):
        body = {"revision": draft["revision"], "manifest": draft["manifest"]}
        saved = self.json("PUT", f"drafts/{draft['id']}", body)
        assert saved["problems"] == []
        package = self.json("POST", f"drafts/{draft['id']}/package")["id"]
        plan = self.run(action="check", package_id=package)["plan"]
        assert plan["problems"] == []
        job = self.run(action="install", package_id=package)
        assert job["status"] == "done", job["lines"]
        assert self.call("DELETE", f"drafts/{draft['id']}").status == 204
        return plan

    def app(self, name):
        return next((app for app in self.json("GET", "apps") if app["name"] == name), None)

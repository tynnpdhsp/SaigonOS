# SPDX-License-Identifier: Apache-2.0
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Condition

TOKEN = sys.argv[1]
PORT = 8081
BOT = {"id": 123456789, "is_bot": True, "first_name": "SaigonOS", "username": "saigonos_thu_bot"}
LONG_POLL = 50
lock = Condition()
state = {"plan": [], "requests": [], "last_id": 0, "updates": [], "last_update": 0, "polls": 0}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        with lock:
            if self.path == "/requests":
                self.reply(200, state["requests"])
            elif self.path == "/updates":
                self.reply(200, {"pending": state["updates"], "polls": state["polls"]})
            else:
                self.reply(404, {"ok": False, "error_code": 404, "description": "Not Found"})

    def do_POST(self):
        content = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/plan":
            with lock:
                state["plan"], state["requests"] = json.loads(content), []
            self.reply(200, {"ok": True})
            return
        if self.path == "/updates":
            self.add_updates(json.loads(content))
            return
        if self.path == f"/bot{TOKEN}/getMe":
            self.reply(200, {"ok": True, "result": BOT})
            return
        if self.path == f"/bot{TOKEN}/getUpdates":
            self.updates(json.loads(content or b"{}"))
            return
        if self.path != f"/bot{TOKEN}/sendMessage":
            self.reply(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
            return
        with lock:
            step = state["plan"].pop(0) if state["plan"] else {}
            request = {"path": self.path, "body": json.loads(content), "at": time.time()}
            request["reply"] = None if step.get("drop") else step.get("status", 200)
            if request["reply"] == 200:
                state["last_id"] += 1
                request["message_id"] = state["last_id"]
            state["requests"].append(request)
        if step.get("drop"):
            self.close_connection = True
            return
        time.sleep(step.get("delay", 0))
        if request["reply"] == 200:
            message = {"message_id": request["message_id"], "date": int(request["at"])}
            self.reply(200, {"ok": True, "result": message})
            return
        error = {"ok": False, "error_code": request["reply"], "description": step["description"]}
        if "retry_after" in step:
            error["parameters"] = {"retry_after": step["retry_after"]}
        self.reply(request["reply"], error)

    def add_updates(self, updates):
        with lock:
            for update in updates:
                state["last_update"] += 1
                state["updates"].append({"update_id": state["last_update"], **update})
            lock.notify_all()
        self.reply(200, {"ok": True})

    def updates(self, query):
        offset = query.get("offset", 0)
        deadline = time.monotonic() + min(query.get("timeout", 0), LONG_POLL)
        with lock:
            state["polls"] += 1
            state["updates"] = [item for item in state["updates"] if item["update_id"] >= offset]
            while not state["updates"] and time.monotonic() < deadline:
                lock.wait(deadline - time.monotonic())
            result = list(state["updates"])
        self.reply(200, {"ok": True, "result": result})

    def reply(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


ThreadingHTTPServer(("", PORT), Handler).serve_forever()

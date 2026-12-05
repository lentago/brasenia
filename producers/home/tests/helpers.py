"""Shared fixtures for the home producer tests: a made-up house, no real data."""

import json
import os
from datetime import datetime, timedelta, timezone

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TOKEN = "test-token-not-real"


def load(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8") as fh:
        return json.load(fh)


def states():
    return load("states.json")


def forecast(kind):
    return load("%s.json" % kind)["service_response"]["weather.home"]["forecast"]


class FakeHA:
    """Answers /api/states, weather.get_forecasts and todo.get_items from the fixtures; records every call."""

    def __init__(self, states_doc=None, token=TOKEN, todo=None):
        self.states = states() if states_doc is None else states_doc
        # todo: (entity_id, friendly name, items) for one todo list, a list of
        # such tuples for several, or None for no list
        self.todo = todo
        for entity_id, name, items in self.lists().values():
            self.states = self.states + [{"entity_id": entity_id, "state": str(len(items)),
                                          "attributes": {"friendly_name": name}}]
        self.todo_status = 200
        self.update_status = 200
        self.token = token
        self.calls = []
        self.down = False
        self.forecast_status = 200

    def __call__(self, method, url, headers, body=None, timeout=None):
        self.calls.append((method, url, json.loads(body) if body else None))
        if self.down:
            raise OSError("connection refused")
        if headers.get("Authorization") != "Bearer " + self.token:
            return 401, b"401: Unauthorized"
        if method == "GET" and url.endswith("/api/states"):
            return 200, json.dumps(self.states).encode("utf-8")
        if method == "POST" and "/api/services/weather/get_forecasts?return_response" in url:
            if self.forecast_status != 200:
                return self.forecast_status, b"{}"
            kind = json.loads(body)["type"]
            return 200, json.dumps(load("%s.json" % kind)).encode("utf-8")
        if method == "POST" and "/api/services/todo/get_items?return_response" in url and self.todo:
            if self.todo_status != 200:
                return self.todo_status, b"{}"
            payload = json.loads(body)
            entity_id = payload["entity_id"]
            if entity_id not in self.lists():
                return 404, b"{}"
            # Like Home Assistant, answer only the items with a status asked for.
            wanted = payload.get("status")
            items = [i for i in self.lists()[entity_id][2]
                     if wanted is None or not isinstance(i, dict)
                     or i.get("status", "needs_action") in wanted]
            return 200, json.dumps({"changed_states": [], "service_response": {
                entity_id: {"items": items}}}).encode("utf-8")
        if method == "POST" and url.endswith("/api/services/todo/update_item") and self.todo:
            if self.update_status != 200:
                return self.update_status, b"{}"
            payload = json.loads(body)
            entry = self.lists().get(payload["entity_id"])
            match = [i for i in (entry[2] if entry else ())
                     if payload["item"] in (i.get("uid"), i.get("summary"))]
            if not match:
                return 400, b'{"message": "Unable to find to-do list item"}'
            match[0]["status"] = payload["status"]
            return 200, b"[]"
        return 404, b"{}"

    def update_calls(self):
        return [c for c in self.calls if c[1].endswith("/todo/update_item")]

    def lists(self):
        """``{entity_id: (entity_id, name, items)}`` for the todo lists this house has."""
        if not self.todo:
            return {}
        todo = [self.todo] if isinstance(self.todo, tuple) else self.todo
        return {t[0]: t for t in todo}

    def forecast_calls(self):
        return [c for c in self.calls if c[0] == "POST" and "/weather/" in c[1]]

    def todo_calls(self):
        return [c for c in self.calls if c[0] == "POST" and "/todo/" in c[1]]


class Clock:
    """Starts at 2026-10-29 00:40 UTC: 8:40 PM on 2026-10-28 in New York."""

    def __init__(self, now="2026-10-29T00:40:00Z"):
        self.now = datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += timedelta(seconds=seconds)

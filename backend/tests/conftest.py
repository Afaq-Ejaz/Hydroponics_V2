"""Run the whole suite against an in-memory fake, never a real Supabase project."""

import copy
import hashlib
import os
import uuid
from types import SimpleNamespace

import pytest
import supabase

# Environment variables take precedence over backend/.env.
os.environ["SUPABASE_URL"] = "https://fake.invalid"
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "fake"

DEVICE_KEY = "test-device-key"
OTHER_DEVICE_KEY = "test-other-device-key"
SYSTEM_ID = str(uuid.uuid4())
MEMBER_ID = str(uuid.uuid4())
USERS = {"member-token": MEMBER_ID, "outsider-token": str(uuid.uuid4())}


class FakeQuery:
    def __init__(self, rows):
        self.rows, self.filters, self.action = rows, [], ("select", None)
        self.sort, self.max = None, None

    def select(self, *_args, **_kwargs):
        return self

    def insert(self, data):
        self.action = ("insert", data)
        return self

    def update(self, data):
        self.action = ("update", data)
        return self

    def delete(self):
        self.action = ("delete", None)
        return self

    def eq(self, column, value):
        self.filters.append(lambda row: row.get(column) == value)
        return self

    def like(self, column, pattern):
        text = pattern.strip("%")
        self.filters.append(lambda row: text in row.get(column, ""))
        return self

    def order(self, column, desc=False):
        self.sort = (column, desc)
        return self

    def limit(self, count):
        self.max = count
        return self

    def execute(self):
        kind, data = self.action
        if kind == "insert":
            new = copy.deepcopy(data if isinstance(data, list) else [data])
            for row in new:
                row.setdefault("id", str(uuid.uuid4()))
            self.rows.extend(new)
            return SimpleNamespace(data=copy.deepcopy(new), count=None)

        found = [row for row in self.rows if all(f(row) for f in self.filters)]
        if kind == "update":
            for row in found:
                row.update(data)
        elif kind == "delete":
            self.rows[:] = [row for row in self.rows if row not in found]
        total = len(found)
        if self.sort:
            column, desc = self.sort
            found.sort(key=lambda row: row.get(column) or "", reverse=desc)
        return SimpleNamespace(data=copy.deepcopy(found[: self.max]), count=total)


class FakeSupabase:
    def __init__(self):
        self.tables = {}
        self.auth = SimpleNamespace(get_user=self._get_user)

    def table(self, name):
        return FakeQuery(self.tables.setdefault(name, []))

    @staticmethod
    def _get_user(token):
        if token not in USERS:
            raise supabase.AuthApiError("invalid JWT", 403, "bad_jwt")
        return SimpleNamespace(user=SimpleNamespace(id=USERS[token]))


fake = FakeSupabase()
# Patched before any ``src`` module is imported, so src.database picks it up.
supabase.create_client = lambda *_args, **_kwargs: fake


def _device(device_id, key, system_id):
    return {
        "id": device_id,
        "system_id": system_id,
        "name": device_id,
        "api_key_hash": hashlib.sha256(key.encode()).hexdigest(),
        "is_active": True,
        "last_seen": None,
        "relay_state": False,
    }


@pytest.fixture(autouse=True)
def fake_db():
    fake.tables = {
        "devices": [
            _device("ESP32_01", DEVICE_KEY, SYSTEM_ID),
            _device("ESP32_02", OTHER_DEVICE_KEY, str(uuid.uuid4())),
        ],
        "system_members": [
            {"id": "m1", "system_id": SYSTEM_ID, "user_id": MEMBER_ID}
        ],
    }
    return fake

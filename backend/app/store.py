"""Persistence: one table of JSON documents addressed by (pk, sk).

The same six operations are implemented on SQLite (local, tests, single node) and
DynamoDB (AWS). Everything that must be exactly-once is built on `update` and
`put_if_absent`, which are atomic on both.
"""

import json
import random
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol

from . import isolation
from .config import settings

Doc = dict[str, Any]


class Store(Protocol):
    def get(self, pk: str, sk: str) -> Doc | None: ...
    def put(self, pk: str, sk: str, doc: Doc) -> None: ...
    def put_if_absent(self, pk: str, sk: str, doc: Doc) -> bool: ...
    def update(self, pk: str, sk: str, fn: Callable[[Doc | None], tuple[Doc | None, Any]]) -> Any:
        """Atomic read-modify-write. fn returns (new_doc, result); new_doc None means no write."""
        ...

    def query(self, pk: str, prefix: str = "", fresh: bool = True) -> list[Doc]: ...
    def delete(self, pk: str, sk: str) -> None: ...


class SQLiteStore:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        with self._tx() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS docs (pk TEXT, sk TEXT, doc TEXT NOT NULL, PRIMARY KEY (pk, sk)) WITHOUT ROWID"
            )

    def _conn(self) -> sqlite3.Connection:
        db = getattr(self._local, "db", None)
        if db is None:
            db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA synchronous=NORMAL")
            self._local.db = db
        return db

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        db = self._conn()
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
        except BaseException:
            db.execute("ROLLBACK")
            raise
        db.execute("COMMIT")

    @staticmethod
    def _read(db: sqlite3.Connection, pk: str, sk: str) -> Doc | None:
        row = db.execute("SELECT doc FROM docs WHERE pk=? AND sk=?", (pk, sk)).fetchone()
        return json.loads(row[0]) if row else None

    def get(self, pk: str, sk: str) -> Doc | None:
        return self._read(self._conn(), pk, sk)

    def put(self, pk: str, sk: str, doc: Doc) -> None:
        self._conn().execute(
            "INSERT INTO docs VALUES (?,?,?) ON CONFLICT(pk,sk) DO UPDATE SET doc=excluded.doc",
            (pk, sk, json.dumps(doc, ensure_ascii=False)),
        )

    def put_if_absent(self, pk: str, sk: str, doc: Doc) -> bool:
        cur = self._conn().execute(
            "INSERT OR IGNORE INTO docs VALUES (?,?,?)", (pk, sk, json.dumps(doc, ensure_ascii=False))
        )
        return cur.rowcount == 1

    def update(self, pk, sk, fn):
        with self._tx() as db:
            new, result = fn(self._read(db, pk, sk))
            if new is not None:
                db.execute(
                    "INSERT INTO docs VALUES (?,?,?) ON CONFLICT(pk,sk) DO UPDATE SET doc=excluded.doc",
                    (pk, sk, json.dumps(new, ensure_ascii=False)),
                )
            return result

    def query(self, pk: str, prefix: str = "", fresh: bool = True) -> list[Doc]:
        rows = self._conn().execute(
            "SELECT doc FROM docs WHERE pk=? AND sk>=? AND sk<? ORDER BY sk",
            (pk, prefix, prefix + "\U0010ffff"),
        )
        return [json.loads(r[0]) for r in rows]

    def delete(self, pk: str, sk: str) -> None:
        self._conn().execute("DELETE FROM docs WHERE pk=? AND sk=?", (pk, sk))


class DynamoStore:
    def __init__(self, table: str, region: str):
        import boto3
        from botocore.config import Config

        cfg = Config(retries={"max_attempts": 6, "mode": "adaptive"}, max_pool_connections=64)
        self.db = boto3.client("dynamodb", region_name=region, config=cfg)
        self.table = table

    @staticmethod
    def _item(pk: str, sk: str, doc: Doc, version: int) -> dict:
        return {
            "pk": {"S": pk},
            "sk": {"S": sk},
            "v": {"N": str(version)},
            "doc": {"S": json.dumps(doc, ensure_ascii=False)},
        }

    def _read(self, pk: str, sk: str) -> tuple[Doc | None, int]:
        res = self.db.get_item(
            TableName=self.table, Key={"pk": {"S": pk}, "sk": {"S": sk}}, ConsistentRead=True
        )
        item = res.get("Item")
        return (json.loads(item["doc"]["S"]), int(item["v"]["N"])) if item else (None, 0)

    def get(self, pk: str, sk: str) -> Doc | None:
        return self._read(pk, sk)[0]

    def put(self, pk: str, sk: str, doc: Doc) -> None:
        # A time-based version keeps unconditional writes visible to concurrent `update` calls.
        self.db.put_item(TableName=self.table, Item=self._item(pk, sk, doc, time.time_ns()))

    def put_if_absent(self, pk: str, sk: str, doc: Doc) -> bool:
        try:
            self.db.put_item(
                TableName=self.table,
                Item=self._item(pk, sk, doc, 1),
                ConditionExpression="attribute_not_exists(pk)",
            )
            return True
        except self.db.exceptions.ConditionalCheckFailedException:
            return False

    def update(self, pk, sk, fn):
        for attempt in range(40):
            doc, version = self._read(pk, sk)
            new, result = fn(doc)
            if new is None:
                return result
            cond: dict[str, Any] = {"ConditionExpression": "attribute_not_exists(pk)"}
            if version:
                cond = {
                    "ConditionExpression": "v = :v",
                    "ExpressionAttributeValues": {":v": {"N": str(version)}},
                }
            try:
                self.db.put_item(TableName=self.table, Item=self._item(pk, sk, new, version + 1), **cond)
                return result
            except self.db.exceptions.ConditionalCheckFailedException:
                time.sleep(random.uniform(0, min(0.5, 0.01 * 2**attempt)))
        raise RuntimeError(f"Too much contention updating {pk}/{sk}")

    def query(self, pk: str, prefix: str = "", fresh: bool = True) -> list[Doc]:
        expr, values = "pk = :p", {":p": {"S": pk}}
        if prefix:
            expr += " AND begins_with(sk, :s)"
            values[":s"] = {"S": prefix}
        out: list[Doc] = []
        kwargs: dict[str, Any] = {}
        while True:
            res = self.db.query(
                TableName=self.table,
                KeyConditionExpression=expr,
                ExpressionAttributeValues=values,
                ConsistentRead=fresh,  # half the price without, may miss the last second
                **kwargs,
            )
            out += [json.loads(i["doc"]["S"]) for i in res["Items"]]
            if "LastEvaluatedKey" not in res:
                return out
            kwargs = {"ExclusiveStartKey": res["LastEvaluatedKey"]}

    def delete(self, pk: str, sk: str) -> None:
        self.db.delete_item(TableName=self.table, Key={"pk": {"S": pk}, "sk": {"S": sk}})


_store: Store | None = None
_store_lock = threading.Lock()


def get_store() -> Store:
    global _store
    if world := isolation.current():
        return world.store
    if _store is None:
        with _store_lock:
            if _store is None:
                if settings.store == "dynamo":
                    _store = DynamoStore(settings.dynamo_table, settings.aws_region)
                else:
                    _store = SQLiteStore(settings.sqlite_path)
    return _store


def set_store(store: Store | None) -> None:
    global _store
    _store = store


_held = threading.local()


class LockTimeout(Exception):
    pass


@contextmanager
def lock(name: str, wait_s: float = 90, lease_s: float = 300) -> Iterator[None]:
    """A lease held in the store, so it works across threads, processes and Lambda instances."""
    held = getattr(_held, "names", None)
    if held is None:
        held = _held.names = set()
    if name in held:  # re-entrant within one thread
        yield
        return
    store = get_store()
    token = f"{time.time_ns()}-{random.getrandbits(48):x}"
    give_up = time.monotonic() + wait_s

    def acquire(doc: Doc | None):
        if doc and doc["token"] == token:
            return None, True  # our own write, sent twice by the SDK after its answer was lost
        if doc and doc["token"] and doc["until"] > time.time():
            return None, False
        return {"token": token, "until": time.time() + lease_s}, True

    delay = 0.02
    while not store.update("LOCK", name, acquire):
        if time.monotonic() > give_up:
            raise LockTimeout(name)
        time.sleep(delay + random.uniform(0, delay))
        delay = min(delay * 1.6, 0.5)
    held.add(name)
    try:
        yield
    finally:
        held.discard(name)
        store.update(
            "LOCK",
            name,
            lambda d: ({"token": "", "until": 0}, None) if d and d["token"] == token else (None, None),
        )

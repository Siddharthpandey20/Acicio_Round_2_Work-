"""The same behaviour is required of both backends."""

import boto3
import pytest
from moto import mock_aws

from app.store import DynamoStore, SQLiteStore


@pytest.fixture(params=["sqlite", "dynamo"])
def db(request, tmp_path, monkeypatch):
    if request.param == "sqlite":
        yield SQLiteStore(str(tmp_path / "s.db"))
        return
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        boto3.client("dynamodb", region_name="ap-south-1").create_table(
            TableName="t",
            BillingMode="PAY_PER_REQUEST",
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("pk", "sk")],
        )
        yield DynamoStore("t", "ap-south-1")


def test_store(db):
    assert db.get("a", "1") is None
    assert db.put_if_absent("a", "1", {"n": 1.5, "t": "தமிழ்"})
    assert not db.put_if_absent("a", "1", {"n": 2})
    assert db.get("a", "1") == {"n": 1.5, "t": "தமிழ்"}
    assert db.update("a", "1", lambda d: ({**d, "n": 3}, "ok")) == "ok"
    assert db.update("a", "1", lambda d: (None, d["n"])) == 3
    assert db.update("a", "2", lambda d: ({"new": d is None}, d)) is None
    db.put("a", "b#1", {"x": 1})
    db.put("other", "1", {"x": 1})
    assert len(db.query("a")) == 3 and db.query("a", "b#") == [{"x": 1}]
    db.delete("a", "2")
    assert db.get("a", "2") is None


def test_threads_that_start_together_share_one_key(tmp_path, monkeypatch):
    """A reader once saw the key file before its writer had filled it."""
    from concurrent.futures import ThreadPoolExecutor

    from app import crypto

    monkeypatch.setattr(crypto.settings, "encryption_key", "")
    for n in range(40):
        (tmp_path / str(n)).mkdir()
        monkeypatch.setattr(crypto.settings, "sqlite_path", str(tmp_path / str(n) / "app.db"))
        with ThreadPoolExecutor(8) as pool:
            keys = set(pool.map(lambda _: crypto._key.__wrapped__(), range(8)))
        assert len(keys) == 1 and len(keys.pop()) == 44
        assert [p.name for p in (tmp_path / str(n)).iterdir()] == ["app.key"]

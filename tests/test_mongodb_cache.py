from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

import pymongo
import pytest
from clear import ClearTests
from common import CommonTests
from has import HasTests
from python_clock import PythonClockTests
from serializer import SerializerTests

from cachelib.mongodb import MongoDbCache


@pytest.fixture(autouse=True, params=[MongoDbCache])
def cache_factory(request, key_prefix):
    client = pymongo.MongoClient()

    def _factory(self, *args, **kwargs):
        kwargs["client"] = client
        kwargs["db"] = "test-db"
        kwargs["collection"] = "test-collection"
        kwargs.setdefault("key_prefix", key_prefix)

        rc = request.param(*args, **kwargs)
        index_info = rc.client.index_information()
        all_keys = {
            subkey[0] for value in index_info.values() for subkey in value["key"]
        }
        assert "id" in all_keys, "Failed to create index on 'id' field"
        rc.clear()
        return rc

    if request.cls:
        request.cls.cache_factory = _factory

    yield

    client.close()


@pytest.mark.network
class TestMongoDbCache(
    PythonClockTests,
    CommonTests,
    ClearTests,
    HasTests,
    SerializerTests,
):
    def test_concurrent_add(self):
        cache = self.cache_factory()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda v: cache.add("lock", v), range(8)))
        assert results.count(True) == 1
        assert cache.get("lock") == results.index(True)

    def test_expired_before_cleanup(self, monkeypatch):
        cache = self.cache_factory()
        # Advance the application clock only, so MongoDB retains expired rows.
        now = cache._utcnow()
        monkeypatch.setattr(cache, "_utcnow", lambda: now)
        cache.set("session", "old", timeout=3600)
        cache.set("lock", "old", timeout=3600)
        cache.set("permanent", "keep", timeout=0)
        now += timedelta(hours=1)

        assert cache.get("session") is None
        assert not cache.has("session")
        assert cache.get_many("session", "permanent") == [None, "keep"]
        assert cache.get_dict("session", "missing") == {
            "session": None,
            "missing": None,
        }
        assert cache.add("lock", "new", timeout=3600)
        assert not cache.add("lock", "other")
        assert not cache.add("permanent", "other")
        assert cache.get("lock") == "new"
        assert cache.client.count_documents({}) == 3

    def test_refresh_and_remove_deadline(self, monkeypatch):
        cache = self.cache_factory()
        now = cache._utcnow()
        monkeypatch.setattr(cache, "_utcnow", lambda: now)
        cache.set_many({"session": 1, "single": 1, "bulk": 1}, timeout=3600)
        now += timedelta(minutes=30)
        cache.set("session", 2, timeout=3600)
        cache.set("single", 2, timeout=0)
        assert cache.set_many({"bulk": 2}, timeout=0) == ["bulk"]
        now += timedelta(minutes=30)
        assert cache.get_many("session", "single", "bulk") == [2, 2, 2]
        now += timedelta(minutes=30)
        assert cache.get_many("session", "single", "bulk") == [None, 2, 2]

    @pytest.fixture
    def existing_cache(self):
        cache = self.cache_factory()
        try:
            yield cache
        finally:
            cache.client.drop()

    @pytest.mark.parametrize("deadline", [None, 60, 0])
    def test_existing_indexes(self, existing_cache, deadline):
        collection = existing_cache.client
        collection.drop_indexes()
        collection.create_index([("expiration", 1), ("id", 1)])
        if deadline == 0:
            collection.create_index("id", name="cache_key", unique=True)
            collection.create_index("expiration", name="deadline", expireAfterSeconds=0)
        else:
            collection.create_index("id")
            options = {} if deadline is None else {"expireAfterSeconds": deadline}
            collection.create_index("expiration", **options)

        existing_cache.set("session", "value")
        reopened = MongoDbCache(
            collection.database.client,
            collection.database.name,
            collection.name,
            key_prefix=existing_cache.key_prefix,
        )
        assert reopened.get("session") == "value"
        assert not reopened.add("session", "duplicate")
        reopened.clear()
        assert existing_cache.add("session", "new")
        assert not existing_cache.add("session", "other")
        indexes = collection.index_information()
        name = "deadline" if deadline == 0 else "expiration_1"
        assert indexes[name]["expireAfterSeconds"] == 0
        assert "expiration_1_id_1" in indexes

    def test_unrelated_name_conflict(self, existing_cache):
        collection = existing_cache.client
        collection.drop_index("expiration_1")
        collection.create_index("other", name="expiration_1")
        with pytest.raises(pymongo.errors.OperationFailure):
            MongoDbCache(
                collection.database.client, collection.database.name, collection.name
            )
        assert collection.index_information()["expiration_1"]["key"] == [("other", 1)]

    def test_clear_keeps_id_index(self):
        cache = self.cache_factory()
        assert cache.set("bacon", "eggs")
        assert cache.clear()
        index_info = cache.client.index_information()
        all_keys = {
            subkey[0] for value in index_info.values() for subkey in value["key"]
        }
        assert "id" in all_keys

    def test_add_does_not_overwrite_concurrent_write(self):
        cache = self.cache_factory()
        assert cache.set("bacon", "eggs")
        # simulate another client writing the key after add() checked for it
        with patch.object(cache, "has", return_value=False):
            assert not cache.add("bacon", "spam")
        assert cache.get("bacon") == "eggs"

    def test_expiration_is_indexed(self):
        # expired records are looked up on every operation
        cache = self.cache_factory()
        assert cache.set("bacon", "eggs")
        leading_keys = {
            index["key"][0][0] for index in cache.client.index_information().values()
        }
        assert "expiration" in leading_keys


class TestMongoDbCacheCheckConnection:
    # nothing listens on port 1; short timeouts keep the ping failure fast
    def test_unreachable_server_raises_when_enabled(self):
        client = pymongo.MongoClient(
            "mongodb://127.0.0.1:1/",
            serverSelectionTimeoutMS=100,
            connectTimeoutMS=100,
        )
        try:
            with pytest.raises(RuntimeError, match="could not connect to MongoDB"):
                MongoDbCache(client=client, check_connection=True)
        finally:
            client.close()


@pytest.mark.network
class TestMongoDbCacheCheckConnectionLive:
    def test_reachable_server_constructs_and_works(self):
        client = pymongo.MongoClient()
        try:
            cache = MongoDbCache(
                client=client,
                db="test-db",
                collection="test-collection",
                check_connection=True,
            )
            assert cache.set("check-connection-key", "value")
            assert cache.get("check-connection-key") == "value"
        finally:
            client.close()

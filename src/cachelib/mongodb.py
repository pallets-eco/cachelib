import datetime as dt
import typing as _t

from cachelib.base import BaseCache
from cachelib.serializers import MongoDbSerializer


class MongoDbCache(BaseCache):
    """
    Implementation of :class:`~.BaseCache` that uses mongodb
    collection as the backend.

    Limitations: maximum ``MongoDB`` document size is 16 MB

    :param client: mongodb client or connection string
    :param db: mongodb database name
    :param collection: mongodb collection name
    :param default_timeout: Set the timeout after which cache entries expire,
        either a number of seconds or a :class:`datetime.timedelta`

        .. versionchanged:: 0.17.0
            Accepts a :class:`datetime.timedelta`.
    :param key_prefix: A prefix that should be added to all keys.
    :param ignore_delete_many_errors: If False, delete_many() will raise
        a RuntimeError if any key fails to delete. Keys that do not
        exist are considered successfully deleted and do not raise.

        .. versionadded:: 0.16.0
    :param check_connection: If True, the constructor will verify the
        connection to the mongodb server and raise a RuntimeError if it fails.
        If False (default), connection errors are ignored at construction
        and surface on first use.

        .. versionadded:: 0.16.1

    .. versionchanged:: 0.17.3
        Add native MongoDB TTL expiration to improve cache performance.
    """

    serializer = MongoDbSerializer()

    def __init__(
        self,
        client: _t.Any = None,
        db: str = "cache-db",
        collection: str = "cache-collection",
        default_timeout: int | dt.timedelta = 300,
        key_prefix: str | None = None,
        ignore_delete_many_errors: bool = True,
        check_connection: bool = False,
        **kwargs: _t.Any,
    ):
        self.check_connection = check_connection
        super().__init__(
            default_timeout, ignore_delete_many_errors=ignore_delete_many_errors
        )
        try:
            import pymongo
        except ImportError as err:
            raise RuntimeError("no pymongo module found") from err

        if client is None or isinstance(client, str):
            client = pymongo.MongoClient(host=client, **kwargs)
        if self.check_connection:
            try:
                client.admin.command("ping")
            except pymongo.errors.PyMongoError as err:
                raise RuntimeError(
                    f"could not connect to MongoDB server: {err}"
                ) from err
        store = client[db][collection]
        self.client = store.with_options(
            codec_options=store.codec_options.with_options(tz_aware=True, tzinfo=dt.UTC)
        )
        self.key_prefix = key_prefix or ""
        self.collection = collection
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        indexes = self.client.index_information()
        unique_id = False
        deadlines = []
        for name, index in indexes.items():
            if "partialFilterExpression" in index:
                continue
            if index["key"] in ([("id", 1)], [("id", -1)]) and index.get("unique"):
                unique_id = True
            if index["key"] in ([("expiration", 1)], [("expiration", -1)]):
                deadlines.append((name, index))

        if not unique_id:
            # Never drop an existing key index while other clients use it.
            name = "cachelib_unique_id" if "id_1" in indexes else "id_1"
            self.client.create_index("id", unique=True, name=name)

        if any(i.get("expireAfterSeconds") == 0 for _, i in deadlines):
            return
        if len(deadlines) == 1:
            name, index = deadlines[0]
            if not index.get("unique") and (
                name == "expiration_1" or "expiration_1" not in indexes
            ):
                self.client.drop_index(name)
        self.client.create_index("expiration", expireAfterSeconds=0)

    def _utcnow(self) -> dt.datetime:
        """Return a tz-aware UTC datetime representing the current time"""
        return dt.datetime.now(dt.UTC)

    def _load(self, record: dict[str, _t.Any]) -> _t.Any:
        # TTL deletion is asynchronous.
        if "expiration" in record and record["expiration"] <= self._utcnow():
            return None
        return self.serializer.loads(record["val"])

    def get(self, key: str) -> _t.Any:
        """
        Get a cache item

        :param key: The cache key of the item to fetch
        :return: cache value if not expired, else ``None``
        """
        record = self.client.find_one({"id": self.key_prefix + key})
        return self._load(record) if record else None

    def delete(self, key: str) -> bool:
        """
        Deletes an item from the cache.  This is a no-op if the item doesn't
        exist

        :param key: Key of the item to delete.
        :return: True if the key existed and was deleted
        """
        res = self.client.delete_one({"id": self.key_prefix + key})
        deleted = bool(res.deleted_count > 0)
        return deleted

    def _build_dict(
        self, value: bytes, now: dt.datetime, timeout: int
    ) -> dict[str, _t.Any]:
        fields: dict[str, _t.Any] = {"val": value}
        update: dict[str, _t.Any] = {"$set": fields}
        if timeout > 0:
            fields["expiration"] = now + dt.timedelta(seconds=timeout)
        else:
            # A permanent value must not inherit the previous deadline.
            update["$unset"] = {"expiration": ""}
        return update

    def _update(
        self, value: _t.Any, now: dt.datetime, timeout: int
    ) -> dict[str, _t.Any] | None:
        dumped = self.serializer.dumps(value)
        if dumped is None:
            return None
        return self._build_dict(dumped, now, timeout)

    def set(
        self, key: str, value: _t.Any, timeout: int | dt.timedelta | None = None
    ) -> bool:
        update = self._update(value, self._utcnow(), self._normalize_timeout(timeout))
        if update is None:
            return False
        self.client.update_one({"id": self.key_prefix + key}, update, upsert=True)
        return True

    def set_many(
        self, mapping: dict[str, _t.Any], timeout: int | dt.timedelta | None = None
    ) -> list[_t.Any]:
        from pymongo import UpdateOne

        operations = []
        updated_keys = []
        now = self._utcnow()
        normalized_timeout = self._normalize_timeout(timeout)
        for key, val in mapping.items():
            if (update := self._update(val, now, normalized_timeout)) is not None:
                operations.append(
                    UpdateOne(
                        {"id": self.key_prefix + key},
                        update,
                        upsert=True,
                    )
                )
                updated_keys.append(key)

        if len(operations) > 0:
            self.client.bulk_write(operations)
        return updated_keys

    def get_many(self, *keys: str) -> list[_t.Any]:
        results = self.get_dict(*keys)
        values = []
        for key in keys:
            values.append(results.get(key, None))
        return values

    def get_dict(self, *keys: str) -> dict[str, _t.Any]:
        query = self.client.find(
            {"id": {"$in": [self.key_prefix + key for key in keys]}}
        )
        results = dict.fromkeys(keys, None)
        for item in query:
            value = self._load(item)
            results[item["id"][len(self.key_prefix) :]] = value
        return results

    def add(
        self, key: str, value: _t.Any, timeout: int | dt.timedelta | None = None
    ) -> bool:
        from pymongo.errors import DuplicateKeyError

        now = self._utcnow()
        cache_id = self.key_prefix + key
        update = self._update(value, now, self._normalize_timeout(timeout))
        if update is None:
            return False
        # Reclaim expired entries atomically. A live key rejects the insert.
        try:
            self.client.update_one(
                {"id": cache_id, "expiration": {"$lte": now}}, update, upsert=True
            )
        except DuplicateKeyError as exc:
            if exc.details and exc.details.get("keyValue") == {"id": cache_id}:
                return False
            raise
        return True

    def has(self, key: str) -> bool:
        record = self.get(key)
        return record is not None

    def delete_many(self, *keys: str) -> list[_t.Any]:
        res = list(keys)
        filter = {"id": {"$in": [self.key_prefix + key for key in keys]}}
        result = self.client.delete_many(filter)

        if result.deleted_count != len(keys):
            existing_keys = [
                item["id"][len(self.key_prefix) :] for item in self.client.find(filter)
            ]
            res = [item for item in keys if item not in existing_keys]
            if not self.ignore_delete_many_errors and existing_keys:
                raise RuntimeError(f"Failed to delete keys: {existing_keys}")
        return res

    def clear(self) -> bool:
        # Keep the unique and TTL indexes in place.
        self.client.delete_many({})
        return True

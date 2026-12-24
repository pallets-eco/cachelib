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
        self.client = client[db][collection]
        index_info = self.client.index_information()
        if not any(
            len(i["key"]) == 1
            and i["key"][0][0] == "id"
            and i.get("unique")
            and "partialFilterExpression" not in i
            for i in index_info.values()
        ):
            self.client.create_index("id", unique=True)
        self._ttl_enabled = self._ensure_ttl_index(index_info)
        self.key_prefix = key_prefix or ""
        self.collection = collection

    def _ensure_ttl_index(self, indexes: dict[str, _t.Any]) -> bool:
        from pymongo.errors import OperationFailure

        # Never change an existing index or require collMod privileges.
        existing = [
            index
            for index in indexes.values()
            if len(index["key"]) == 1 and index["key"][0][0] == "expiration"
        ]
        if existing:
            return any(
                index.get("expireAfterSeconds") == 0
                and "partialFilterExpression" not in index
                for index in existing
            )
        try:
            self.client.create_index("expiration", expireAfterSeconds=0)
        except OperationFailure as e:
            if e.code != 13:  # Unauthorized
                raise
            return False
        return True

    def _utcnow(self) -> dt.datetime:
        """Return a tz-aware UTC datetime representing the current time"""
        return dt.datetime.now(dt.UTC)

    def _expire_records(self) -> _t.Any:
        if self._ttl_enabled:
            return None
        res = self.client.delete_many({"expiration": {"$lte": self._utcnow()}})
        return res

    def _read_filter(self, key: _t.Any) -> dict[str, _t.Any]:
        return {
            "id": key,
            "$or": [
                {"expiration": {"$gt": self._utcnow()}},
                {"expiration": {"$exists": False}},
            ],
        }

    def get(self, key: str) -> _t.Any:
        """
        Get a cache item

        :param key: The cache key of the item to fetch
        :return: cache value if not expired, else ``None``
        """
        self._expire_records()
        record = self.client.find_one(self._read_filter(self.key_prefix + key))
        value = None
        if record:
            value = self.serializer.loads(record["val"])
        return value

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

    def _update(
        self, value: _t.Any, now: dt.datetime, timeout: int
    ) -> dict[str, _t.Any]:
        fields: dict[str, _t.Any] = {"val": self.serializer.dumps(value)}
        update: dict[str, _t.Any] = {"$set": fields}
        if timeout > 0:
            fields["expiration"] = now + dt.timedelta(seconds=timeout)
        else:
            # A permanent value must not inherit the previous deadline.
            update["$unset"] = {"expiration": ""}
        return update

    def _set(
        self,
        key: str,
        value: _t.Any,
        timeout: int | dt.timedelta | None = None,
        overwrite: bool | None = True,
    ) -> _t.Any:
        """
        Store a cache item, with the option to not overwrite existing items

        :param key: Cache key to use
        :param value: a serializable object
        :param timeout: The timeout for the cached item, to override
            the default. Either a number of seconds or a
            :class:`datetime.timedelta`.
        :param overwrite: If true, overwrite any existing cache item with key.
            If false, the new value will only be stored if no
            non-expired cache item exists with key.
        :return: True if the new item was stored.
        """
        normalized_timeout = self._normalize_timeout(timeout)
        now = self._utcnow()

        query: dict[str, _t.Any] = {"id": self.key_prefix + key}
        update = self._update(value, now, normalized_timeout)
        if not overwrite:
            from pymongo.errors import DuplicateKeyError

            # Reclaim an expired key atomically. A live key makes the upsert
            # attempt an insert, which the unique id index rejects.
            query["expiration"] = {"$lte": now}
            try:
                self.client.update_one(query, update, upsert=True)
            except DuplicateKeyError as e:
                if e.details and e.details.get("keyValue") == {"id": query["id"]}:
                    return False
                raise
        else:
            self.client.update_one(query, update, upsert=True)
        return True

    def set(
        self, key: str, value: _t.Any, timeout: int | dt.timedelta | None = None
    ) -> _t.Any:
        self._expire_records()
        return self._set(key, value, timeout=timeout, overwrite=True)

    def set_many(
        self, mapping: dict[str, _t.Any], timeout: int | dt.timedelta | None = None
    ) -> list[_t.Any]:
        self._expire_records()
        from pymongo import UpdateOne

        operations = []
        now = self._utcnow()
        normalized_timeout = self._normalize_timeout(timeout)
        for key, val in mapping.items():
            operations.append(
                UpdateOne(
                    {"id": self.key_prefix + key},
                    self._update(val, now, normalized_timeout),
                    upsert=True,
                )
            )

        self.client.bulk_write(operations)
        return list(mapping)

    def get_many(self, *keys: str) -> list[_t.Any]:
        results = self.get_dict(*keys)
        values = []
        for key in keys:
            values.append(results.get(key, None))
        return values

    def get_dict(self, *keys: str) -> dict[str, _t.Any]:
        self._expire_records()
        query = self.client.find(
            self._read_filter({"$in": [self.key_prefix + key for key in keys]})
        )
        results = dict.fromkeys(keys, None)
        for item in query:
            value = self.serializer.loads(item["val"])
            results[item["id"][len(self.key_prefix) :]] = value
        return results

    def add(
        self, key: str, value: _t.Any, timeout: int | dt.timedelta | None = None
    ) -> _t.Any:
        self._expire_records()
        return self._set(key, value, timeout=timeout, overwrite=False)

    def has(self, key: str) -> bool:
        self._expire_records()
        record = self.get(key)
        return record is not None

    def delete_many(self, *keys: str) -> list[_t.Any]:
        self._expire_records()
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

Backend Feature Comparison
==========================

This page summarizes the CacheLib backend API surface and highlights notable
capabilities or gaps in the underlying external clients. It is intended as a
starting point for follow-up issues, not as a claim that every client feature
should be exposed by CacheLib.

The comparison is based on the CacheLib implementation in ``src/cachelib/`` on
the ``main`` branch. External client features that are not exposed by CacheLib
are listed as opportunities to evaluate; they are not automatically required.

Common CacheLib API
-------------------

All backends inherit :class:`cachelib.base.BaseCache` and provide the same core
methods:

- ``get(key)``
- ``set(key, value, timeout=None)``
- ``add(key, value, timeout=None)`` (only stores when the key is missing)
- ``delete(key)``
- ``get_many(*keys)`` / ``get_dict(*keys)``
- ``set_many(mapping, timeout=None)``
- ``delete_many(*keys)``
- ``has(key)``
- ``clear()``
- ``inc(key, delta=1)`` / ``dec(key, delta=1)``

``timeout`` is normalized by ``BaseCache``: ``None`` uses ``default_timeout``,
``0`` means "never expires" (backend-specific representation), and
``datetime.timedelta`` values are accepted.

Operation support matrix
------------------------

The table below describes CacheLib behavior. "Native" means the backend uses a
client/server feature directly; "Fallback" means BaseCache's default
Python-level loop or get+set implementation is used.

.. list-table::
   :header-rows: 1
   :widths: 18 10 10 10 10 10 10 10 10

   * - Backend
     - get/set/delete
     - expires
     - get_many
     - set_many
     - delete_many
     - has
     - clear
     - inc/dec
   * - ``SimpleCache``
     - Native (in-process dict)
     - Yes (per-entry timestamp)
     - Fallback loop
     - Fallback loop
     - Fallback loop
     - Native
     - Native
     - Native (locked, non-atomic across processes)
   * - ``FileSystemCache``
     - Native (file per key)
     - Yes (timestamp in file)
     - Fallback loop
     - Fallback loop
     - Fallback loop
     - Native (reads header)
     - Native
     - Fallback get+set (not atomic)
   * - ``RedisCache`` / ``RedisSentinelCache`` / ``RedisClusterCache``
     - Native
     - Yes (``SET ... EX`` / ``EXPIRE``)
     - Native (``MGET``)
     - Native (pipeline ``SET``)
     - Native (``DELETE`` + ``EXISTS`` check)
     - Native (``EXISTS``)
     - Native (``DEL`` by prefix or ``FLUSHDB``)
     - Native (``INCRBY``, atomic)
   * - ``ValkeyCache``
     - Native
     - Yes (``SET ... EX`` / ``EXPIRE``)
     - Native (``MGET``)
     - Native (pipeline ``SET``)
     - Native (``DELETE`` + ``EXISTS`` check)
     - Native (``EXISTS``)
     - Native (``DEL`` by prefix or ``FLUSHDB``)
     - Native (``INCRBY``, atomic)
   * - ``MemcachedCache`` / ``SASLMemcachedCache``
     - Native
     - Yes (memcached expiry timestamp)
     - Native (``get_multi``)
     - Native (``set_multi``)
     - Native (``delete_multi`` + ``has`` check)
     - Native (``append`` probe)
     - Native (``flush_all``)
     - Fallback get+set (not atomic)
   * - ``SpreadSASLMemcachedCache``
     - Native (chunked)
     - Yes
     - Fallback loop (chunks per key)
     - Fallback loop (chunks per key)
     - Native (deletes chunk keys)
     - Native
     - Inherited ``flush_all``
     - Fallback get+set (not atomic)
   * - ``MongoDbCache``
     - Native
     - Yes (TTL index on ``expiration``)
     - Native (``$in`` query)
     - Native (``bulk_write`` upserts)
     - Native (``delete_many``)
     - Native (``get``)
     - Native (deletes documents, keeps indexes)
     - Fallback get+set (not atomic)
   * - ``DynamoDbCache``
     - Native
     - Yes (TTL attribute)
     - Fallback loop
     - Fallback loop
     - Fallback loop
     - Native (projection get)
     - Native (scan + batch delete)
     - Fallback get+set (not atomic)
   * - ``UWSGICache``
     - Native (uWSGI cache API)
     - Yes (uWSGI expiry)
     - Fallback loop
     - Fallback loop
     - Fallback loop
     - Native (``cache_exists``)
     - Native (``cache_clear``)
     - Fallback get+set (not atomic)

Backend notes and candidate follow-up areas
-------------------------------------------

The items below are evaluation notes. Each one should be validated against the
target client version and CacheLib's API stability goals before becoming an
implementation issue.

DynamoDB (``boto3``)
~~~~~~~~~~~~~~~~~~~~

Supported by CacheLib:

- ``get``/``set``/``add``/``delete``/``has``/``clear``.
- Per-item TTL via ``expiration_time`` attribute; table is created with TTL
  enabled when CacheLib creates the table.
- ``default_timeout=0`` stores a non-expiring item.

Gaps / opportunities to evaluate:

- ``get_many``/``set_many``/``delete_many`` use BaseCache loops, so they issue
  one request per key. DynamoDB ``BatchGetItem``/``BatchWriteItem`` could reduce
  round trips but add retry/unprocessed-item handling and size limits.
- ``inc``/``dec`` use non-atomic get+set. DynamoDB ``UpdateItem`` with
  ``ADD``/conditional expressions could provide atomic counters.
- No ``ttl()``/expiration introspection API in CacheLib.
- ``clear()`` scans and batch-deletes all items, which can be expensive for
  large tables.
- No support for DynamoDB-specific options such as consistent reads, custom
  endpoints/local DynamoDB configuration beyond ``boto3.resource`` kwargs, or
  item-size/error handling beyond generic exception handling in ``add``.

Memcached (``pylibmc``, ``python-memcached``, ``libmc``, GAE memcache)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Supported by CacheLib:

- Core CRUD plus ``get_many``/``set_many``/``delete_many``.
- SASL authentication through ``SASLMemcachedCache`` (``pylibmc`` binary
  protocol).
- Large-value chunking through ``SpreadSASLMemcachedCache``.
- ``key_prefix`` and key validation.

Gaps / opportunities to evaluate:

- ``inc``/``dec`` are not atomic; memcached provides ``incr``/``decr``.
- No ``touch`` (refresh TTL without fetching value).
- No compare-and-swap (``gets``/``cas``) API.
- ``has()`` uses an ``append`` probe as an existence check; a dedicated metadata
  command would be clearer when available.
- No stats/configuration surface (for example slab/item diagnostics).
- Client-specific behavior differs (``python-memcached`` vs ``pylibmc`` vs
  ``libmc`` return values and supported options).

MongoDB (``pymongo``)
~~~~~~~~~~~~~~~~~~~~~

Supported by CacheLib:

- Core CRUD plus native ``get_many``/``get_dict``/``set_many``/``delete_many``.
- TTL expiration via a MongoDB TTL index on ``expiration``.
- Atomic add/reclaim behavior using an upsert guarded by expiration.
- ``clear()`` removes documents but keeps indexes.

Gaps / opportunities to evaluate:

- ``inc``/``dec`` are non-atomic get+set; MongoDB ``findOneAndUpdate`` with
  ``$inc`` could make counters atomic.
- No ``touch``/TTL refresh API.
- No support for capped collections or storage-engine-specific options.
- No API for configuring write/read concern beyond passing ``MongoClient``
  keyword arguments.
- Large values are constrained by MongoDB document size (noted in docstring).

Redis (``redis-py``)
~~~~~~~~~~~~~~~~~~~~

Supported by CacheLib:

- Core CRUD plus native ``get_many``/``set_many``/``delete_many``.
- Atomic ``inc``/``dec`` via ``INCRBY``.
- ``add()`` uses ``SETNX`` + ``EXPIRE``.
- ``unlink()`` exists on the Redis base backend for asynchronous removal.
- Sentinel and Cluster variants.
- ``key_prefix`` can be a string or callable.

Gaps / opportunities to evaluate:

- No CacheLib API for ``ttl``/``pttl``, ``expire``/``touch``, ``getdel``,
  ``getex``, or ``set`` options (``NX``/``XX``/``KEEPTTL``/``GET``).
- ``clear()`` uses ``KEYS`` when a prefix is configured; ``SCAN`` would be safer
  for large keyspaces.
- ``has()`` and delete verification use ``EXISTS``/extra round trips.
- No explicit username/ACL parameter (users may pass it through ``**kwargs`` for
  ``redis.Redis``, but it is not documented as a CacheLib parameter).
- No Redis-specific features outside the cache API (streams, pub/sub, JSON,
  etc.), which is expected unless a concrete cache use case is identified.

Valkey (``valkey-py``)
~~~~~~~~~~~~~~~~~~~~~~

Supported by CacheLib:

- Same core cache operations as Redis, including atomic ``inc``/``dec`` and
  ``unlink()`` via the shared Redis base implementation.

Gaps / opportunities to evaluate:

- No Valkey Sentinel/Cluster cache classes (Redis has them).
- Same cache-API gaps as Redis (``ttl``/``touch``/``getdel``/``getex``/``set``
  options, ``SCAN``-based prefixed clear).
- Valkey client features not covered by CacheLib should be evaluated against
  the Valkey Python client's current API and Redis compatibility expectations.

uWSGI
~~~~~

Supported by CacheLib:

- Basic cache operations (``get``/``set``/``add``/``delete``/``has``/``clear``)
  against a named uWSGI cache.
- Expiration via uWSGI cache timeout.

Gaps / opportunities to evaluate:

- No native bulk operations; BaseCache loops are used.
- No atomic increment/decrement.
- No key iteration, cache statistics, or access to uWSGI cache-specific
  configuration from CacheLib.
- PyPy is unsupported because the uWSGI API is incomplete there.

SimpleCache (in-process)
~~~~~~~~~~~~~~~~~~~~~~~~

Supported by CacheLib:

- Full common API including ``inc``/``dec``.
- Thread-safe within one process via ``threading.RLock``.
- Threshold-based pruning and expiration.

Limitations / opportunities to evaluate:

- Not shared across processes/workers.
- ``inc``/``dec`` are safe within the process lock but not across processes.
- Values are serialized with pickle by default (same as other local backends).
- No max entry size/bytes limit; threshold is count-based only.

FileSystemCache
~~~~~~~~~~~~~~~

Supported by CacheLib:

- File-per-key storage with expiration timestamps.
- Atomic-ish writes via temporary file + replace.
- Threshold-based pruning.

Limitations / opportunities to evaluate:

- ``inc``/``dec`` are non-atomic get+set and can race across processes.
- No file locking API; correctness depends on filesystem rename/chmod behavior.
- ``clear()`` removes cache files in the cache directory; this assumes the cache
  owns that directory.
- No size-based eviction, compression, or metadata API.

Issue #530
----------

Issue ``#530`` is referenced by the tracking issue but its content was not
available in this local checkout. Include it in the same evaluation pass before
closing the tracker so its requested client feature is not missed.

Suggested follow-up issue candidates
------------------------------------

These are candidates to split into focused issues after maintainer review:

- DynamoDB: evaluate batched ``get_many``/``set_many``/``delete_many``.
- DynamoDB: evaluate atomic counters via ``UpdateItem``.
- Memcached: evaluate atomic ``incr``/``decr`` and ``touch``.
- MongoDB: evaluate atomic counters via ``$inc``.
- Redis/Valkey: evaluate exposing ``ttl``/``touch``/``getdel``/``getex`` or
  richer ``set`` options through a deliberate API.
- Redis/Valkey: evaluate ``SCAN``-based prefixed clear for large keyspaces.
- Valkey: evaluate Sentinel/Cluster parity with Redis backends.
- UWSGI: evaluate whether bulk/atomic operations are possible with the uWSGI
  cache API.

Small API examples
------------------

The snippets below show the common CacheLib operations. They are illustrative
and require the relevant service/client library to be available.

Redis
~~~~~

.. code-block:: python

    from cachelib import RedisCache

    cache = RedisCache(host="127.0.0.1", port=6379, default_timeout=60)
    cache.set("greeting", "hello")
    cache.get("greeting")          # "hello"
    cache.get_many("greeting", "missing")
    cache.set_many({"a": 1, "b": 2}, timeout=30)
    cache.delete("greeting")

Memcached
~~~~~~~~~

.. code-block:: python

    from cachelib import MemcachedCache

    cache = MemcachedCache(["127.0.0.1:11211"], default_timeout=60)
    cache.set("greeting", "hello")
    cache.get("greeting")          # "hello"
    cache.get_many("greeting", "missing")
    cache.set_many({"a": 1, "b": 2}, timeout=30)
    cache.delete("greeting")

MongoDB
~~~~~~~

.. code-block:: python

    from cachelib import MongoDbCache

    cache = MongoDbCache("mongodb://127.0.0.1:27017", db="app", default_timeout=60)
    cache.set("greeting", "hello")
    cache.get("greeting")          # "hello"
    cache.get_many("greeting", "missing")
    cache.set_many({"a": 1, "b": 2}, timeout=30)
    cache.delete("greeting")

DynamoDB
~~~~~~~~

.. code-block:: python

    from cachelib import DynamoDbCache

    cache = DynamoDbCache(table_name="app-cache", default_timeout=60)
    cache.set("greeting", "hello")
    cache.get("greeting")          # "hello"
    cache.get_many("greeting", "missing")  # fallback loop
    cache.set_many({"a": 1, "b": 2}, timeout=30)  # fallback loop
    cache.delete("greeting")

Valkey
~~~~~~

.. code-block:: python

    from cachelib import ValkeyCache

    cache = ValkeyCache(host="127.0.0.1", port=6379, default_timeout=60)
    cache.set("greeting", "hello")
    cache.get("greeting")          # "hello"
    cache.get_many("greeting", "missing")
    cache.set_many({"a": 1, "b": 2}, timeout=30)
    cache.delete("greeting")

uWSGI
~~~~~

.. code-block:: python

    from cachelib import UWSGICache

    cache = UWSGICache(default_timeout=60, cache="mycache")
    cache.set("greeting", "hello")
    cache.get("greeting")          # "hello"
    cache.delete("greeting")

SimpleCache / FileSystemCache
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. code-block:: python

    from cachelib import FileSystemCache, SimpleCache

    simple = SimpleCache(threshold=100, default_timeout=60)
    simple.set("a", 1)
    simple.inc("a")
    simple.get("a")  # 2

    fs = FileSystemCache(cache_dir="/tmp/cache", threshold=100, default_timeout=60)
    fs.set("greeting", "hello")
    fs.get("greeting")

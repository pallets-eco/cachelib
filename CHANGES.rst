Version 0.17.3
--------------

Unreleased

- Add native MongoDB TTL expiration to improve cache performance. :issue:`547`
- Handle serialization errors instead of silently failing. :issue:`554`


Version 0.17.2
--------------

Released 2026-11-10

- Add ``SASLMemcachedCache`` and ``SpreadSASLMemcachedCache`` backends from
  flask-caching.


Version 0.17.1
--------------

Released 2026-11-10

- Add backends from flask-caching to prepare for deprecation of flask-caching
  backends and rely on cachelib backends that includes introducing new backends
  in cachelib like ``GoogleCloudStorageCache``, ``RedisSentinelCache``, and
  ``RedisClusterCache`` and ``unlink`` function in Redis and Valkey backends.


Version 0.17.0
--------------

Released 2026-08-24

- Timeout now also accepts a ``datetime.timedelta`` in addition to int. :pr:`510`
- Float timeouts are deprecated and now rounded up to whole seconds, so
  backends with integer-second APIs (e.g. memcached) no longer fail with
  a confusing ``TypeError``. Passing a float will raise a ``TypeError``
  in a future release; timeouts of any other unsupported type raise
  ``TypeError`` immediately. :pr:`510`
- Add ``memcache_client_lib`` parameter to ``MemcachedCache`` to select which
  memcache client library to use (``pylibmc``, ``google``, ``memcache``, or
  ``libmc``). When not set, the library is auto-detected as before.  :pr:`511`


Version 0.16.1
---------------

Released 2026-08-21

- Add ``check_connection`` parameter to allow users to control whether
  the constructor will attempt to ping the client on init. :pr:`508`


Version 0.16.0
---------------

Released 2026-08-20

- Change ``FileSystemCache`` default hash method to ``hashlib.sha256``
  because ``hashlib.md5`` is not available in FIPs builds. :issue:`500`
- Ping backends servers on init to ensure they are reachable. :pr:`503`
- Fix ``Memcached`` with ``python-memcached`` client returned None
  instead of True when ``flush_all`` was successful. :pr:`504`
- Add ``ignore_delete_many_errors`` parameter to all cache backends to allow
  users to control whether ``delete_many()`` raises a ``RuntimeError`` if any key fails to delete. :pr:`505`


Version 0.15.4
---------------

Released 2026-08-08

- Fix dumps in ``RedisCache`` to not use pickle for integers,
  so they remain compatible with the native ``INCRBY``/ ``DECRBY``
  operations used by :meth:`inc`/:meth:`dec`. :pr:`497`


Version 0.15.3
---------------

Released 2026-08-08

- Fix ``MemcachedCache`` ``inc`` and ``dec`` methods double normalizing keys. :pr:`495`


Version 0.15.2
---------------

Released 2026-08-07

- Fix ``libmc`` in ``MemcachedCache`` no reserve nor blocking. :pr:`493`


Version 0.15.1
---------------

Released 2026-08-07

- Add ``JSONSerializer`` serializer and use the same base class for DynamoDB serialization. :pr:`490`
- Fix ``MemcachedCache`` ``libmc`` client not being created correctly :pr:`491`


Version 0.15.0
--------------

Released 2026-07-31

- Make ``SimpleCache`` thread-safe using a ``threading.RLock``. :issue:`446`
- Make ``pylibmc`` and ``libmc`` clients thread-safe by using ``ClientPool``. :pr:`287`
- Drop support for Python 3.8, 3.9 and 3.10. :issue:`477`
- Add support for optional dependencies in ``pyproject.toml`` to allow users to
  install the dependencies for specific cache backends as needed. :pr:`459`


Version 0.14.0
--------------

Released 2026-05-09

- Improve typing and refresh project to use ``pyproject`` and pallets workflows :pr:`420`
- Replace deprecated ``datetime.utcnow()`` with ``datetime.now()`` :pr:`421`
- Fix ``FileSystemCache`` permission errors on Network Attached Storage (NAS) when trying
  to perform operations on files that are open in other processes :pr:`424`
- Fix ``delete_many()`` in ``RedisCache`` and ``MemcachedCache`` incorrectly reporting
  failed deletions due to comparing normalized keys against non-normalized keys :pr:`443`
- Fix serializer returning an unbound variable error instead of ``None`` when a
  ``pickle`` error is raised during serialization :pr:`448`
- Fix ``add()`` in ``SimpleCache`` treating expired keys as still valid, preventing them
  from being overwritten until explicitly deleted :pr:`449`
- Add ``valkey`` backend :pr:`441`


Version 0.13.0
--------------

Released 2024-04-13

- default :func:`~hashlib.md5` may not be available in FIPS builds. We
  now do not access it at import time on ``FileSystemCache`` so developers
  have time to change the default.
  :func:`~hashlib.md5` will be lazy loaded when a new default is not provided


Version 0.12.0
--------------

Released 2024-02-11

- ``RedisCache`` now supports callables as keys
- Added ``MongoDB`` as a cache backend


Version 0.11.0
--------------

Released 2024-02-10

- Drop python 3.7 support
- Add python 3.11 support


Version 0.10.2
--------------

Released 2023-01-31

- Fix broken release


Version 0.10.1
--------------

Released 2023-01-22

- Fix logging pollution due to ``DynamoDB`` logging handler


Version 0.10.0
--------------

Released 2023-01-22

- Improve error message when ``FileSystemCache`` methods are called with non-string keys. :pr:`170`
- Added ``DynamoDb`` as a cache backend :pr:`209`

Version 0.9.0
-------------

Released 2022-06-26

- Add separate internal read/write clients to ``RedisCache`` to improve compatibility with flask-caching. :pr:`159`
- Fix bug where cache entries would expire immediately when ``RedisCache.add``
  was called without timeout. :pr:`157`
- Improve ``FileSystemCache.set`` compatibility with Windows systems. :pr:`158`


Version 0.8.0
-------------

Released 2022-06-13

- Remove deprecated ``RedisCache.load_object`` and ``RedisCache.dump_object``. :pr:`147`


Version 0.7.0
-------------

Released 2022-05-14

- ``FileSystemCache`` now stores universal expiration timestamps using python's ``struct`` module. :pr:`126`
- Drop support for Python 3.6. :pr:`134`


Version 0.6.0
-------------

Released  2022-01-18

- A custom ``hash_method`` may now be provided to ``FileSystemCache`` for
  hashing keys. :pr:`107`

- Fix ``PermissionError`` issue with ``FileSystemCache`` on Windows. :pr:`111`


Version 0.5.0
-------------

Released 2021-12-31

-   Cache types now have configurable serializers. :pr:`63`


Version 0.4.1
-------------

Released 2021-10-04

-   Fix break in ``RedisCache`` when a host object was passed
    in ``RedisCache.host`` instead of a string. :pr:`82`


Version 0.4.0
-------------

Released 2021-10-03

-   All cache types now implement ``BaseCache`` interface both
    in behavior and method return types. Thus, code written
    for one cache type should work with any other cache type. :pr:`71`
-   Add type information for static typing tools. :pr:`48`
-   ``FileNotFound`` exceptions will not be logged anymore
    in ``FileSystemCache`` methods in order to avoid polluting
    application log files. :pr:`69`


Version 0.3.0
-------------

Released 2021-08-12

-   Optimize ``FileSystemCache`` pruning. :pr:`52`
-   Fix a bug in ``FileSystemCache`` where entries would not be removed
    when the total was over the threshold, and the entry count would be
    lost. :pr:`52`
-   ``FileSystemCache`` logs system-related exceptions. :pr:`51`
-   Removal of expired entries in ``FileSystemCache`` is only triggered
    if the number of entries is over the ``threshold`` when calling
    ``set``. ``get`` ``has`` still return ``None`` and ``False``
    respectively for expired entries, but will not remove the files. All
    removals happen at pruning time or explicitly with ``clear`` and
    ``delete``. :pr:`53`


Version 0.2.0
-------------

Released 2021-06-25

-   Support for Python 2 has been dropped. Only Python 3.6 and above are
    supported.
-   Fix ``FileSystemCache.set`` incorrectly considering value overrides
    on existing keys as new cache entries. :issue:`18`
-   ``SimpleCache`` and ``FileSystemCache`` first remove expired
    entries, followed by older entries, when cleaning up. :pr:`26`
-   Fix problem where file count was not being updated in
    ``FileSystemCache.get`` and ``FileSystemCache.has`` after removals.
    :issue:`20`
-   When attempting to access non-existent entries with ``Memcached``,
    these will now be initialized with a given value ``delta``.
    :pr:`31`


Version 0.1.1
-------------

Released 2020-06-20

-   Fix ``FileSystemCache`` on Windows.

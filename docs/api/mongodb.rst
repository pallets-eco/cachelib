MongoDb Backend
===============

.. automodule:: cachelib.mongodb
   :members:
   :undoc-members:
   :show-inheritance:

.. _mongodb-ttl:

MongoDB TTL cleanup
-------------------

By default, the backend removes expired documents synchronously during
cache operations. To let MongoDB clean them up in the background, use a
dedicated cache collection and enable TTL when constructing the cache.

.. code-block:: python

    from cachelib import MongoDbCache

    cache = MongoDbCache(
        client=client, db="myapp", collection="cache", use_ttl=True
    )

MongoDB may delete expired documents some time after their deadline.
Reads treat an entry as missing as soon as it expires, and ``add`` can
reclaim it immediately. Setting ``timeout=0`` removes any previous deadline.
Explicit deletes still take effect immediately. In TTL mode, ``clear``
deletes all documents in the collection and preserves its indexes.

The backend creates missing single-field indexes on ``id`` (unique) and
``expiration`` (``expireAfterSeconds=0``). If the application cannot create
indexes, provision them before enabling TTL. Indexes apply to the entire
collection, including other key prefixes. Use the same configuration for
all clients, since clearing the cache in default mode drops the collection.

Existing documents need no format changes. If a regular expiration index
already exists, convert it before enabling TTL. For example, on MongoDB
5.1 or later, run the following in the database containing the cache,
using your collection and index names.

.. code-block:: javascript

    db.runCommand({
        collMod: "cache",
        index: {name: "expiration_1", expireAfterSeconds: 0}
    })

Review expired data before conversion, since it becomes eligible for
deletion immediately. Disabling ``use_ttl`` restores synchronous cleanup
but does not remove the index. See the
`MongoDB TTL index documentation <https://www.mongodb.com/docs/manual/core/index-ttl/>`_
for migration details.

Tutorial: Cache a Slow Function with Redis
==========================================

In this tutorial you will build a small script that looks up a weather
report. The lookup is slow, so you will store its result in Redis with
:class:`.RedisCache` and let later calls read it from the cache instead of
doing the work again.

You will start from an empty folder and finish with a working script. Every
step shows the output you should see, so you can check your work as you go.

This tutorial assumes you know how to run a Python script. It does not
assume any earlier experience with CacheLib or Redis.


Before You Start
----------------

You need:

* Python 3.11 or newer.
* A Redis server you can reach on ``localhost`` port ``6379``.
* Docker, if you do not already have Redis installed.

Start a Redis server in a terminal and leave it running:

.. code-block:: console

   $ docker run --name cachelib-tutorial -p 6379:6379 -d redis
   ...

If you already run Redis on that port, use it and skip this command.


Create the Project
------------------

Make a folder for the tutorial, create a virtual environment inside it, and
install CacheLib with the ``redis`` extra so the Redis client comes with it:

.. code-block:: console

   $ mkdir cache-tutorial
   $ cd cache-tutorial
   $ python3 -m venv .venv
   $ . .venv/bin/activate
   $ pip install "cachelib[redis]"

On Windows, activate the environment with ``.venv\Scripts\activate``
instead.


Write the Slow Lookup
---------------------

Create a file named ``report.py`` with a function that returns a weather
report. There is no real weather service here, so ``time.sleep`` stands in
for a slow network call:

.. code-block:: python

   import time


   def fetch_report(city):
       time.sleep(2)  # stands in for a slow network call
       return {"city": city, "temp_c": 21, "sky": "clear"}


   if __name__ == "__main__":
       print(fetch_report("Berlin"))
       print(fetch_report("Berlin"))

Run it:

.. code-block:: console

   $ python report.py
   {'city': 'Berlin', 'temp_c': 21, 'sky': 'clear'}
   {'city': 'Berlin', 'temp_c': 21, 'sky': 'clear'}

Both lines take about two seconds, so the script needs about four seconds.
The second call repeats work that the first call already did. That is the
part you are about to remove.


Add the Cache
-------------

Create the cache next to the function. ``key_prefix`` keeps every key this
script writes under ``tutorial:``, so it will not touch other data in your
Redis server:

.. code-block:: python

   from cachelib import RedisCache

   cache = RedisCache(key_prefix="tutorial:", default_timeout=300)

Now replace the ``if __name__ == "__main__":`` block with a helper that asks
the cache first and only calls ``fetch_report`` when the cache has nothing:

.. code-block:: python

   def get_report(city):
       key = f"report:{city.lower()}"
       report = cache.get(key)
       if report is None:
           report = fetch_report(city)
           cache.set(key, report)
       return report


   if __name__ == "__main__":
       print(get_report("Berlin"))
       print(get_report("Berlin"))

Run the script again:

.. code-block:: console

   $ python report.py
   {'city': 'Berlin', 'temp_c': 21, 'sky': 'clear'}
   {'city': 'Berlin', 'temp_c': 21, 'sky': 'clear'}

The output is the same, but the script now finishes in about two seconds.
The first call stores the report, and the second call reads it back.

``cache.get`` returns ``None`` for a key that is not in the cache, which is
how the helper knows the work still has to be done. ``cache.set`` stores the
value under the key, and CacheLib turns the dictionary into bytes for you.


Watch a Value Expire
--------------------

Entries do not stay forever. ``default_timeout=300`` gives every key five
minutes. Pass ``timeout`` to ``set`` to choose a shorter life for one key.

Add this function to ``report.py``:

.. code-block:: python

   def show_expiry():
       cache.set("short", "still here", timeout=1)
       print(cache.get("short"))
       time.sleep(2)
       print(cache.get("short"))

Call it from the ``if __name__ == "__main__":`` block, after the two
``get_report`` calls:

.. code-block:: python

       show_expiry()

Run the script:

.. code-block:: console

   $ python report.py
   {'city': 'Berlin', 'temp_c': 21, 'sky': 'clear'}
   {'city': 'Berlin', 'temp_c': 21, 'sky': 'clear'}
   still here
   None

The value is there before the pause and gone after it. Redis removed it, and
``cache.get`` returns ``None`` again, so the next call would fetch a fresh
report.


Store and Read Several Keys
---------------------------

One city at a time is slow when you need many. ``set_many`` writes a whole
mapping, and ``get_dict`` reads several keys into a dictionary.

Add this function:

.. code-block:: python

   def show_many():
       cache.set_many(
           {
               "report:paris": {"city": "Paris", "temp_c": 18},
               "report:oslo": {"city": "Oslo", "temp_c": 4},
           }
       )
       reports = cache.get_dict("report:paris", "report:oslo", "report:lima")
       for key, report in reports.items():
           print(key, report)

Call ``show_many()`` from the ``if __name__ == "__main__":`` block and run
the script. The last three lines are:

.. code-block:: console

   report:paris {'city': 'Paris', 'temp_c': 18}
   report:oslo {'city': 'Oslo', 'temp_c': 4}
   report:lima None

``get_dict`` gives you an entry for every key you asked for, including the
ones that were never stored. ``report:lima`` is ``None`` because nothing
wrote it.


Remove Entries
--------------

Delete a single key with ``delete`` when you know a value is out of date:

.. code-block:: python

   def show_delete():
       print(cache.delete("report:paris"))
       print(cache.get("report:paris"))

Call ``show_delete()`` and run the script. The new lines are:

.. code-block:: console

   True
   None

``delete`` returns ``True`` when a key was removed. The report is gone, so
the next ``get_report("Paris")`` would fetch it again.

To empty everything this script stored, use ``cache.clear()``. Because you
set ``key_prefix``, it only removes keys that start with ``tutorial:``.
Without a prefix it would empty the whole Redis database, so keep the prefix
while you learn.


The Finished Script
-------------------

Here is the complete ``report.py``:

.. code-block:: python

   import time

   from cachelib import RedisCache

   cache = RedisCache(key_prefix="tutorial:", default_timeout=300)


   def fetch_report(city):
       time.sleep(2)  # stands in for a slow network call
       return {"city": city, "temp_c": 21, "sky": "clear"}


   def get_report(city):
       key = f"report:{city.lower()}"
       report = cache.get(key)
       if report is None:
           report = fetch_report(city)
           cache.set(key, report)
       return report


   def show_expiry():
       cache.set("short", "still here", timeout=1)
       print(cache.get("short"))
       time.sleep(2)
       print(cache.get("short"))


   def show_many():
       cache.set_many(
           {
               "report:paris": {"city": "Paris", "temp_c": 18},
               "report:oslo": {"city": "Oslo", "temp_c": 4},
           }
       )
       reports = cache.get_dict("report:paris", "report:oslo", "report:lima")
       for key, report in reports.items():
           print(key, report)


   def show_delete():
       print(cache.delete("report:paris"))
       print(cache.get("report:paris"))


   if __name__ == "__main__":
       print(get_report("Berlin"))
       print(get_report("Berlin"))
       show_expiry()
       show_many()
       show_delete()

Stop the Redis container when you are done:

.. code-block:: console

   $ docker rm -f cachelib-tutorial


What You Did
------------

You cached the result of a slow function, read it back instead of repeating
the work, gave one entry a shorter life, wrote and read several keys at once,
and removed entries you no longer needed.

The same methods work on every CacheLib backend. Swapping
:class:`.RedisCache` for :class:`.SimpleCache` keeps the script working
without a Redis server, which is useful for tests.

Read :doc:`/quickstart` for a shorter overview, and the API reference for the
full list of methods and arguments.

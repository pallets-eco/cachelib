Tutorial: Cache a Slow Function with DynamoDB
=============================================

In this tutorial you will build a small script that looks up a weather
report. The lookup is slow, so you will store its result in a DynamoDB table
with :class:`.DynamoDbCache` and let later calls read it from the cache
instead of doing the work again.

You will start from an empty folder and finish with a working script. Every
step shows the output you should see, so you can check your work as you go.

You do not need an Amazon account. The tutorial runs against DynamoDB Local,
which is a copy of the service that runs on your own machine.


Before You Start
----------------

You need:

* Python 3.11 or newer.
* Docker, to run DynamoDB Local.

Start the local server in a terminal and leave it running:

.. code-block:: console

   $ docker run --name cachelib-tutorial -p 8000:8000 -d amazon/dynamodb-local
   ...

Leave that terminal running. If the server is not reachable, the script you
write below fails with a connection error the first time you run it. Pass
``check_connection=True`` to :class:`.DynamoDbCache` if you would rather find
out when the cache is created.


Create the Project
------------------

Make a folder for the tutorial, create a virtual environment inside it, and
install CacheLib with the ``dynamodb`` extra so ``boto3`` comes with it:

.. code-block:: console

   $ mkdir cache-tutorial
   $ cd cache-tutorial
   $ python3 -m venv .venv
   $ . .venv/bin/activate
   $ pip install "cachelib[dynamodb]"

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

Both calls take about two seconds, so the script needs about four seconds.
The second call repeats work that the first call already did. That is the
part you are about to remove.


Add the Cache
-------------

Create the cache next to the function:

.. code-block:: python

   from cachelib import DynamoDbCache

   cache = DynamoDbCache(
       table_name="cache-tutorial",
       key_prefix="tutorial:",
       default_timeout=300,
       endpoint_url="http://localhost:8000",
       region_name="us-east-1",
       aws_access_key_id="local",
       aws_secret_access_key="local",
   )

The last four arguments are passed straight to ``boto3``. They point the
client at your local server instead of the real service. DynamoDB Local
accepts any credentials, but it still requires some, so the two ``local``
values are placeholders rather than secrets.

``key_prefix`` keeps every key this script writes under ``tutorial:``, so it
will not collide with other data in the table.

The first run creates the table for you. CacheLib notices that
``cache-tutorial`` does not exist, creates it, and turns on time to live for
the attribute that holds the expiration time. That takes a few seconds, so
the first run is slower than later ones.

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

The output is the same, but the second line appears immediately. The first
call stores the report as an item in the table, and the second call reads it
back.

``cache.get`` returns ``None`` for a key that is not in the cache, which is
how the helper knows the work still has to be done. ``cache.set`` stores the
value, and CacheLib serializes the dictionary into an attribute for you.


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

The value is there before the pause and gone after it. Each item carries the
time it should expire, and ``get`` compares that with the current time, so
an expired item reads as ``None`` straight away.

The item itself is still in the table. On the real service, time to live
deletes expired items in the background, usually within a couple of days.
DynamoDB Local accepts the time to live setting but does not run that
cleanup, which is why the tutorial relies on ``get`` rather than on the row
disappearing.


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
ones that were never stored, and the keys come back without the prefix.
``report:lima`` is ``None`` because nothing wrote it.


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

The report is gone, so the next ``get_report("Paris")`` would fetch it again.
``delete`` returns ``True`` when the request succeeded. Deleting a key that
was never stored also succeeds and returns ``True``, so the return value
tells you the call worked, not that an item was there.

To empty the table, use ``cache.clear()``. Unlike some other backends, this
removes every item in the table, not only the ones that start with your
``key_prefix``. Keep that in mind before you point the cache at a table that
holds anything else.


The Finished Script
-------------------

Here is the complete ``report.py``:

.. code-block:: python

   import time

   from cachelib import DynamoDbCache

   cache = DynamoDbCache(
       table_name="cache-tutorial",
       key_prefix="tutorial:",
       default_timeout=300,
       endpoint_url="http://localhost:8000",
       region_name="us-east-1",
       aws_access_key_id="local",
       aws_secret_access_key="local",
   )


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

Stop the local server when you are done:

.. code-block:: console

   $ docker rm -f cachelib-tutorial


What You Did
------------

You cached the result of a slow function in a DynamoDB table, read it back
instead of repeating the work, gave one entry a shorter life, wrote and read
several keys at once, and removed entries you no longer needed.

One limit is worth remembering: a DynamoDB item cannot be larger than
400 KB, and the key and the expiration time count towards that. Cache large
values somewhere else and keep the cache for small results.

The same methods work on every CacheLib backend. Swapping
:class:`.DynamoDbCache` for :class:`.SimpleCache` keeps the script working
without a server, which is useful for tests.

Read :doc:`/quickstart` for a shorter overview, and the API reference for the
full list of methods and arguments.

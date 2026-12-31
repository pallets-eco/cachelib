import pickle
from datetime import timedelta

import pytest
from conftest import TestData
from conftest import under_uwsgi


class Unserializable:
    """Fails to serialize with pickle, JSON and the repr based serializers"""

    def __reduce__(self):
        raise pickle.PicklingError("cannot pickle this")

    def __repr__(self):
        raise pickle.PicklingError("cannot repr this")


class CommonTests(TestData):
    """A base set of tests to be run for all cache types"""

    def test_set_get(self):
        cache = self.cache_factory()
        for k, v in self.sample_pairs.items():
            assert cache.set(k, v)
            assert cache.get(k) == self.expected_value(cache, v)

    def test_set_get_many(self):
        cache = self.cache_factory()
        result = cache.set_many(self.sample_pairs)
        assert result == list(self.sample_pairs.keys())
        values = cache.get_many(*self.sample_pairs)
        assert values == [
            self.expected_value(cache, v) for v in self.sample_pairs.values()
        ]

    def test_get_dict(self):
        cache = self.cache_factory()
        cache.set_many(self.sample_pairs)
        d = cache.get_dict(*self.sample_pairs)
        assert d == {
            k: self.expected_value(cache, v) for k, v in self.sample_pairs.items()
        }

    def test_delete(self):
        cache = self.cache_factory()
        for k, v in self.sample_pairs.items():
            cache.set(k, v)
            assert cache.delete(k)
            assert not cache.get(k)

    def test_delete_many(self):
        cache = self.cache_factory()
        cache.set_many(self.sample_pairs)
        result = cache.delete_many(*self.sample_pairs)
        assert result == list(self.sample_pairs.keys())
        assert not any(cache.get_many(*self.sample_pairs))

    def test_delete_many_ignore_errors(self):
        cache = self.cache_factory()
        cache.set("bacon", "spam")
        cache.delete_many("eggs", "bacon")
        assert cache.get("bacon") is None

    def test_delete_many_raise_errors_nonexistent_key(self):
        cache = self.cache_factory(ignore_delete_many_errors=False)
        cache.set("bacon", "spam")
        # nonexistent keys are considered deleted and must not raise
        result = cache.delete_many("eggs", "bacon")
        assert result == ["eggs", "bacon"]
        assert cache.get("bacon") is None

    def test_add(self):
        cache = self.cache_factory()
        cache.set_many(self.sample_pairs)
        for k in self.sample_pairs:
            assert not cache.add(k, "updated")
        assert cache.get_many(*self.sample_pairs) == [
            self.expected_value(cache, v) for v in self.sample_pairs.values()
        ]
        for k, v in self.sample_pairs.items():
            assert cache.add(f"{k}-new", v)
            assert cache.get(f"{k}-new") == self.expected_value(cache, v)

    def test_inc_dec(self):
        cache = self.cache_factory()
        for n in self.sample_numbers:
            assert not cache.get(f"{n}-key-inc")
            assert cache.inc(f"{n}-key-inc", n) == n
            assert cache.get(f"{n}-key-inc") == n
            assert cache.dec(f"{n}-key-dec", n) == -n
            assert cache.get(f"{n}-key-dec") == -n
            assert cache.dec(f"{n}-key-inc", 5) == n - 5

    def test_inc_dec_after_set(self):
        cache = self.cache_factory()
        assert cache.set("count", 10)
        assert cache.inc("count", 5) == 15
        assert cache.dec("count", 3) == 12
        assert cache.get("count") == 12

    def test_bool_roundtrip(self):
        cache = self.cache_factory()
        assert cache.set("true-key", True)
        assert cache.get("true-key") is True
        assert cache.set("false-key", False)
        assert cache.get("false-key") is False

    def test_expiration(self):
        if under_uwsgi():
            pytest.skip(
                "uwsgi uses a separate sweeper thread to clean"
                " expired cache entries, thus the testing"
                " of such feature must be handled differently"
                " from other cache types."
            )
        cache = self.cache_factory()
        for k, v in self.sample_pairs.items():
            cache.set(f"{k}-t0", v, timeout=0)
            cache.set(f"{k}-t1", v, timeout=1)
            # timedeltas are equivalent to the same amount of seconds
            cache.set(f"{k}-td0", v, timeout=timedelta())
            cache.set(f"{k}-td1", v, timeout=timedelta(seconds=1))
        self.advance_time(4)
        for k, v in self.sample_pairs.items():
            expected = self.expected_value(cache, v)
            assert cache.get(f"{k}-t0") == expected
            assert not cache.get(f"{k}-t1")
            assert cache.get(f"{k}-td0") == expected
            assert not cache.get(f"{k}-td1")

    def test_set_without_timeout_replaces_previous_timeout(self):
        cache = self.cache_factory()
        cache.set("bacon", "eggs", timeout=2)
        cache.set("bacon", "spam", timeout=0)
        self.advance_time(4)
        assert cache.get("bacon") == "spam"

    def test_set_many_without_timeout_replaces_previous_timeout(self):
        cache = self.cache_factory()
        cache.set_many({"bacon": "eggs"}, timeout=2)
        cache.set_many({"bacon": "spam"}, timeout=0)
        self.advance_time(4)
        assert cache.get("bacon") == "spam"

    def test_set_many_overwrites_existing_keys(self):
        cache = self.cache_factory()
        assert cache.set("bacon", "eggs")
        result = cache.set_many({"bacon": "spam", "sausage": "beans"})
        assert result == ["bacon", "sausage"]
        assert cache.get_many("bacon", "sausage") == ["spam", "beans"]

    def test_set_many_accepts_empty_mapping(self):
        cache = self.cache_factory()
        assert cache.set_many({}) == []

    def test_add_does_not_overwrite_none_value(self):
        cache = self.cache_factory()
        assert cache.set("nothing", None)
        assert not cache.add("nothing", "something")
        assert cache.get("nothing") is None

    # Backends either report an unserializable value as not stored or raise the
    # serialization error. Both are fine, claiming that it was stored is not.

    def test_set_unserializable_value_is_not_reported_as_stored(self):
        cache = self.cache_factory()
        assert cache.set("bacon", "eggs")
        try:
            stored = cache.set("bacon", Unserializable())
        except pickle.PickleError:
            stored = False
        assert not stored
        # the previous value must not be lost
        assert cache.get("bacon") == "eggs"

    def test_add_unserializable_value_is_not_reported_as_stored(self):
        cache = self.cache_factory()
        try:
            added = cache.add("bacon", Unserializable())
        except pickle.PickleError:
            added = False
        assert not added
        assert not cache.has("bacon")
        # the key must still be free
        assert cache.add("bacon", "eggs")
        assert cache.get("bacon") == "eggs"

    def test_set_many_leaves_out_unserializable_values(self):
        cache = self.cache_factory()
        try:
            stored = cache.set_many({"bacon": "eggs", "sausage": Unserializable()})
        except pickle.PickleError:
            pass
        else:
            assert stored == ["bacon"]
            assert cache.get("bacon") == "eggs"
        assert not cache.has("sausage")

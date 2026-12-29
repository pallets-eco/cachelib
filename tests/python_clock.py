import time

import pytest
import time_machine
from conftest import TestData


class PythonClockTests(TestData):
    """Moves the clock instead of sleeping. Only for backends where cachelib
    checks the expiry using Python's clock. Servers such as Redis or Memcached
    expire keys using their own clock, which can't be moved from here.
    """

    @pytest.fixture(autouse=True)
    def _movable_clock(self):
        with time_machine.travel(time.time(), tick=True) as traveller:
            self._traveller = traveller
            yield

    def advance_time(self, seconds):
        self._traveller.shift(seconds)

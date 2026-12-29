import os
import subprocess
import sys
import warnings
from pathlib import Path
from time import sleep

import pytest
from xprocess import ProcessStarter


def under_uwsgi():
    try:
        import uwsgi  # noqa: F401
    except ImportError:
        return False
    else:
        return True


@pytest.hookimpl()
def pytest_configure(config):
    # macOS keeps the SASL client plugins outside libsasl2's default search
    # path, and pylibmc loads them when it's imported, so set it before that
    if sys.platform == "darwin":
        os.environ.setdefault("SASL_PATH", "/usr/lib/sasl2")


@pytest.hookimpl()
def pytest_sessionfinish(session, exitstatus):
    if under_uwsgi():
        try:
            script_path = Path(os.environ["TMPDIR"], "return_pytest_exit_code.py")
        except KeyError:
            warnings.warn(
                "Pytest could not find tox 'TMPDIR' in the environment,"
                " make sure the variable is set in the project tox"
                " config if you are running under tox.",
                stacklevel=2,
            )
        else:
            with open(script_path, mode="w") as f:
                f.write(f"import sys; sys.exit({exitstatus})")


@pytest.fixture(scope="class")
def redis_server(xprocess):
    package_name = "redis"
    pytest.importorskip(
        modname=package_name, reason=f"could not find python package {package_name}"
    )

    if os.environ.get("CI", "false") == "true":
        yield
        return

    class Starter(ProcessStarter):
        pattern = "[Rr]eady to accept connections"
        args = ["redis-server", "--port 6360"]

        def startup_check(self):
            out = subprocess.run(
                ["redis-cli", "-p", "6360", "ping"], stdout=subprocess.PIPE
            )
            return out.stdout == b"PONG\n"

    xprocess.ensure(package_name, Starter)
    yield
    xprocess.getinfo(package_name).terminate()


@pytest.fixture(scope="class")
def memcached_server(xprocess):
    package_name = "pylibmc"
    pytest.importorskip(
        modname=package_name, reason=f"could not find python package {package_name}"
    )

    if os.environ.get("CI", "false") == "true":
        yield
        return

    class Starter(ProcessStarter):
        pattern = "server listening"
        args = ["memcached", "-vv", "-p", "11212"]

        def startup_check(self):
            out = subprocess.run(["memcached", "-p", "11212"], stderr=subprocess.PIPE)
            return b"Address already" in out.stderr

    xprocess.ensure(package_name, Starter)
    yield
    xprocess.getinfo(package_name).terminate()


@pytest.fixture(scope="class")
def memcached_sasl_server():
    """Uses the SASL enabled memcached started with
    ``docker compose up -d memcached-sasl``.
    """
    package_name = "pylibmc"
    pylibmc = pytest.importorskip(
        modname=package_name, reason=f"could not find python package {package_name}"
    )
    if not pylibmc.support_sasl:
        pytest.skip("pylibmc was built without SASL support")
    yield


@pytest.fixture(scope="class")
def valkey_server(xprocess):
    package_name = "valkey"
    pytest.importorskip(
        modname=package_name, reason=f"could not find python package {package_name}"
    )

    if os.environ.get("CI", "false") == "true":
        yield
        return

    class Starter(ProcessStarter):
        pattern = "[Rr]eady to accept connections"
        args = ["valkey-server", "--port 6370"]

        def startup_check(self):
            out = subprocess.run(
                ["valkey-cli", "-p", "6370", "ping"], stdout=subprocess.PIPE
            )
            return out.stdout == b"PONG\n"

    xprocess.ensure(package_name, Starter)
    yield
    xprocess.getinfo(package_name).terminate()


@pytest.fixture(scope="class")
def gcs_server():
    """Points Google Cloud Storage clients at the emulator started with
    ``docker compose up -d gcs`` and makes sure the test bucket exists.
    """
    package_name = "google.cloud.storage"
    storage = pytest.importorskip(
        modname=package_name, reason=f"could not find python package {package_name}"
    )
    from google.auth.credentials import AnonymousCredentials

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("STORAGE_EMULATOR_HOST", "http://localhost:4443")
        client = storage.Client(credentials=AnonymousCredentials(), project="test")
        bucket = client.bucket("cachelib-test")
        if not bucket.exists():
            bucket.create()
        yield


@pytest.fixture(
    params=[None, "test-key-prefix:"], ids=["no_key_prefix", "with_key_prefix"]
)
def key_prefix(request):
    """Runs dependent tests once without a key_prefix and once with one set,
    so backends that support key_prefix are exercised in both configurations.
    """
    return request.param


class TestData:
    """This class centralizes all data samples used in tests"""

    def expected_value(self, cache, value):
        """The value ``cache`` is expected to return after storing ``value``.
        Override for backends whose serializer can't round-trip every sample
        exactly, such as JSON turning integer dict keys into strings.
        """
        return value

    def advance_time(self, seconds):
        """Let ``seconds`` pass. Backends that check the expiry using Python's
        clock use ``PythonClockTests`` to do this without waiting.
        """
        sleep(seconds)

    sample_numbers = [0, 10, 1024000, 9, 5000000000000, 99, 738, 2000000]
    sample_pairs = {
        "128": False,
        "beef": True,
        "crevettes": {},
        "1024": "spam",
        "bacon": "eggs",
        "sausage": 2048,
        "3072": [],
        "brandy": [{}, "fried eggs"],
        "lobster": ["baked beans", [512]],
        "4096": {"sauce": [], 256: "truffle"},
    }

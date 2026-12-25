import io
from unittest.mock import patch

import pytest
import urllib3.exceptions

from src.testit_cli.adapters_api.exceptions import ApiException
from src.testit_cli.http_retry import RetryingApiClientMixin, is_transient, rewind_files, with_http_retries
from src.testit_cli.v2_client import V2ApiError


class _Cause(Exception):
    pass


def test_retries_network_errors_then_succeeds():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        if calls["n"] < 15:
            if calls["n"] % 3 == 1:
                raise urllib3.exceptions.ProtocolError("Connection reset")
            if calls["n"] % 3 == 2:
                raise TimeoutError("Read timed out")
            raise ConnectionError("Error writing to server")
        return "ok"

    with patch("src.testit_cli.http_retry.time.sleep"):
        assert with_http_retries(action, label="probe") == "ok"
    assert calls["n"] == 15


def test_does_not_retry_api_exception():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        raise ApiException(status=400, reason="bad request")

    with pytest.raises(ApiException):
        with_http_retries(action, label="probe")
    assert calls["n"] == 1


def test_does_not_retry_v2_http_error():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        raise V2ApiError(500, "server", "/api/v2/testRuns")

    with pytest.raises(V2ApiError):
        with_http_retries(action, label="probe")
    assert calls["n"] == 1


def test_detects_transient_cause_chain():
    wrapped = _Cause("wrapper")
    wrapped.__cause__ = urllib3.exceptions.ProtocolError("Connection reset")
    assert is_transient(wrapped)
    assert is_transient(TimeoutError("Read timed out"))
    assert is_transient(ConnectionError("Error writing to server"))
    assert not is_transient(ApiException(status=500, reason="server"))


def test_retries_ssl_wrapped_as_api_exception():
    calls = {"n": 0}

    def action():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ApiException(status=0, reason="SSLError\nEOF")
        return "ok"

    with patch("src.testit_cli.http_retry.time.sleep"):
        assert with_http_retries(action, label="probe") == "ok"
    assert calls["n"] == 2


def test_rewind_files_resets_stream():
    stream = io.BytesIO(b"payload")
    stream.read()
    rewind_files({"file": [stream]})
    assert stream.read() == b"payload"


def test_retrying_client_rewinds_upload_on_retry():
    class Parent:
        def __init__(self):
            self.calls = 0
            self.bodies = []

        def call_api(self, resource_path, method, *args, **kwargs):
            self.calls += 1
            body = kwargs["files"]["file"][0].read()
            self.bodies.append(body)
            if self.calls == 1:
                raise urllib3.exceptions.ProtocolError("reset")
            return body

    class Client(RetryingApiClientMixin, Parent):
        pass

    stream = io.BytesIO(b"abc")
    with patch("src.testit_cli.http_retry.time.sleep"):
        result = Client().call_api("/attachments", "POST", files={"file": [stream]})
    assert result == b"abc"

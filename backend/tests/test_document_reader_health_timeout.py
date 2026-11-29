"""Bounded local reader health check on constrained hosting; no provider calls."""
import io
import json
import struct
from types import SimpleNamespace

import pytest

from app.services.documental import local_documents


@pytest.mark.parametrize("overrides, expected", [
    ({}, True),
    ({"kernel_guard": False}, False),
    ({"native_network_denied": False}, False),
    ({"backend_visible": True}, False),
    ({"proc_visible": True}, False),
    ({"secret_environment_present": True}, False),
    ({"version": "0.0.0"}, False),
])
def test_health_wait_allows_slow_reader_but_keeps_isolation_checks(monkeypatch, overrides, expected):
    details = {
        "version": "7.0.0", "kernel_guard": True, "native_network_denied": True,
        "backend_visible": False, "proc_visible": False,
        "secret_environment_present": False,
    }
    details.update(overrides)
    payload = json.dumps({"ok": True, "result": details}).encode()

    class LocalSocket:
        timeout = 0

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def settimeout(self, timeout):
            self.timeout = timeout

        def connect(self, path):
            assert path == "/test-reader.sock"

        def sendall(self, data):
            assert data[4:] == b'{"operation":"health"}'

        def makefile(self, mode):
            assert mode == "rb"
            # Simulate a reader that exceeds the old one-second budget.
            if self.timeout < 2:
                raise TimeoutError()
            assert self.timeout == 12
            return io.BytesIO(struct.pack("!I", len(payload)) + payload)

    from app.core import config
    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(
        kiki_document_parser_socket="/test-reader.sock",
        kiki_document_parser_kernel_required=True,
    ))
    monkeypatch.setattr(local_documents.socket, "socket", lambda *args: LocalSocket())
    assert local_documents.reader_available() is expected


def test_health_socket_unavailable_remains_fail_closed(monkeypatch):
    def unavailable(*args):
        raise TimeoutError()

    monkeypatch.setattr(local_documents.socket, "socket", unavailable)
    assert local_documents.reader_available() is False

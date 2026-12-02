import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Unit tests (parsers, scheduling, contract) must never touch the network."""

    def blocked(*args: object, **kwargs: object) -> None:
        raise RuntimeError("network access is not allowed in unit tests; use a saved fixture")

    monkeypatch.setattr(socket.socket, "connect", blocked)

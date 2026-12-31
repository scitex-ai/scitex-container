"""forward_port: what it refuses, and the relay itself on real sockets."""

from __future__ import annotations

import asyncio
import errno
import os
import socket
import tempfile
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from scitex_container.apptainer import forward_port
from scitex_container.apptainer._forward_port import (
    _serve,
    _started_at,
    is_wider_than_this_machine,
)


@pytest.fixture
def folder() -> Iterator[Path]:
    """A private folder with a short path (a socket address has at most 107 bytes)."""
    with tempfile.TemporaryDirectory(prefix="sctest-") as name:
        yield Path(name)


def _relay_once(path: Path, question: bytes) -> bytes:
    """Ask through the relay as a client would; b"" when it closes the connection."""
    done = threading.Event()
    address: list = []
    ready = threading.Event()

    def on_listening(host: str, port: int) -> None:
        address.extend((host, port))
        ready.set()

    relay = threading.Thread(
        target=lambda: asyncio.run(
            _serve(path, "127.0.0.1", 0, lambda: not done.is_set(), on_listening, 0.05)
        )
    )
    relay.start()
    try:
        ready.wait(10)
        with socket.create_connection(tuple(address), timeout=10) as client:
            answer = b""
            try:
                client.sendall(question)
                client.shutdown(socket.SHUT_WR)
                while part := client.recv(65_536):
                    answer += part
            except OSError as error:
                # Closed before we finished: nothing answered. Anything else, a timeout too, is a failure.
                if not isinstance(error, ConnectionError) and error.errno != errno.ENOTCONN:
                    raise
        return answer
    finally:
        done.set()
        relay.join(10)


def _echo_server(path: Path) -> socket.socket:
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    server.listen()

    def serve() -> None:
        connection, _ = server.accept()
        with connection:
            while part := connection.recv(65_536):
                connection.sendall(part)

    threading.Thread(target=serve, daemon=True).start()
    return server


def test_relative_socket_path_is_refused():
    # Arrange
    path = "server.sock"
    # Act
    refusal = pytest.raises(ValueError, match="full path")
    # Assert
    with refusal:
        forward_port("job-1", path)


def test_too_long_socket_path_is_refused():
    # Arrange
    path = "/" + "x" * 107
    # Act
    refusal = pytest.raises(ValueError, match="longer than 107")
    # Assert
    with refusal:
        forward_port("job-1", path)


def test_folder_open_to_others_is_refused(folder):
    # Arrange
    folder.chmod(0o750)
    # Act
    refusal = pytest.raises(ValueError, match="chmod 700")
    # Assert
    with refusal:
        forward_port("job-1", folder / "server.sock")


def test_folder_of_another_user_is_refused():
    # Arrange
    path = "/server.sock"
    # Act
    refusal = pytest.raises(ValueError, match="another user|open to other users")
    # Assert
    with refusal:
        forward_port("job-1", path)


def test_plain_file_instead_of_a_socket_is_refused(folder):
    # Arrange
    path = folder / "server.sock"
    path.write_text("not a socket")
    # Act
    refusal = pytest.raises(ValueError, match="not a socket")
    # Assert
    with refusal:
        forward_port("job-1", path)


def test_link_to_a_socket_is_refused(folder):
    # Arrange
    server = _echo_server(folder / "real.sock")
    link = folder / "server.sock"
    link.symlink_to("real.sock")
    # Act
    refusal = pytest.raises(ValueError, match="a link is not followed")
    # Assert
    with refusal, server:
        forward_port("job-1", link)


def test_relay_passes_both_directions(folder):
    # Arrange
    server = _echo_server(folder / "server.sock")
    # Act
    with server:
        answer = _relay_once(folder / "server.sock", b"hello")
    # Assert
    assert answer == b"hello"


def test_relay_closes_the_connection_without_a_server(folder):
    # Arrange
    path = folder / "server.sock"
    # Act
    answer = _relay_once(path, b"hello")
    # Assert
    assert answer == b""


def test_relay_looks_again_at_the_folder_for_each_connection(folder):
    # Arrange
    server = _echo_server(folder / "server.sock")
    folder.chmod(0o755)
    # Act
    with server:
        answer = _relay_once(folder / "server.sock", b"hello")
    # Assert
    assert answer == b""


@pytest.mark.parametrize(
    ("host", "wider"),
    [
        ("127.0.0.1", False),
        ("::1", False),
        ("localhost", False),
        ("0.0.0.0", True),
        ("192.0.2.1", True),
        ("example.org", True),
    ],
)
def test_wider_address_is_recognised(host, wider):
    # Arrange
    address = host
    # Act
    answer = is_wider_than_this_machine(address)
    # Assert
    assert answer is wider


def test_running_process_has_a_start_time():
    # Arrange
    pid = os.getpid()
    # Act
    born = _started_at(pid)
    # Assert
    assert born.isdigit()

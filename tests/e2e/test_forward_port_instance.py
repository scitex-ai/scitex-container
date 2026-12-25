"""E2E: forward-port into real network="none" instances (no mocks).

The server inside is a few lines of the host's python3, reached through a
read-only bind of /usr, as in ``test_network_none_instance``.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from .test_network_none_instance import (  # noqa: F401  (image, listener: fixtures)
    Session,
    _call,
    image,
    listener,
    pytestmark,
)

_SERVER = """
import socket
server = socket.socket(socket.AF_UNIX)
server.bind("/door/server.sock")
server.listen()
while True:
    connection, _ = server.accept()
    data = b""
    while part := connection.recv(65_536):
        data += part
    connection.sendall(b"INSIDE:" + data)
    connection.close()
"""


class Forwarded:
    """A sealed instance, a server in it, and the command that forwards to it."""

    def __init__(self, base: Path, image_path: Path):
        # Not under tmp_path: the address of a Unix socket has at most 107 bytes.
        self.folder = Path(tempfile.mkdtemp(prefix="sctest-"))
        self.socket = self.folder / "server.sock"
        mounts = [
            {"host_path": "/usr", "container_path": "/usr", "mode": "ro"},
            {"host_path": str(self.folder), "container_path": "/door", "mode": "rw"},
        ]
        self.session = Session(base, image_path, "none", host_mounts=mounts)
        self.server = subprocess.Popen(
            ["apptainer", "exec", "--pwd", "/", f"instance://{self.session.name}"]
            + ["/usr/bin/python3", "-c", _SERVER]
        )
        deadline = time.monotonic() + 30
        while not self.socket.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        src = str(Path(__file__).resolve().parents[2] / "src")
        path = os.pathsep.join(filter(None, [src, os.environ.get("PYTHONPATH")]))
        self.command = subprocess.Popen(
            [sys.executable, "-m", "scitex_container", "forward-port"]
            + [self.session.name, str(self.socket)],
            stdout=subprocess.PIPE,
            text=True,
            env={**os.environ, "PYTHONPATH": path},
        )
        self.first_line = self.command.stdout.readline().strip()

    def ask(self, data: bytes) -> bytes:
        host, port = self.first_line.removeprefix("FORWARDING ").rsplit(":", 1)
        with socket.create_connection((host, int(port)), timeout=60) as connection:
            connection.sendall(data)
            connection.shutdown(socket.SHUT_WR)
            answer = b""
            while part := connection.recv(65_536):
                answer += part
        return answer

    def close(self) -> None:
        self.session.close()
        for process in (self.server, self.command):
            process.terminate()
            process.wait(timeout=30)
        self.command.stdout.close()
        shutil.rmtree(self.folder, ignore_errors=True)


@pytest.fixture(scope="module")
def forwarded(tmp_path_factory, image) -> Iterator[Forwarded]:  # noqa: F811
    running = Forwarded(tmp_path_factory.mktemp("forward"), image)
    yield running
    running.close()


def test_command_listens_on_this_machine_only(forwarded):
    # Arrange
    line = forwarded.first_line
    # Act
    address = line.rsplit(":", 1)[0]
    # Assert
    assert address == "FORWARDING 127.0.0.1"


def test_port_answers_with_the_server_inside(forwarded):
    # Arrange
    question = b"hello"
    # Act
    answer = forwarded.ask(question)
    # Assert
    assert answer == b"INSIDE:hello"


def test_large_message_passes_unchanged(forwarded):
    # Arrange
    question = os.urandom(3_000_000)
    # Act
    answer = forwarded.ask(question)
    # Assert
    assert answer == b"INSIDE:" + question


def test_inside_still_reaches_nothing_outside(forwarded, listener):  # noqa: F811
    # Arrange
    address, port = listener
    # Act
    heard = _call(forwarded.session, address, port)
    # Assert
    assert heard == ""


def test_command_ends_and_removes_the_socket_when_the_instance_ends(
    tmp_path,
    image,  # noqa: F811
):
    # Arrange
    running = Forwarded(tmp_path, image)
    # Act
    subprocess.run(["apptainer", "instance", "stop", running.session.name], check=True)
    code = running.command.wait(timeout=60)
    left = running.socket.exists()
    running.close()
    # Assert
    assert (code, left) == (0, False)

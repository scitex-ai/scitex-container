#!/usr/bin/env python3
# File: src/scitex_container/apptainer/_forward_port.py
"""One opening into an instance without a network: a port here, a Unix socket there.

An instance started with ``network="none"`` cannot be reached over a network. A
server inside it can still listen on a Unix socket in a bound folder.
``forward_port`` runs outside, listens on a TCP port and passes every connection
on to that one socket.

- Nothing in a connection can choose another target.
- It reads nothing of what passes and asks for no password. Whoever can reach
  the port reaches the server, so the server itself has to ask for a key. On
  ``127.0.0.1`` that is every user of this machine.
- The instance gets no way out: connections are only ever opened from outside.
- The folder of the socket must be private (0700) and yours, and the socket too.
- It ends when the instance ends, and then removes the socket file.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import os
import stat
import subprocess
from collections.abc import Callable
from pathlib import Path

from ._utils import detect_container_cmd

_CHUNK = 65_536
#: The kernel's limit for the address of a Unix socket, without the final NUL.
_LONGEST_SOCKET_PATH = 107


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _folder_problem(folder: Path) -> str | None:
    """Why ``folder`` is not a private folder of this user, or None."""
    try:
        found = os.lstat(folder)
    except OSError as error:
        return f"{folder}: {error.strerror}"
    if not stat.S_ISDIR(found.st_mode):
        return f"{folder} is not a folder (a link is not followed)"
    if found.st_uid != os.getuid():
        return f"{folder} belongs to another user"
    if stat.S_IMODE(found.st_mode) & 0o077:
        return f"{folder} is open to other users; make it private: chmod 700"
    return None


def _socket_problem(path: Path) -> str | None:
    """Why ``path`` is not a socket of this user, or None."""
    try:
        found = os.lstat(path)
    except OSError as error:
        return f"{path}: {error.strerror}"
    if not stat.S_ISSOCK(found.st_mode):
        return f"{path} is not a socket (a link is not followed)"
    if found.st_uid != os.getuid():
        return f"{path} belongs to another user"
    return None


def _instance_pid(name: str) -> int | None:
    """The process of the running instance ``name``; None when it does not run."""
    answer = subprocess.run(
        [detect_container_cmd(), "instance", "list", "--json", name],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if answer.returncode != 0:
        raise RuntimeError(
            f"the instances could not be listed: {answer.stderr.strip()}"
        )
    for item in json.loads(answer.stdout).get("instances") or []:
        if item.get("instance") == name:
            return int(item["pid"])
    return None


def _started_at(pid: int) -> str | None:
    """When process ``pid`` started, in clock ticks; None when it is gone.

    With it a number that the kernel gave to a new process is not taken for the old one.
    """
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    state, *rest = text.rpartition(")")[2].split()
    return None if state in "ZX" else rest[18]


async def _copy(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Pass on one direction until its end, then say that nothing more comes."""
    try:
        while data := await reader.read(_CHUNK):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
    except OSError:
        writer.close()  # one side is gone, so the other direction ends too


async def _serve(
    path: Path,
    host: str,
    port: int,
    is_running: Callable[[], bool],
    on_listening: Callable[[str, int], None] | None,
    look_every_s: float,
) -> None:
    async def visit(client_reader, client_writer):
        writers = [client_writer]
        try:
            if _folder_problem(path.parent) or _socket_problem(path):
                return  # not there yet, or not ours: the client sees a closed connection
            server_reader, server_writer = await asyncio.open_unix_connection(str(path))
            writers.append(server_writer)
            await asyncio.gather(
                _copy(client_reader, server_writer),
                _copy(server_reader, client_writer),
            )
        except OSError:
            pass  # nobody listens on the socket: same answer
        finally:
            for writer in writers:
                writer.close()

    visits: set[asyncio.Task] = set()

    def welcome(reader, writer):
        task = asyncio.ensure_future(visit(reader, writer))
        visits.add(task)
        task.add_done_callback(visits.discard)

    server = await asyncio.start_server(welcome, host, port, backlog=128)
    try:
        if on_listening is not None:
            on_listening(*server.sockets[0].getsockname()[:2])
        while is_running():
            await asyncio.sleep(look_every_s)
    finally:
        server.close()
        for task in list(visits):
            task.cancel()
        await asyncio.gather(*visits, return_exceptions=True)


def forward_port(
    instance: str,
    socket_path: str | Path,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    on_listening: Callable[[str, int], None] | None = None,
    look_every_s: float = 2.0,
) -> None:
    """Pass connections to ``host:port`` on to one Unix socket, until ``instance`` ends.

    Parameters
    ----------
    instance
        Name of the running Apptainer instance whose server owns the socket.
    socket_path
        The socket as seen outside the instance. Its folder must be private
        (0700) and yours. The socket itself may appear later; until then a
        client sees its connection closed.
    host
        Address to listen on. The default is reachable from this machine only.
    port
        Port to listen on; 0 takes a free one.
    on_listening
        Called once with the address and the port, when connections are taken.
    look_every_s
        How often to look whether the instance still runs.

    Raises
    ------
    ValueError
        The path cannot be used, or the folder is not private.
    RuntimeError
        The instance does not run.
    """
    path = Path(socket_path)
    if not path.is_absolute():
        raise ValueError(f"the socket needs a full path: {path}")
    if len(os.fsencode(path)) > _LONGEST_SOCKET_PATH:
        raise ValueError(
            f"the path of the socket is longer than {_LONGEST_SOCKET_PATH} bytes: {path}"
        )
    problem = _folder_problem(path.parent)
    if problem is None and os.path.lexists(path):
        problem = _socket_problem(path)
    if problem is not None:
        raise ValueError(problem)
    pid = _instance_pid(instance)
    born = None if pid is None else _started_at(pid)
    if born is None:
        raise RuntimeError(f"no running instance {instance!r}")

    def is_running() -> bool:
        return _started_at(pid) == born

    try:
        asyncio.run(_serve(path, host, port, is_running, on_listening, look_every_s))
    finally:
        # Only what a server left behind: while the instance runs, the socket is in use.
        if not is_running() and _socket_problem(path) is None:
            path.unlink(missing_ok=True)


def is_wider_than_this_machine(host: str) -> bool:
    """Whether listening on ``host`` lets other machines connect."""
    return not _is_loopback(host)


# EOF

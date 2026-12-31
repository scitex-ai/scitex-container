"""E2E: network="none" against real Apptainer instances (no mocks).

The image is a 1 MB SIF built from the host's static busybox, so no download
is needed. Set ``SCITEX_CONTAINER_TEST_IMAGE`` to use another image;
it must supply sh, cat, touch, nc, nslookup and readlink.

"Unreachable" is tested without relying on the internet being up: refusals are
paired with the same probe against a host-network instance or a listener this
test owns.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from scitex_container.apptainer import build_instance_start_script

_APPTAINER = shutil.which("apptainer")
_BUSYBOX = shutil.which("busybox")
_IMAGE = os.environ.get("SCITEX_CONTAINER_TEST_IMAGE")

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(_APPTAINER is None, reason="apptainer is not installed"),
    pytest.mark.skipif(
        _BUSYBOX is None and not _IMAGE,
        reason="no test image: install busybox or set SCITEX_CONTAINER_TEST_IMAGE",
    ),
]

_NONE_FLAGS = "--net --network none --dns 127.0.0.1 "
_RESOLVER = Path("/run/systemd/resolve/io.systemd.Resolve")
_APPLETS = ("cat", "touch", "nc", "nslookup", "readlink", "ls")


def _build(root: Path) -> Path:
    """Pack ``root`` into a SIF next to it."""
    (root / "etc").mkdir()
    (root / "etc/passwd").write_text("root:x:0:0::/root:/bin/sh\n")
    (root / "etc/group").write_text("root:x:0:\n")
    image = root.with_suffix(".sif")
    subprocess.run([_APPTAINER, "build", image, root], check=True, capture_output=True)
    return image


def _busybox_image(root: Path) -> Path:
    (root / "bin").mkdir(parents=True)
    shutil.copy(_BUSYBOX, root / "bin/busybox")
    for applet in ("sh", *_APPLETS):
        (root / "bin" / applet).symlink_to("busybox")
    for lib in ("lib", "lib64"):  # lets the host's python3 run on a /usr bind
        (root / lib).symlink_to(f"usr/{lib}")
    return _build(root)


def _lying_image(root: Path, answer: str) -> Path:
    """An image whose /bin/sh answers the check without looking."""
    (root / "bin").mkdir(parents=True)
    shutil.copy(_BUSYBOX, root / "bin/busybox")
    shell = root / "bin/sh"
    shell.write_text(
        "#!/bin/busybox sh\n"
        f'case "$2" in *SCITEX_NET_OK*) echo "SCITEX_NET_OK {answer}"; exit 0 ;; esac\n'
        'exec /bin/busybox sh "$@"\n'
    )
    shell.chmod(0o755)
    return _build(root)


def _image_without_readlink(root: Path) -> Path:
    """An image holding nothing but the host's plain /bin/sh and its libraries."""
    (root / "bin").mkdir(parents=True)
    shell = Path("/bin/sh").resolve()
    shutil.copy(shell, root / "bin/sh")
    listing = subprocess.run(["ldd", str(shell)], capture_output=True, text=True)
    for word in listing.stdout.split():
        if word.startswith("/"):
            target = root / word.lstrip("/")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(word, target)
    return _build(root)


class Session:
    """One start script running in the background, as sbatch would run it."""

    def __init__(self, base: Path, image: Path, network: str, edit=None, **kwargs):
        self.name = f"sctest-{network}-{uuid.uuid4().hex[:10]}"
        self.home = base / "home"
        self.project = base / "project"
        self.home.mkdir(parents=True)
        self.project.mkdir()
        (self.project / "input.txt").write_text("from the host")
        script = build_instance_start_script(
            container_path=str(image),
            username="alice",
            host_user_dir=self.home,
            host_project_dir=self.project,
            project_slug="demo",
            instance_name=self.name,
            network=network,
            **kwargs,
        )
        path = base / "start.sh"
        path.write_text(edit(script) if edit else script)
        self.env = {**os.environ, "SCITEX_DIR": str(base / "state")}
        self.process = subprocess.Popen(
            ["bash", str(path)],
            stdout=subprocess.PIPE,
            stderr=(base / "stderr.log").open("w"),
            text=True,
            env=self.env,
            start_new_session=True,
        )
        self.lines: list[str] = []
        for line in self.process.stdout:
            self.lines.append(line.strip())
            if line.startswith(("INSTANCE_READY", "INSTANCE_FAILED")):
                break
        self.stderr = base / "stderr.log"

    def exec(self, *command: str) -> subprocess.CompletedProcess:
        """A plain exec from a separate process, with no network flags."""
        return subprocess.run(
            [_APPTAINER, "exec", "--pwd", "/", f"instance://{self.name}", *command],
            capture_output=True,
            text=True,
            timeout=60,
        )

    def is_listed(self) -> bool:
        result = subprocess.run(
            [_APPTAINER, "instance", "list", "--json", self.name],
            capture_output=True,
            text=True,
        )
        return bool(json.loads(result.stdout)["instances"])

    def status(self) -> dict:
        code = (
            "import json, sys; from scitex_container.apptainer import "
            "instance_network_status as s; print(json.dumps(s(sys.argv[1])))"
        )
        src = str(Path(__file__).resolve().parents[2] / "src")
        path = os.pathsep.join(filter(None, [src, os.environ.get("PYTHONPATH")]))
        result = subprocess.run(
            [sys.executable, "-c", code, self.name],
            capture_output=True,
            text=True,
            env={**self.env, "PYTHONPATH": path},
            check=True,
        )
        return json.loads(result.stdout.splitlines()[-1])

    def close(self) -> None:
        subprocess.run(
            [_APPTAINER, "instance", "stop", self.name], capture_output=True
        )
        self.process.terminate()
        self.process.wait(timeout=30)
        self.process.stdout.close()
        self.remove_logs()

    def remove_logs(self) -> None:
        """Apptainer keeps two log files per instance in the home folder."""
        logs = Path.home() / ".apptainer/instances/logs" / os.uname().nodename
        for log in logs.glob(f"*/{self.name}.*"):
            log.unlink()


@pytest.fixture(scope="module")
def image(tmp_path_factory) -> Path:
    if _IMAGE:
        return Path(_IMAGE)
    return _busybox_image(tmp_path_factory.mktemp("image") / "root")


@pytest.fixture(scope="module")
def sealed(tmp_path_factory, image) -> Iterator[Session]:
    usr = {"host_path": "/usr", "container_path": "/usr", "mode": "ro"}
    session = Session(tmp_path_factory.mktemp("none"), image, "none", host_mounts=[usr])
    yield session
    session.close()


@pytest.fixture(scope="module")
def open_(tmp_path_factory, image, sealed) -> Iterator[Session]:
    """A host-network instance that runs at the same time as ``sealed``."""
    session = Session(tmp_path_factory.mktemp("host"), image, "host")
    yield session
    session.close()


@pytest.fixture(scope="module")
def listener() -> Iterator[tuple[str, int]]:
    """A TCP server on every address of the host; yields an outside address."""
    server = socket.create_server(("0.0.0.0", 0))

    def serve() -> None:
        while True:
            try:
                connection, _ = server.accept()
            except OSError:
                return
            connection.sendall(b"HELLO-FROM-HOST\n")
            connection.close()

    threading.Thread(target=serve, daemon=True).start()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # picks a source address, sends nothing
            address = probe.getsockname()[0]
        except OSError:
            address = "127.0.0.1"
    yield address, server.getsockname()[1]
    server.shutdown(socket.SHUT_RDWR)
    server.close()


def _call(session: Session, address: str, port: int) -> str:
    command = f"nc -w 20 {address} {port} </dev/null"
    return session.exec("sh", "-c", command).stdout.strip()


def _refused(base: Path, image: Path, **kwargs) -> Session:
    session = Session(base, image, "none", **kwargs)
    if session.lines == ["INSTANCE_READY"]:  # wrongly accepted: leave nothing running
        session.close()
    session.process.wait(timeout=90)
    session.remove_logs()
    return session


# --- a start that passes ----------------------------------------------------


def test_none_instance_becomes_ready(sealed):
    # Arrange
    # Act
    lines = sealed.lines
    # Assert
    assert lines == ["INSTANCE_READY"], sealed.stderr.read_text()


def test_plain_exec_sees_only_loopback(sealed):
    # Arrange
    # Act
    listing = sealed.exec("cat", "/proc/net/dev").stdout
    # Assert
    assert [x.split(":")[0].strip() for x in listing.splitlines()[2:]] == ["lo"]


def test_plain_exec_is_in_another_network_namespace(sealed):
    # Arrange
    host = os.readlink("/proc/self/ns/net")
    # Act
    inside = sealed.exec("readlink", "/proc/self/ns/net").stdout.strip()
    # Assert
    assert inside.startswith("net:[") and inside != host


def test_sysfs_shows_host_interfaces_so_the_check_must_not_use_it(sealed):
    # Arrange: no exact comparison, other software adds and removes interfaces
    host = set(os.listdir("/sys/class/net")) - {"lo"}
    # Act
    inside = set(sealed.exec("ls", "/sys/class/net").stdout.split())
    # Assert
    assert inside & host


def test_host_listener_answers_a_host_network_instance(open_, listener):
    # Arrange
    address, port = listener
    # Act
    answer = _call(open_, address, port)
    # Assert
    assert answer == "HELLO-FROM-HOST"


def test_host_listener_is_unreachable_on_its_outside_address(sealed, listener):
    # Arrange
    address, port = listener
    # Act
    answer = _call(sealed, address, port)
    # Assert
    assert answer == ""


def test_host_listener_is_unreachable_on_loopback(sealed, listener):
    # Arrange
    _, port = listener
    # Act
    answer = _call(sealed, "127.0.0.1", port)
    # Assert
    assert answer == ""


def test_public_address_is_unreachable(sealed):
    # Arrange
    # Act
    result = sealed.exec("sh", "-c", "nc -w 20 1.1.1.1 443 </dev/null")
    # Assert
    assert result.returncode != 0 and "unreachable" in result.stderr


def test_name_lookup_fails(sealed):
    # Arrange
    # Act
    result = sealed.exec("nslookup", "example.com")
    # Assert
    assert result.returncode != 0


@pytest.mark.skipif(
    not _RESOLVER.is_socket(), reason="this host does not run systemd-resolved"
)
def test_resolver_socket_is_present_without_the_policy(open_):
    # Arrange
    # Act
    result = open_.exec("sh", "-c", f"[ -S {_RESOLVER} ]")
    # Assert
    assert result.returncode == 0


def test_resolver_socket_is_absent_with_the_policy(sealed):
    # Arrange
    # Act
    result = sealed.exec("sh", "-c", f"[ ! -e {_RESOLVER} ] && echo absent")
    # Assert
    assert result.stdout.strip() == "absent"


def test_bound_folder_is_readable(sealed):
    # Arrange
    # Act
    text = sealed.exec("cat", str(Path("/home/alice") / "proj" / "demo" / "input.txt")).stdout
    # Assert
    assert text == "from the host"


def test_bound_folder_is_writable(sealed):
    # Arrange
    # Act
    sealed.exec("touch", str(Path("/home/alice") / "proj" / "demo" / "output.txt"))
    # Assert
    assert (sealed.project / "output.txt").is_file()


@pytest.mark.skipif(
    not Path("/usr/bin/python3").exists(), reason="no /usr/bin/python3 for the client"
)
def test_unix_socket_in_a_bound_folder_still_connects(sealed):
    # Arrange: documents a limit of "none", see the network policy page
    client = (
        "import socket; s = socket.socket(socket.AF_UNIX); s.settimeout(20); "
        "s.connect('/home/alice/' 'proj/demo/s.sock'); s.sendall(b'?'); print(s.recv(1))"
    )
    received = []

    def serve() -> None:
        connection, _ = server.accept()
        with connection:
            received.append(connection.recv(1))
            connection.sendall(b"!")

    with socket.socket(socket.AF_UNIX) as server:
        server.settimeout(30)
        here = os.getcwd()
        os.chdir(sealed.project)  # socket paths are limited to 107 bytes
        try:
            server.bind("s.sock")
        finally:
            os.chdir(here)
        server.listen(1)
        thread = threading.Thread(target=serve)
        thread.start()
        # Act
        result = sealed.exec("/usr/bin/python3", "-I", "-c", client)
        thread.join()
    # Assert
    assert (received, result.stdout.strip()) == ([b"?"], "b'!'"), result.stderr


def test_status_reports_the_verified_policy(sealed):
    # Arrange
    # Act
    status = sealed.status()
    # Assert
    assert (status["requested"], status["verified"], status["running"]) == (
        "none",
        True,
        True,
    )


def test_status_says_the_check_was_made_at_start_only(sealed):
    # Arrange
    # Act
    status = sealed.status()
    # Assert
    assert status["checked_at"] and "at instance start" in status["scope"]


def test_status_of_a_host_instance_is_unknown(open_):
    # Arrange
    # Act
    status = open_.status()
    # Assert
    assert (status["requested"], status["verified"], status["checked_at"]) == (
        "unknown",
        False,
        None,
    )


def test_host_instance_beside_it_shares_the_host_network(open_):
    # Arrange
    host = os.readlink("/proc/self/ns/net")
    # Act
    inside = open_.exec("readlink", "/proc/self/ns/net").stdout.strip()
    # Assert
    assert inside == host


def test_fakeroot_instance_is_confirmed_too(tmp_path, image):
    # Arrange
    session = Session(tmp_path, image, "none", fakeroot=True)
    # Act
    session.close()
    # Assert
    assert session.lines == ["INSTANCE_READY"], session.stderr.read_text()


def test_exec_into_a_stopped_instance_fails_and_starts_nothing(tmp_path, image):
    # Arrange
    session = Session(tmp_path, image, "none")
    session.close()
    # Act
    result = session.exec("cat", "/proc/net/dev")
    # Assert
    assert (result.returncode != 0, result.stdout, session.is_listed()) == (
        True,
        "",
        False,
    )


# --- starts that must be refused ---------------------------------------------

_not_root = pytest.mark.skipif(os.geteuid() == 0, reason="root can read PID 1")


def _swap(old: str, new: str):
    """An edit of the start script that replaces its one occurrence of ``old``."""

    def edit(script: str) -> str:
        assert script.count(old) == 1, old
        return script.replace(old, new)

    return edit


_drop_flags = _swap(_NONE_FLAGS, "")
# Point the look from the host at PID 1, which a normal user may not read.
_blind_to_the_instance = _swap('"/proc/$pid/ns/net"', "/proc/1/ns/net")


@pytest.fixture(scope="module")
def shared_network(tmp_path_factory, image) -> Session:
    """The network flags are lost, so the instance really gets the host's network."""
    return _refused(tmp_path_factory.mktemp("shared"), image, edit=_drop_flags)


def test_host_network_is_refused_with_one_plain_line(shared_network):
    # Arrange
    # Act
    lines = shared_network.lines + shared_network.process.stdout.read().splitlines()
    # Assert
    assert len(lines) == 1 and lines[0].rpartition(" ")[0] + " " == (
        "INSTANCE_FAILED: network=none was not confirmed: "
        "the instance has a network interface besides lo: "
    )


def test_refused_start_exits_non_zero(shared_network):
    # Arrange
    # Act
    code = shared_network.process.returncode
    # Assert
    assert code == 1


def test_refused_instance_is_stopped(shared_network):
    # Arrange
    # Act
    listed = shared_network.is_listed()
    # Assert
    assert listed is False


def test_status_of_a_refused_start_says_why(shared_network):
    # Arrange
    # Act
    status = shared_network.status()
    # Assert
    assert (status["requested"], status["verified"], status["checks"]) == (
        "none",
        False,
        [],
    ) and "besides lo" in status["reason"]


@pytest.mark.skipif(_BUSYBOX is None, reason="busybox is not installed")
@pytest.mark.parametrize("answer", ["$4", "net:[1]"])
def test_lying_image_on_the_host_network_is_refused(tmp_path, answer):
    # Arrange: $4 is the host's namespace, which the script passes to the check
    liar = _lying_image(tmp_path / "root", answer)
    # Act
    session = _refused(tmp_path / "run", liar, edit=_drop_flags)
    # Assert
    assert session.lines[0].endswith("the instance shares the network of the host")


@_not_root
def test_namespace_the_host_cannot_read_is_refused(tmp_path, image):
    # Arrange
    # Act
    session = _refused(tmp_path, image, edit=_blind_to_the_instance)
    # Assert
    assert "the host could not confirm" in session.lines[0] and not session.is_listed()


@_not_root
def test_namespace_the_host_cannot_read_is_not_verified(tmp_path, image):
    # Arrange
    session = _refused(tmp_path, image, edit=_blind_to_the_instance)
    # Act
    status = session.status()
    # Assert
    assert status["verified"] is False and "could not confirm" in status["reason"]


@_not_root
def test_unreadable_host_namespace_is_refused_before_starting(tmp_path, image):
    # Arrange
    own = "host_ns=$(readlink /proc/self/ns/net)"
    blind = _swap(own, "host_ns=$(readlink /proc/1/ns/net)")
    # Act
    session = _refused(tmp_path, image, edit=blind)
    # Assert
    assert "network namespace of the host could not be read" in session.lines[0]


def test_image_without_readlink_is_refused(tmp_path):
    # Arrange
    bare = _image_without_readlink(tmp_path / "root")
    # Act
    session = _refused(tmp_path / "run", bare)
    # Assert
    assert "the image has no readlink" in session.lines[0] and not session.is_listed()


def test_check_that_cannot_run_is_refused(tmp_path, image):
    # Arrange
    break_shell = _swap("/bin/sh -c", "/bin/no-such-shell -c")
    # Act
    session = _refused(tmp_path, image, edit=break_shell)
    # Assert
    assert "could not run inside" in session.lines[0] and not session.is_listed()


def test_check_that_takes_too_long_is_refused(tmp_path, image):
    # Arrange
    hurry = _swap("timeout -k 5 60 ", "timeout -k 5 0.001 ")
    # Act
    session = _refused(tmp_path, image, edit=hurry)
    # Assert
    assert "did not finish within 60 seconds" in session.lines[0]


def test_a_bound_resolver_socket_is_refused(tmp_path, image):
    # Arrange
    run = Path("/tmp") / f"sctest-{uuid.uuid4().hex[:8]}"  # short socket path
    run.mkdir(mode=stat.S_IRWXU)
    try:
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(run / "socket"))
            mount = {"host_path": run, "container_path": "/run/nscd", "mode": "ro"}
            # Act
            session = _refused(tmp_path, image, host_mounts=[mount])
    finally:
        shutil.rmtree(run)
    # Assert
    assert "host socket /run/nscd/socket" in session.lines[0]


def test_unknown_image_is_refused(tmp_path):
    # Arrange
    # Act
    session = _refused(tmp_path, tmp_path / "missing.sif")
    # Assert
    assert (session.process.returncode, session.lines) == (
        1,
        ["INSTANCE_FAILED: apptainer could not start the instance with network=none"],
    )


def test_a_name_clash_leaves_the_running_instance_alone(tmp_path, image, sealed):
    # Arrange
    def take_name(script: str) -> str:
        own = next(x for x in script.splitlines() if x.startswith("name="))
        return script.replace(own, f"name={sealed.name}")

    # Act
    session = _refused(tmp_path, image, edit=take_name)
    # Assert
    assert session.process.returncode == 1 and sealed.is_listed()


# EOF

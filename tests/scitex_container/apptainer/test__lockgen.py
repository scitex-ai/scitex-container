#!/usr/bin/env python3
# Timestamp: "2026-05-24"
# File: tests/scitex_container/apptainer/test__lockgen.py
"""Tests for scitex_container.apptainer._lockgen.

No mocks. The lock-parse / write / round-trip / def-gen / compare logic
is exercised against real Lock objects and real files in tmp_path. The
SIF-introspection path (capture_lock) requires apptainer + a built image
and is covered by the round-trip integration test (gated on apptainer).
"""

from __future__ import annotations

import os

import pytest


def _lockgen():
    from scitex_container.apptainer import _lockgen as lg

    return lg


def _make_lock(pip=None, dpkg=None, node="", pip_executable=""):
    lg = _lockgen()
    return lg.Lock(
        pip=pip or {},
        dpkg=dpkg or {},
        node=node,
        pip_executable=pip_executable,
    )


class TestVersionSet:
    """Lock.version_set flattening."""

    def test_pip_packages_are_prefixed_pip(self):
        # Arrange
        lock = _make_lock(pip={"numpy": "2.1.0"})
        # Act
        vs = lock.version_set()
        # Assert
        assert vs["pip:numpy"] == "2.1.0"

    def test_dpkg_packages_are_prefixed_dpkg(self):
        # Arrange
        lock = _make_lock(dpkg={"libc6": "2.39-0ubuntu8"})
        # Act
        vs = lock.version_set()
        # Assert
        assert vs["dpkg:libc6"] == "2.39-0ubuntu8"

    def test_node_globals_are_flattened_and_prefixed_node(self):
        # Arrange
        node_json = '{"dependencies": {"npm": {"version": "10.8.2"}}}'
        lock = _make_lock(node=node_json)
        # Act
        vs = lock.version_set()
        # Assert
        assert vs["node:npm"] == "10.8.2"

    def test_empty_node_json_contributes_no_entries(self):
        # Arrange
        lock = _make_lock(pip={"a": "1.0"}, node="")
        # Act
        vs = lock.version_set()
        # Assert
        assert all(not k.startswith("node:") for k in vs)


class TestWriteReadRoundTrip:
    """write_lock then read_lock preserves the version sets."""

    def test_pip_versions_survive_round_trip(self, tmp_path):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip={"numpy": "2.1.0", "scipy": "1.14.0"})
        path = tmp_path / "x.lock"
        lg.write_lock(lock, path)
        # Act
        reloaded = lg.read_lock(path)
        # Assert
        assert reloaded.pip == {"numpy": "2.1.0", "scipy": "1.14.0"}

    def test_dpkg_versions_survive_round_trip(self, tmp_path):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(dpkg={"libc6": "2.39-0ubuntu8.3"})
        path = tmp_path / "x.lock"
        lg.write_lock(lock, path)
        # Act
        reloaded = lg.read_lock(path)
        # Assert
        assert reloaded.dpkg == {"libc6": "2.39-0ubuntu8.3"}

    def test_node_block_survives_round_trip(self, tmp_path):
        # Arrange
        lg = _lockgen()
        node_json = '{"dependencies": {"npm": {"version": "10.8.2"}}}'
        lock = _make_lock(node=node_json)
        path = tmp_path / "x.lock"
        lg.write_lock(lock, path)
        # Act
        reloaded = lg.read_lock(path)
        # Assert
        assert reloaded.version_set()["node:npm"] == "10.8.2"

    def test_written_lock_has_section_headers(self, tmp_path):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip={"a": "1.0"})
        path = tmp_path / "x.lock"
        # Act
        lg.write_lock(lock, path)
        # Assert
        assert "[pip]" in path.read_text()

    def test_pip_executable_survives_round_trip(self, tmp_path):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip_executable="/opt/venv-sac/bin/pip")
        path = tmp_path / "x.lock"
        lg.write_lock(lock, path)
        # Act
        reloaded = lg.read_lock(path)
        # Assert
        assert reloaded.pip_executable == "/opt/venv-sac/bin/pip"


class TestGenerateLockedDef:
    """generate_locked_def emits a pinned %post stanza."""

    @pytest.fixture
    def rough_def(self, tmp_path):
        p = tmp_path / "rough.def"
        p.write_text(
            "Bootstrap: docker\nFrom: ubuntu:24.04\n\n%post\n    apt-get update\n"
        )
        return p

    def test_locked_def_pins_each_pip_version(self, tmp_path, rough_def):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip={"numpy": "2.1.0"})
        out = tmp_path / "locked.def"
        # Act
        lg.generate_locked_def(rough_def, lock, out)
        # Assert
        assert "numpy==2.1.0" in out.read_text()

    def test_locked_def_preserves_rough_body(self, tmp_path, rough_def):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip={"numpy": "2.1.0"})
        out = tmp_path / "locked.def"
        # Act
        lg.generate_locked_def(rough_def, lock, out)
        # Assert
        assert "From: ubuntu:24.04" in out.read_text()

    def test_locked_def_handles_empty_pip_set(self, tmp_path, rough_def):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip={})
        out = tmp_path / "locked.def"
        # Act
        lg.generate_locked_def(rough_def, lock, out)
        # Assert
        assert "no pip packages captured" in out.read_text()

    def test_locked_def_marks_its_generated_stanza(self, tmp_path, rough_def):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(pip={"a": "1.0"})
        out = tmp_path / "locked.def"
        # Act
        lg.generate_locked_def(rough_def, lock, out)
        # Assert
        assert "scitex-container: pinned pip versions" in out.read_text()

    def test_locked_def_does_not_uninstall_distro_owned_packages(
        self, tmp_path, rough_def
    ):
        # Arrange: pyparsing is installed by apt in Ubuntu base images and
        # therefore has no pip RECORD file to support uninstallation.
        lg = _lockgen()
        lock = _make_lock(pip={"pyparsing": "3.3.2"})
        out = tmp_path / "locked.def"
        # Act
        lg.generate_locked_def(rough_def, lock, out)
        # Assert
        assert '"$_pip" install --ignore-installed --no-deps' in out.read_text()

    def test_locked_def_replays_into_captured_pip_environment(
        self, tmp_path, rough_def
    ):
        # Arrange
        lg = _lockgen()
        lock = _make_lock(
            pip={"pyparsing": "3.3.2"},
            pip_executable="/opt/venv-sac/bin/pip",
        )
        out = tmp_path / "locked.def"
        # Act
        lg.generate_locked_def(rough_def, lock, out)
        # Assert
        assert "_pip=/opt/venv-sac/bin/pip" in out.read_text()


class TestCompareLocks:
    """compare_locks — the round-trip gate."""

    def test_identical_locks_compare_equal(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"}, dpkg={"libc6": "2.39"})
        b = _make_lock(pip={"numpy": "2.1.0"}, dpkg={"libc6": "2.39"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert diff.identical is True

    def test_pip_executable_location_is_not_content_drift(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"}, pip_executable="/usr/bin/pip")
        b = _make_lock(
            pip={"numpy": "2.1.0"}, pip_executable="/opt/venv/bin/pip"
        )
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert diff.identical is True

    def test_changed_version_is_not_identical(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"})
        b = _make_lock(pip={"numpy": "2.2.0"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert diff.identical is False

    def test_changed_version_recorded_with_both_values(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"})
        b = _make_lock(pip={"numpy": "2.2.0"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert diff.changed["pip:numpy"] == ("2.1.0", "2.2.0")

    def test_package_only_in_rough_is_flagged(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0", "extra": "1.0"})
        b = _make_lock(pip={"numpy": "2.1.0"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert "pip:extra" in diff.only_in_a

    def test_package_only_in_rebuild_is_flagged(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"})
        b = _make_lock(pip={"numpy": "2.1.0", "added": "9.9"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert "pip:added" in diff.only_in_b

    def test_identical_summary_says_identical(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"})
        b = _make_lock(pip={"numpy": "2.1.0"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert "identical" in diff.summary()

    def test_drift_summary_names_changed_package(self):
        # Arrange
        lg = _lockgen()
        a = _make_lock(pip={"numpy": "2.1.0"})
        b = _make_lock(pip={"numpy": "2.2.0"})
        # Act
        diff = lg.compare_locks(a, b)
        # Assert
        assert "numpy" in diff.summary()


# Stand-ins for apptainer: `exec --cleanenv --no-home IMAGE COMMAND...` runs
# COMMAND in a folder of small tools, so nothing of the host is asked.
_RUNS = """#!/bin/sh
shift 4
PATH="TOOLS"; export PATH
case "$1" in sh) exec /bin/sh "$2" "$3";; esac
command -v "$1" >/dev/null || { echo "$1: not found" >&2; exit 255; }
exec "$@"
"""
_CANNOT_RUN = """#!/bin/sh
echo "FATAL: could not open image" >&2
exit 255
"""


@pytest.fixture
def image(tmp_path):
    """Yields ``(sif, install, tool)``: install an apptainer, add a tool."""
    bindir, tools = tmp_path / "bin", tmp_path / "tools"
    bindir.mkdir()
    tools.mkdir()
    sif = tmp_path / "base.sif"
    sif.write_text("image")

    def put(folder, name, body):
        (folder / name).write_text(body)
        (folder / name).chmod(0o755)

    def install(body):
        put(bindir, "apptainer", body.replace("TOOLS", str(tools)))

    def tool(name, body):
        put(tools, name, "#!/bin/sh\n" + body + "\n")

    saved = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{bindir}{os.pathsep}{saved}"
    try:
        yield sif, install, tool
    finally:
        os.environ["PATH"] = saved


class TestCaptureLockTellsFailureFromEmpty:
    """A failed look into the image is an error, not an empty version list."""

    def test_image_that_cannot_run_is_an_error(self, image, tmp_path):
        # Arrange
        sif, install, _tool = image
        install(_CANNOT_RUN)
        ctx = pytest.raises(RuntimeError, match="could not open image")
        # Act
        # Assert
        with ctx:
            _lockgen().capture_lock(sif, tmp_path / "base.lock")

    def test_tool_that_fails_is_an_error(self, image, tmp_path):
        # Arrange
        sif, install, tool = image
        install(_RUNS)
        tool("dpkg-query", "echo bash=5.2")
        tool("pip", "echo pip is broken >&2; exit 1")
        ctx = pytest.raises(RuntimeError, match="pip is broken")
        # Act
        # Assert
        with ctx:
            _lockgen().capture_lock(sif, tmp_path / "base.lock")

    def test_image_without_any_listed_package_is_an_error(self, image, tmp_path):
        # Arrange
        sif, install, _tool = image
        install(_RUNS)
        ctx = pytest.raises(RuntimeError, match="no package")
        # Act
        # Assert
        with ctx:
            _lockgen().capture_lock(sif, tmp_path / "base.lock")

    def test_missing_tools_are_no_error(self, image, tmp_path):
        # Arrange
        sif, install, tool = image
        install(_RUNS)
        tool("dpkg-query", "echo bash=5.2")
        # Act
        lock = _lockgen().capture_lock(sif, tmp_path / "base.lock")
        # Assert
        assert lock.version_set() == {"dpkg:bash": "5.2"}

    def test_npm_list_with_complaints_still_counts(self, image, tmp_path):
        # Arrange
        sif, install, tool = image
        install(_RUNS)
        listing = '{"dependencies": {"npm": {"version": "10.0"}}}'
        tool("npm", f"echo '{listing}'; echo missing peer >&2; exit 1")
        # Act
        lock = _lockgen().capture_lock(sif, tmp_path / "base.lock")
        # Assert
        assert lock.version_set() == {"node:npm": "10.0"}


# EOF

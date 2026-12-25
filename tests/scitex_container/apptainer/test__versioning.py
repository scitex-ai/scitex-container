#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__versioning.py
"""Tests for scitex_container.apptainer._versioning, with real files and links."""

from __future__ import annotations

import os

import pytest

from scitex_container.apptainer import _versioning as ver


def _put(path, age):
    path.write_text(path.name)
    stamp = path.stat().st_mtime - age
    os.utime(path, (stamp, stamp))
    return path


@pytest.fixture
def linked_store(tmp_path):
    """Three version files; the active 0.9 is a link into another store."""
    folder = tmp_path / "containers"
    store = tmp_path / "store"
    folder.mkdir()
    store.mkdir()
    _put(folder / "scitex-v1.0.sif", 30)
    _put(folder / "scitex-v2.0.sif", 20)
    _put(folder / "scitex-v3.0.sif", 10)
    (folder / "scitex-v0.9.sif").symlink_to(_put(store / "image-aaa.sif", 99))
    (folder / "current.sif").symlink_to("scitex-v0.9.sif")
    return folder


class TestActiveVersionBehindTwoLinks:
    """``current.sif`` names a version that is itself a link."""

    def test_active_version_is_known(self, linked_store):
        # Arrange
        # Act
        active = ver.get_active_version(linked_store)
        # Assert
        assert active == "0.9"

    def test_cleanup_keeps_the_active_version(self, linked_store):
        # Arrange
        # Act
        ver.cleanup(linked_store, keep=1)
        # Assert
        assert (linked_store / "current.sif").exists()


class TestCleanup:
    """Only versions that nothing uses may go."""

    def test_version_with_a_link_one_folder_higher_is_kept(self, linked_store):
        # Arrange
        link = linked_store.parent / "live.sif"
        link.symlink_to("containers/scitex-v1.0.sif")
        # Act
        ver.cleanup(linked_store, keep=0)
        # Assert
        assert link.exists()

    def test_unused_versions_go(self, linked_store):
        # Arrange
        # Act
        removed = ver.cleanup(linked_store, keep=1)
        # Assert
        assert sorted(p.name for p in removed) == [
            "scitex-v1.0.sif",
            "scitex-v2.0.sif",
        ]

    def test_negative_keep_is_refused(self, linked_store):
        # Arrange
        refused = pytest.raises(ValueError, match="keep")
        # Act
        # Assert
        with refused:
            ver.cleanup(linked_store, keep=-1)


# Stand-ins for sudo: a cp that stops halfway, and one that only looks complete.
_SUDO = """#!/usr/bin/env bash
if [ "$1" = cp ]; then
    head -c 4 "${@: -2:1}" > "${@: -1}"
    exit CODE
fi
exec "$@"
"""


@pytest.fixture
def deployed(tmp_path):
    """A source and a target that both hold 1.0, the target's being in use.

    Yields ``(source, target, install)``; ``install`` puts a sudo on PATH.
    """
    source, target, bindir = (tmp_path / n for n in ("source", "target", "bin"))
    for folder in (source, target, bindir):
        folder.mkdir()
    (source / "scitex-v1.0.sif").write_text("new image")
    (source / "current.sif").symlink_to("scitex-v1.0.sif")
    (target / "scitex-v1.0.sif").write_text("old image")
    (target / "current.sif").symlink_to("scitex-v1.0.sif")
    saved = os.environ.get("PATH", "")

    def install(body):
        (bindir / "sudo").write_text(body)
        (bindir / "sudo").chmod(0o755)
        os.environ["PATH"] = f"{bindir}{os.pathsep}{saved}"

    try:
        yield source, target, install
    finally:
        os.environ["PATH"] = saved


def _deploy_and_fail(source, target):
    try:
        ver.deploy(source, target)
    except RuntimeError as exc:
        return exc
    raise AssertionError("deploy was expected to fail")


class TestDeploy:
    """The image in use is replaced in one step, by a complete copy only."""

    def test_new_image_arrives(self, deployed):
        # Arrange
        source, target, install = deployed
        install('#!/usr/bin/env bash\nexec "$@"\n')
        # Act
        ver.deploy(source, target)
        # Assert
        assert (target / "current.sif").read_text() == "new image"

    def test_open_image_is_not_written_to(self, deployed):
        # Arrange
        source, target, install = deployed
        install('#!/usr/bin/env bash\nexec "$@"\n')
        with open(target / "current.sif") as in_use:
            # Act
            ver.deploy(source, target)
            seen = in_use.read()
        # Assert
        assert seen == "old image"

    @pytest.mark.parametrize("code", ["0", "1"])
    def test_old_image_survives_an_incomplete_copy(self, deployed, code):
        # Arrange
        source, target, install = deployed
        install(_SUDO.replace("CODE", code))
        # Act
        _deploy_and_fail(source, target)
        # Assert
        assert (target / "current.sif").read_text() == "old image"

    def test_incomplete_copy_is_removed(self, deployed):
        # Arrange
        source, target, install = deployed
        install(_SUDO.replace("CODE", "1"))
        # Act
        _deploy_and_fail(source, target)
        # Assert
        assert sorted(p.name for p in target.iterdir()) == [
            "current.sif",
            "scitex-v1.0.sif",
        ]


class TestRollback:
    """The previous version is the next lower number, whatever the file dates."""

    @pytest.fixture
    def copied(self, tmp_path):
        """1.9, 1.10 and 2.0, copied so that the oldest has the newest date."""
        folder = tmp_path / "containers"
        folder.mkdir()
        _put(folder / "scitex-v1.9.sif", 10)
        _put(folder / "scitex-v1.10.sif", 20)
        _put(folder / "scitex-v2.0.sif", 30)
        return folder

    def test_goes_to_the_next_lower_version(self, copied):
        # Arrange
        (copied / "current.sif").symlink_to("scitex-v2.0.sif")
        # Act
        previous = ver.rollback(copied)
        # Assert
        assert previous == "1.10"

    def test_never_goes_forward(self, copied):
        # Arrange
        (copied / "current.sif").symlink_to("scitex-v1.9.sif")
        refused = pytest.raises(RuntimeError, match="No older version")
        # Act
        # Assert
        with refused:
            ver.rollback(copied)

    def test_release_candidate_comes_before_its_release(self, copied):
        # Arrange
        _put(copied / "scitex-v2.0rc1.sif", 5)
        (copied / "current.sif").symlink_to("scitex-v2.0.sif")
        # Act
        previous = ver.rollback(copied)
        # Assert
        assert previous == "2.0rc1"


# EOF

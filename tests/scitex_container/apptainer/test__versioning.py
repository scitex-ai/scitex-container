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


# EOF

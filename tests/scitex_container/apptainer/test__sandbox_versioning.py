#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__sandbox_versioning.py
"""Tests for scitex_container.apptainer._sandbox_versioning, with real files."""

from __future__ import annotations

import os

import pytest

from scitex_container.apptainer import _sandbox_versioning as sv


def _put(path, age):
    path.write_text(path.name)
    stamp = path.stat().st_mtime - age
    os.utime(path, (stamp, stamp))
    return path


@pytest.fixture
def images(tmp_path):
    """Three versions (the oldest is active), a base image and a foreign image."""
    folder = tmp_path / "containers"
    folder.mkdir()
    _put(folder / "scitex-v1.0.sif", 30)
    _put(folder / "scitex-v2.0.sif", 20)
    _put(folder / "scitex-v3.0.sif", 10)
    _put(folder / "scitex-base-v1.sif", 40)
    _put(folder / "other-project.sif", 40)
    (folder / "current.sif").symlink_to("scitex-v1.0.sif")
    return folder


class TestCleanupSifs:
    """Only versioned images that nothing uses may go."""

    def test_active_image_is_kept(self, images):
        # Arrange
        # Act
        sv.cleanup_sifs(images, keep=1)
        # Assert
        assert (images / "scitex-v1.0.sif").exists()

    def test_link_to_the_active_image_is_kept(self, images):
        # Arrange
        # Act
        sv.cleanup_sifs(images)
        # Assert
        assert (images / "current.sif").is_symlink()

    def test_base_image_is_kept(self, images):
        # Arrange
        # Act
        sv.cleanup_sifs(images)
        # Assert
        assert (images / "scitex-base-v1.sif").exists()

    def test_foreign_image_is_kept(self, images):
        # Arrange
        # Act
        sv.cleanup_sifs(images)
        # Assert
        assert (images / "other-project.sif").exists()

    def test_foreign_backup_is_kept(self, images):
        # Arrange
        foreign = _put(images / "other-project.sif.old", 40)
        # Act
        sv.cleanup_sifs(images)
        # Assert
        assert foreign.exists()

    def test_image_with_a_link_one_folder_higher_is_kept(self, images):
        # Arrange
        (images.parent / "live.sif").symlink_to("containers/scitex-v2.0.sif")
        # Act
        sv.cleanup_sifs(images)
        # Assert
        assert (images / "scitex-v2.0.sif").exists()

    def test_unused_versions_and_own_backups_go(self, images):
        # Arrange
        _put(images / "scitex-v1.0.sif.old", 40)
        # Act
        removed = sv.cleanup_sifs(images, keep=1)
        # Assert
        assert sorted(p.name for p in removed) == [
            "scitex-v1.0.sif.old",
            "scitex-v2.0.sif",
        ]

    def test_negative_keep_is_refused(self, images):
        # Arrange
        refused = pytest.raises(ValueError, match="keep")
        # Act
        # Assert
        with refused:
            sv.cleanup_sifs(images, keep=-1)


# EOF

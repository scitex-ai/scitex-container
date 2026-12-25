#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__verify.py
"""Tests for scitex_container.apptainer._verify, with a stand-in apptainer."""

from __future__ import annotations

import os

import pytest

from scitex_container.apptainer import _verify

# Answers like an image that holds one pip and one dpkg package.
_APPTAINER = """#!/bin/sh
case "$*" in
  *"command -v npm"*) echo absent;;
  *"command -v"*) echo /usr/bin/pip;;
  *freeze*) echo numpy==2.1.0;;
  *dpkg-query*) echo bash=5.2;;
  *) exit 1;;
esac
"""

_LOCK = """# scitex-container lock
[metadata]
[pip]
numpy=={numpy}
[dpkg]
bash=5.2
[node]
"""


@pytest.fixture
def sif(tmp_path):
    """A built image behind its boot link, with a stand-in apptainer on PATH."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "apptainer").write_text(_APPTAINER)
    (bindir / "apptainer").chmod(0o755)
    folder = tmp_path / "containers" / "base"
    folder.mkdir(parents=True)
    (folder / "base-2026-1225-000000.sif").write_text("image")
    (folder / "base.sif").symlink_to("base-2026-1225-000000.sif")
    saved = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{bindir}{os.pathsep}{saved}"
    try:
        yield folder / "base.sif"
    finally:
        os.environ["PATH"] = saved


def _write_lock(sif, numpy):
    lock = sif.resolve().with_suffix(".lock")
    lock.write_text(_LOCK.format(numpy=numpy))


class TestOverall:
    """``pass`` needs at least one check that was really made."""

    def test_nothing_checked_is_not_a_pass(self, sif):
        # Arrange
        # Act
        result = _verify.verify(sif)
        # Assert
        assert result["overall"] == "not-checked"

    def test_missing_image_fails(self, tmp_path):
        # Arrange
        # Act
        result = _verify.verify(tmp_path / "none.sif")
        # Assert
        assert result["overall"] == "fail"

    def test_lock_of_the_build_is_used(self, sif):
        # Arrange
        _write_lock(sif, numpy="2.1.0")
        # Act
        result = _verify.verify(sif)
        # Assert
        assert (result["pip_lock"]["status"], result["overall"]) == ("pass", "pass")

    def test_other_package_version_fails(self, sif):
        # Arrange
        _write_lock(sif, numpy="1.0.0")
        # Act
        result = _verify.verify(sif)
        # Assert
        assert (result["pip_lock"]["status"], result["overall"]) == ("fail", "fail")

    def test_separate_pip_list_still_counts(self, sif):
        # Arrange
        (sif.parent / "requirements-lock.txt").write_text("numpy==2.1.0\n")
        # Act
        result = _verify.verify(sif)
        # Assert
        assert result["overall"] == "pass"


# EOF

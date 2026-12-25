#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__sandbox.py
"""Tests for scitex_container.apptainer._sandbox, with a stand-in apptainer."""

from __future__ import annotations

import os

import pytest

from scitex_container.apptainer import _sandbox

# `build --sandbox --fakeroot FOLDER SOURCE`: makes the folder.
_APPTAINER = """#!/usr/bin/env bash
mkdir -p "${@: -2:1}"
"""


@pytest.fixture
def containers(tmp_path):
    """A containers folder with an image, and a stand-in apptainer on PATH."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "apptainer").write_text(_APPTAINER)
    (bindir / "apptainer").chmod(0o755)
    folder = tmp_path / "containers"
    folder.mkdir()
    (folder / "base.sif").write_text("image")
    saved = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{bindir}{os.pathsep}{saved}"
    try:
        yield folder
    finally:
        os.environ["PATH"] = saved


class TestCurrentSandboxLink:
    """``current-sandbox`` leads to the sandbox, wherever that was put."""

    def test_sandbox_in_another_folder_is_reached(self, containers, tmp_path):
        # Arrange
        elsewhere = tmp_path / "elsewhere" / "box"
        # Act
        _sandbox.create(containers / "base.sif", output_dir=elsewhere)
        # Assert
        assert (containers / "current-sandbox").resolve() == elsewhere.resolve()

    def test_relative_output_folder_is_reached(self, containers, tmp_path):
        # Arrange
        saved = os.getcwd()
        os.chdir(tmp_path)
        # Act
        try:
            _sandbox.create(containers / "base.sif", output_dir="box")
        finally:
            os.chdir(saved)
        # Assert
        assert (containers / "current-sandbox").resolve() == (
            tmp_path / "box"
        ).resolve()

    def test_sandbox_beside_the_link_keeps_a_short_target(self, containers):
        # Arrange
        # Act
        sandbox = _sandbox.create(containers / "base.sif")
        # Assert
        assert os.readlink(containers / "current-sandbox") == sandbox.name


# EOF

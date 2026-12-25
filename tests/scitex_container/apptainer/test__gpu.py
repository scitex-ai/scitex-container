#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__gpu.py
"""Tests for the ``gpu`` option of the Apptainer command builders."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from scitex_container.apptainer import (
    build_exec_args,
    build_instance_start_script,
    build_srun_command,
)
from scitex_container.apptainer._gpu import gpu_flags

_ARGS = dict(
    container_path="/opt/img/scitex.sif",
    username="alice",
    host_user_dir=Path("/srv/users/alice"),
    host_project_dir=Path("/srv/users/alice/proj"),
    project_slug="demo",
)
_OFF = ["--nv=false", "--rocm=false", "--no-nv", "--no-rocm"]


def _words(**kwargs) -> list[str]:
    """The start command of an instance, as words."""
    script = build_instance_start_script(**_ARGS, instance_name="job-1", **kwargs)
    line = next(x for x in script.splitlines() if "apptainer instance start" in x)
    return line.split()


def _exec(**kwargs) -> list[str]:
    return build_exec_args(**_ARGS, **kwargs)


def _srun(**kwargs) -> list[str]:
    return build_srun_command(**_ARGS, **kwargs)


_ALL = pytest.mark.parametrize("builder", [_exec, _srun, _words])
_NETWORKS = pytest.mark.parametrize("network", ["host", "none"])


@_NETWORKS
@_ALL
def test_no_gpu_is_the_default_and_is_said_with_flags(builder, network):
    # Arrange
    # Act
    result = builder(network=network)
    # Assert
    assert [x for x in result if x in ("--nv", *_OFF)] == _OFF


@_NETWORKS
@_ALL
def test_gpu_gives_the_nvidia_flag_and_none_of_the_others(builder, network):
    # Arrange
    # Act
    result = builder(network=network, gpu=True)
    # Assert
    assert [x for x in result if x in ("--nv", *_OFF)] == ["--nv"]


@_ALL
def test_gpu_changes_nothing_else(builder):
    # Arrange
    without = [x for x in builder(network="none") if x not in _OFF]
    # Act
    result = [x for x in builder(network="none", gpu=True) if x != "--nv"]
    # Assert
    assert result == without


@pytest.mark.parametrize("value", ["none", 1, None])
def test_anything_but_true_or_false_is_refused(value):
    # Arrange
    # Act
    # Assert
    with pytest.raises(TypeError, match="gpu must be True or False"):
        gpu_flags(value)


_REAL = pytest.mark.skipif(not shutil.which("apptainer"), reason="needs apptainer")


def _apptainer_says(flags: list[str], variable: str) -> str:
    """Debug output of an exec that ends at the missing image, after the flags are settled."""
    return subprocess.run(
        ["apptainer", "--debug", "exec", *flags, "/no/such.sif", "true"],
        env={**os.environ, variable: "1"},
        capture_output=True,
        text=True,
    ).stderr


@_REAL
@pytest.mark.parametrize("gpu", [True, False])
def test_apptainer_knows_the_flags(gpu):
    # Arrange
    flags = gpu_flags(gpu)
    # Act
    said = _apptainer_says(flags, "UNRELATED")
    # Assert
    assert "unknown flag" not in said


@_REAL
@pytest.mark.parametrize("vendor", ["nv", "rocm"])
def test_control_the_environment_alone_turns_the_gpu_on(vendor):
    # Arrange
    flags: list[str] = []
    # Act
    said = _apptainer_says(flags, f"APPTAINER_{vendor.upper()}")
    # Assert
    assert f"Updated flag '{vendor}' value to: true" in said


@_REAL
@pytest.mark.parametrize("vendor", ["nv", "rocm"])
def test_no_gpu_wins_over_the_environment(vendor):
    # Arrange
    flags = gpu_flags(False)
    # Act
    said = _apptainer_says(flags, f"APPTAINER_{vendor.upper()}")
    # Assert
    assert f"Updated flag '{vendor}'" not in said


# EOF

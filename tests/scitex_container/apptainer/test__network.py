#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__network.py
"""Tests for scitex_container.apptainer._network that need no Apptainer.

The behaviour of real instances is covered by
``tests/e2e/test_network_none_instance.py``.
"""

from __future__ import annotations

import inspect
import json
import os
import subprocess
from pathlib import Path

import pytest

import scitex_container
from scitex_container.apptainer import (
    NETWORK_POLICIES,
    _network,
    build_exec_args,
    build_instance_start_script,
    build_srun_command,
)

# Output of these builders on develop at 0128c8b, before `network` existed, plus the
# flags that `gpu=False` has added to every command since.
_GOLDEN = Path(__file__).parent / "data" / "host_network"
_PROJECT_ROOT = Path("/home/alice") / "proj"
_NONE_FLAGS = ["--net", "--network", "none", "--dns", "127.0.0.1"]
_ARGS = dict(
    container_path="/opt/img/scitex.sif",
    username="alice",
    host_user_dir=Path("/srv/users/alice"),
    host_project_dir=Path("/srv/users/alice/my proj"),
    project_slug="demo",
    dev_repos=[{"name": "tool", "host_path": "/src/tool"}],
    host_mounts=[{"host_path": "/scratch", "container_path": "/scratch", "mode": "rw"}],
    overlay_path="/srv/ov.img",
    fakeroot=True,
)


def _golden(name: str) -> str:
    return (_GOLDEN / name).read_text().replace("@PROJECT_ROOT@", str(_PROJECT_ROOT))


def _script(**kwargs) -> str:
    return build_instance_start_script(
        **{**_ARGS, "instance_name": "scitex-alice-demo", **kwargs}
    )


@pytest.mark.parametrize("extra", [{}, {"network": "host"}])
def test_default_exec_args_are_unchanged(extra):
    # Arrange
    expected = json.loads(_golden("exec_args.json"))
    # Act
    result = build_exec_args(**_ARGS, **extra)
    # Assert
    assert result == expected


@pytest.mark.parametrize("extra", [{}, {"network": "host"}])
def test_default_start_script_is_byte_identical(extra):
    # Arrange
    expected = _golden("start_script.expected").encode()
    # Act
    result = _script(**extra).encode()
    # Assert
    assert result == expected


@pytest.mark.parametrize("extra", [{}, {"network": "host"}])
def test_default_srun_command_is_unchanged(extra):
    # Arrange
    expected = json.loads(_golden("srun_command.json"))
    # Act
    result = build_srun_command(**_ARGS, **extra)
    # Assert
    assert result == expected


def test_none_reaches_the_container_of_the_srun_command():
    # Arrange
    inner = build_exec_args(**_ARGS, network="none")
    # Act
    result = build_srun_command(**_ARGS, network="none")
    # Assert
    assert result[result.index("apptainer") :][: len(inner)] == inner


def test_none_adds_only_the_network_flags_to_exec_args():
    # Arrange
    result = build_exec_args(**_ARGS, network="none")
    at = result.index("--net")
    # Act
    rest = result[:at] + result[at + len(_NONE_FLAGS) :]
    # Assert
    assert (result[at : at + len(_NONE_FLAGS)], rest) == (
        _NONE_FLAGS,
        build_exec_args(**_ARGS),
    )


def test_none_start_command_differs_only_by_the_network_flags():
    # Arrange
    def command(script: str) -> str:
        line = next(x for x in script.splitlines() if "apptainer instance start" in x)
        return line.split("instance start ")[1].split(" /opt/img/scitex.sif")[0]

    # Act
    result = command(_script(network="none"))
    # Assert
    assert result.replace(" ".join(_NONE_FLAGS) + " ", "") == command(_script())


@pytest.mark.parametrize("builder", [build_exec_args, build_srun_command, _script])
@pytest.mark.parametrize("value", ["bridge", "None", "", None])
def test_unknown_policy_raises_and_names_the_allowed_ones(builder, value):
    # Arrange
    args = {} if builder is _script else _ARGS
    # Act
    # Assert
    with pytest.raises(ValueError, match="allowed: 'host', 'none'"):
        builder(**args, network=value)


@pytest.mark.parametrize("name", ["../x", "a b", "-x", ""])
def test_none_refuses_an_unsafe_instance_name(name):
    # Arrange
    # Act
    # Assert
    with pytest.raises(ValueError, match="invalid instance name"):
        _script(network="none", instance_name=name)


def test_none_script_is_valid_bash():
    # Arrange
    script = _script(network="none")
    # Act
    result = subprocess.run(["bash", "-n"], input=script, text=True)
    # Assert
    assert result.returncode == 0


def test_policies_are_exported_from_the_package():
    # Arrange
    # Act
    policies = scitex_container.NETWORK_POLICIES
    # Assert
    assert policies == NETWORK_POLICIES == ("host", "none")


def test_inside_check_does_not_use_sysfs():
    # Arrange
    # Act
    check = _network._INSIDE_CHECK
    # Assert
    assert "/sys/" not in check


def test_inside_check_refuses_the_network_of_the_host():
    # Arrange
    host = os.readlink("/proc/self/ns/net")
    # Act
    result = subprocess.run(
        ["/bin/sh", "-c", _network._INSIDE_CHECK, "sh", host],
        capture_output=True,
        text=True,
    )
    # Assert
    assert result.returncode == 1 and result.stdout.startswith("SCITEX_NET_FAIL ")


def test_status_docs_name_every_reported_field():
    # Arrange
    fields = _network._describe("no-such-instance", None)
    # Act
    doc = inspect.getdoc(_network.instance_network_status)
    # Assert
    assert [f for f in fields if f"``{f}``" not in doc] == []


def test_instance_without_a_record_is_unknown():
    # Arrange
    # Act
    status = _network._describe("no-such-instance", 1)
    # Assert
    assert (status["requested"], status["verified"]) == ("unknown", False)


# EOF

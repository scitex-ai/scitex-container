"""The forward-port command: dry run and refusals (a real instance: see tests/e2e)."""

from __future__ import annotations

from click.testing import CliRunner
from scitex_container._cli import main


def test_dry_run_names_address_and_socket():
    # Arrange
    command = ["forward-port", "job-1", "/x/server.sock", "--port", "8000", "--dry-run"]
    # Act
    result = CliRunner().invoke(main, command)
    # Assert
    assert "127.0.0.1:8000 on to /x/server.sock" in result.output


def test_refusal_is_one_plain_line():
    # Arrange
    command = ["forward-port", "job-1", "server.sock"]
    # Act
    result = CliRunner().invoke(main, command)
    # Assert
    assert result.output == "Error: the socket needs a full path: server.sock\n"


def test_refusal_exits_with_an_error():
    # Arrange
    command = ["forward-port", "job-1", "server.sock"]
    # Act
    result = CliRunner().invoke(main, command)
    # Assert
    assert result.exit_code == 1


# EOF

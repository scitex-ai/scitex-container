#!/usr/bin/env python3
# File: src/scitex_container/_cli/_forward_port.py
"""CLI forward-port command: one opening into an instance without a network."""

from __future__ import annotations

import click


@click.command("forward-port")
@click.argument("instance")
@click.argument("socket_path", type=click.Path())
@click.option(
    "--port", type=click.IntRange(0, 65_535), default=0, help="0 takes a free one."
)
@click.option(
    "--host",
    default="127.0.0.1",
    show_default=True,
    help="Address to listen on. The default is reachable from this machine only.",
)
@click.option(
    "--dry-run", is_flag=True, help="Print the planned action without executing."
)
@click.option(
    "-y", "--yes", is_flag=True, help="Skip interactive confirmation prompts."
)
def forward_port_cmd(
    instance: str, socket_path: str, port: int, host: str, dry_run: bool, yes: bool
) -> None:
    """Pass a TCP port on to the Unix socket of a server inside INSTANCE.

    For an instance started with network="none". Runs until the instance ends.
    SOCKET_PATH is the socket as seen outside the instance; its folder must be
    private (0700) and yours. The server itself has to ask for a key: whoever
    can reach the port reaches the server.

    \b
    Example:
      $ scitex-container forward-port job-1 /scratch/me/job-1/server.sock
      $ scitex-container forward-port job-1 /scratch/me/job-1/server.sock --port 8000
    """
    from scitex_container.apptainer import forward_port
    from scitex_container.apptainer._forward_port import is_wider_than_this_machine

    if dry_run:
        click.echo(
            f"[dry-run] would pass {host}:{port or '<free port>'} on to {socket_path} "
            f"until instance {instance} ends"
        )
        return
    _ = yes

    def announce(address: str, taken: int) -> None:
        if is_wider_than_this_machine(address):
            click.echo(
                f"warning: other machines can connect to {address}:{taken}", err=True
            )
        shown = f"[{address}]" if ":" in address else address
        click.echo(f"FORWARDING {shown}:{taken}")

    try:
        forward_port(instance, socket_path, host=host, port=port, on_listening=announce)
    except (ValueError, RuntimeError, OSError) as error:
        raise click.ClickException(str(error)) from error
    except KeyboardInterrupt:
        return
    click.echo(f"INSTANCE_STOPPED {instance}")


# EOF

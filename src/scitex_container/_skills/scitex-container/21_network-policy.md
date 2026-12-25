---
description: |
  [TOPIC] Network policy — network="host" | "none"
  [DETAILS] Start an Apptainer session without network, how the start is checked, how to read its status, and what "none" does not protect.
tags: [scitex-container-network-policy]
---

# Network Policy

`build_exec_args()`, `build_srun_command()` and `build_instance_start_script()`
take `network="host"` (default) or `network="none"`. Any other value raises
`ValueError`.

| Policy | Effect |
|--------|--------|
| `"host"` | The session shares the host's network. Output is the same as before the option existed. |
| `"none"` | Adds `--net --network none --dns 127.0.0.1`. Only loopback, no name lookup. No root needed. |

Binds, environment and containment flags are the same for both.

## Refuse when the installed version is too old

```python
import scitex_container

policies = getattr(scitex_container, "NETWORK_POLICIES", ())
if "none" not in policies:
    raise RuntimeError("this scitex-container cannot start without network")
```

## Start an instance

```python
from scitex_container.apptainer import build_instance_start_script

script = build_instance_start_script(..., instance_name="job-1", network="none")
```

Before it prints `INSTANCE_READY`, the script checks, without contacting the
internet, that inside the started instance:

1. `/proc/net/dev` lists only `lo`;
2. the network namespace differs from the host's;
3. no known name-resolver socket of the host is present (systemd-resolved,
   nscd, D-Bus system bus, Avahi).

The image answers these questions itself, so the host also looks at the
instance's network namespace and refuses if it is the host's own, differs from
the answer, or cannot be read. An image that lies about point 1 or 3 is not
caught; use images you trust.

The image must supply `/bin/sh` and `readlink`. If any check fails or cannot
run, the script prints one line, stops the instance and exits with code 1:

```text
INSTANCE_FAILED: network=none was not confirmed: the image has no readlink, which the check needs
```

There is no fallback to the host network.

**Treat an instance as sealed only after `INSTANCE_READY`.** If the script is
killed with SIGKILL between the start and the end of the check, it cannot clean
up, and an unchecked instance may keep running under that name.

`apptainer exec instance://NAME`, with no network flags, joins the instance's
network. If the instance is gone, the exec fails; it does not start a new
container. 
**`build_exec_args()` and `build_srun_command()` make no check.** With
`network="none"` they pass the flags to a container of their own and nothing
confirms the result. Where that matters, start an instance and exec into it.

## Reach a server inside

An instance with `network="none"` has no port that anybody could connect to. Let
the server listen on a Unix socket in a bound folder and pass a port on to it:

```bash
mkdir -m 700 /scratch/me/job-1        # bound into the instance, e.g. as /door
# inside: the server listens on /door/server.sock
scitex-container forward-port job-1 /scratch/me/job-1/server.sock --port 8000
# FORWARDING 127.0.0.1:8000
```

In Python: `forward_port("job-1", "/scratch/me/job-1/server.sock", port=8000)`.
It blocks until the instance ends, then removes the socket file.

- The target is that one socket. Nothing in a connection can choose another.
- The instance gets no way out; connections are only opened from outside.
- The folder must be private (0700) and yours, and the socket yours; otherwise
  it refuses. The path may have at most 107 bytes.
- It asks for no password. Every user of the machine can reach 127.0.0.1, so
  **the server itself must ask for a key.** `--host` with another address lets
  other machines connect, and a warning says so.
- The server may start later: until then a client sees its connection closed.

## Read the status

```python
from scitex_container.apptainer import instance_network_status

instance_network_status("job-1")
# {"instance": "job-1", "running": True, "requested": "none", "verified": True,
#  "checked_at": "2026-12-22T08:00:00Z", "checks": [...],
#  "scope": "checked once at instance start; says nothing about later",
#  "reason": None}
```

Call it on the same host and as the same user as the instance.
`list_instance_network_status()` covers all running instances, and
`scitex-container show-status --json` has them under `instances`.

- `verified` describes the check at start (`checked_at`), nothing later.
- An instance started without `network="none"` reads `requested: "unknown"`,
  because nobody recorded or checked its network.
- After a refused start, `reason` keeps the text of the failure line.

The record is a file under
`$SCITEX_DIR/container/runtime/instance-network/<host>/` (default
`~/.scitex`). It is a report, not a protection: the same user can edit it.

## What `"none"` does not do

- **Files stay readable.** Everything reachable through binds can be read, and
  written where the bind allows it.
- **Processes outside the instance are not affected.** They keep their network
  and can send whatever the instance writes to a bound folder.
- **Unix sockets in bound folders still connect.** A socket file ignores
  network namespaces, so a program listening outside can act as a way out. Do
  not bind folders that hold sockets, such as `/run`, an SSH agent or Docker.
- **A GPU is no part of the network.** With `gpu=True` the instance also gets the
  host's NVIDIA device files and driver libraries. `network="none"` does not
  cover them and the start check does not look at them; what other processes on
  the same GPU leave behind is up to the driver.

`--dns 127.0.0.1` exists because of such sockets. On hosts with
systemd-resolved, Apptainer mounts the resolver's socket folder
`/run/systemd/resolve` into every container, even with `--containall`, and that
socket resolves names for an instance that has no network.

## `--contain` and `--containall`

The builders use `--containall`, for both policies. `--contain` gives the
container a minimal `/dev` and its own `/tmp` and home instead of the host's.
`--containall` does that and also separates processes (PID namespace), IPC and
the environment, so the container neither sees the host's processes nor inherits
the caller's variables. Neither one touches the network.

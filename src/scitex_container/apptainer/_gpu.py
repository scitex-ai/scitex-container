#!/usr/bin/env python3
# File: src/scitex_container/apptainer/_gpu.py
"""GPU access of Apptainer sessions: none (default), or the host's NVIDIA GPUs.

Apptainer also takes the choice from two other places, and each needs its own
answer, or "no GPU" would not hold:

- the caller's environment (``APPTAINER_NV=1``, ``APPTAINER_ROCM=1``):
  overruled by ``--nv=false`` and ``--rocm=false``, but NOT by ``--no-nv``
  (tried with Apptainer 1.5.5);
- the site's configuration (``always use nv = yes``): overruled by ``--no-nv``
  and ``--no-rocm``, which Apptainer accepts although its help omits them.
"""

from __future__ import annotations

_ON = ("--nv",)
_OFF = ("--nv=false", "--rocm=false", "--no-nv", "--no-rocm")


def gpu_flags(gpu: bool) -> list[str]:
    """Return the Apptainer flags for ``gpu``."""
    if not isinstance(gpu, bool):
        raise TypeError(f"gpu must be True or False, got {gpu!r}")
    return list(_ON if gpu else _OFF)


# EOF

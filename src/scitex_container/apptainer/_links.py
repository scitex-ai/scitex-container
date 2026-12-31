#!/usr/bin/env python3
# File: src/scitex_container/apptainer/_links.py
"""Which files do links point to? Asked before anything is deleted.

Every clean-up in this package keeps what a link points to. A link can stand
beside the image (``<layer>/<layer>.sif``), one folder higher (``<layer>.sif``)
or one folder lower, and it can lead to another link. Every step counts as in use.
"""

from __future__ import annotations

import os
from pathlib import Path

#: Same limit as the kernel: more steps than this are a circle.
_MAX_STEPS = 40


def _place(path: Path) -> Path:
    """``path`` with a real folder, but without following ``path`` itself."""
    return path.parent.resolve() / path.name


def link_steps(link: Path) -> list[Path]:
    """Every path that ``link`` leads over, the end included.

    Empty when ``link`` is not a link.
    """
    steps: list[Path] = []
    here = link
    while here.is_symlink() and len(steps) < _MAX_STEPS:
        here = _place(here.parent / os.readlink(here))
        steps.append(here)
    return steps


def linked_paths(folder: str | Path) -> dict[Path, Path]:
    """Map each path that a link points to, to one link that does.

    Looks at the links in ``folder``, in the folder above it and in the folders
    directly inside it. If ``folder`` is reached over a link, the folder above
    its real place counts too. A folder that does not exist has no links. One that
    cannot be listed raises ``OSError``: without knowing the links nothing may be
    deleted.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return {}
    real = folder.resolve()
    inside = [p for p in sorted(real.iterdir()) if p.is_dir() and not p.is_symlink()]
    found: dict[Path, Path] = {}
    # Folders inside come last: of two links to one path, the outer one is kept.
    for place in [real, real.parent, folder.absolute().parent, *inside]:
        for entry in place.iterdir():
            if entry.is_symlink():
                for step in link_steps(entry):
                    found.setdefault(step, entry)
    return found


def link_to(path: str | Path, linked: dict[Path, Path]) -> Path | None:
    """The link that points to ``path`` (from ``linked_paths``), or None."""
    return linked.get(_place(Path(path)))


def link_into(folder: str | Path, linked: dict[Path, Path]) -> Path | None:
    """The link from outside that points to ``folder`` or into it, or None."""
    folder = _place(Path(folder))
    for target, link in linked.items():
        if target.is_relative_to(folder) and not _place(link).is_relative_to(folder):
            return link
    return None


# EOF

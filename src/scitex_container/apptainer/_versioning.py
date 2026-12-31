#!/usr/bin/env python3
# Timestamp: "2026-02-25"
# File: src/scitex_container/apptainer/_versioning.py
"""Container version management: list, switch, rollback, deploy, cleanup.

Supports both SIF images (scitex-v*.sif) and sandbox directories
(sandbox-YYYYMMDD_HHMMSS/).
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

import scitex_logging as slogging

from scitex_container._compat import supports_return_as

from ._links import link_steps, link_to, linked_paths

logger = slogging.getLogger(__name__)

_VERSION_RE = re.compile(r"^scitex-v(.+)\.sif$")
_BASE_RE = re.compile(r"^scitex-base-v(\d+)\.sif$")
_SANDBOX_RE = re.compile(r"^sandbox-(\d{8}_\d{6})$")


def _human_size(nbytes: int) -> str:
    """Convert bytes to human-readable size."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(nbytes) < 1024:
            return f"{nbytes:.1f} {unit}"
        nbytes /= 1024
    return f"{nbytes:.1f} PB"


def _parse_version(path: Path) -> str | None:
    """Extract version string from a scitex-v*.sif filename."""
    m = _VERSION_RE.match(path.name)
    return m.group(1) if m else None


def _version_key(version: str) -> tuple:
    """Sort key: 1.9 < 1.10 < 2.0rc1 < 2.0 < 2.0-2."""
    release, rest = re.match(r"(\d+(?:\.\d+)*)?(.*)", version).groups()
    before = re.match(r"[-_.]?(dev|a|b|c|alpha|beta|pre|preview|rc)\d*\b", rest)
    parts = [
        (int(n), "") if n else (-1, t) for n, t in re.findall(r"(\d+)|(\D+)", rest)
    ]
    return [int(n) for n in (release or "0").split(".")], not before, parts


def _versioned_sifs(containers_dir: Path) -> list[Path]:
    """Return scitex-v*.sif paths sorted by modification time (newest first)."""
    sifs = [
        p
        for p in containers_dir.glob("scitex-v*.sif")
        if _VERSION_RE.match(p.name) and p.is_file()
    ]
    sifs.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return sifs


@supports_return_as
def list_versions(containers_dir: Path) -> list[dict]:
    """List all versioned SIFs with metadata.

    Parameters
    ----------
    containers_dir : Path
        Directory containing SIF files.

    Returns
    -------
    list[dict]
        Each dict contains keys: version, path, size, date, active.
        Sorted by modification time (newest first).
    """
    containers_dir = Path(containers_dir)
    active = get_active_version(containers_dir)
    results = []

    for sif in _versioned_sifs(containers_dir):
        version = _parse_version(sif)
        if version is None:
            continue
        stat = sif.stat()
        results.append(
            {
                "version": version,
                "path": str(sif),
                "size": _human_size(stat.st_size),
                "date": datetime.fromtimestamp(stat.st_mtime).strftime(
                    "%Y-%m-%d %H:%M"
                ),
                "active": version == active,
            }
        )

    return results


@supports_return_as
def get_active_version(containers_dir: Path) -> str | None:
    """Read current.sif symlink to determine active version.

    Parameters
    ----------
    containers_dir : Path
        Directory containing the current.sif symlink.

    Returns
    -------
    str or None
        Version string of the active SIF, or None if no symlink exists
        or it does not point to a valid versioned SIF.
    """
    containers_dir = Path(containers_dir)
    link = containers_dir / "current.sif"

    if not link.is_symlink():
        return None

    # The version file can itself be a link into another store, so the last step
    # alone does not tell the version.
    for step in link_steps(link):
        version = _parse_version(step)
        if version is not None:
            return version
    return None


@supports_return_as
def switch_version(
    version: str,
    containers_dir: Path,
    use_sudo: bool = False,
) -> None:
    """Atomically switch current.sif symlink to scitex-v{version}.sif.

    Uses ``ln -sf`` to create a temporary symlink, then ``mv -Tf`` for an
    atomic rename on the same filesystem.

    Parameters
    ----------
    version : str
        Target version string (e.g. "2.19.5").
    containers_dir : Path
        Directory containing SIF files.
    use_sudo : bool
        If True, run ln/mv via sudo (needed for /opt/scitex paths).

    Raises
    ------
    FileNotFoundError
        If the target SIF does not exist.
    RuntimeError
        If the symlink switch fails.
    """
    containers_dir = Path(containers_dir)
    target_name = f"scitex-v{version}.sif"
    target_path = containers_dir / target_name
    link_path = containers_dir / "current.sif"

    if not target_path.exists():
        raise FileNotFoundError(f"Version {version} not found: {target_path}")

    tmp_link = containers_dir / f".current.sif.tmp.{id(version)}"
    prefix = ["sudo"] if use_sudo else []

    try:
        subprocess.run(
            [*prefix, "ln", "-sf", target_name, str(tmp_link)],
            check=True,
        )
        subprocess.run(
            [*prefix, "mv", "-Tf", str(tmp_link), str(link_path)],
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        tmp_link.unlink(missing_ok=True)
        raise RuntimeError(f"Failed to switch to version {version}: {exc}") from exc

    logger.info("Switched to version %s", version)


@supports_return_as
def rollback(
    containers_dir: Path,
    use_sudo: bool = False,
) -> str:
    """Switch to the next lower version than the current one.

    The version number decides, not the file date: a copy or a restore gives
    old images new dates.

    Parameters
    ----------
    containers_dir : Path
        Directory containing SIF files.
    use_sudo : bool
        If True, run symlink commands via sudo.

    Returns
    -------
    str
        Version string that is now active after rollback.

    Raises
    ------
    RuntimeError
        If there is no current version or no previous version to roll back to.
    """
    containers_dir = Path(containers_dir)
    active = get_active_version(containers_dir)

    if active is None:
        raise RuntimeError("No active version found; cannot rollback")

    sifs = _versioned_sifs(containers_dir)
    versions = sorted((_parse_version(s) for s in sifs), key=_version_key, reverse=True)

    try:
        idx = versions.index(active)
    except ValueError:
        raise RuntimeError(f"Active version {active} not found in directory")

    if idx + 1 >= len(versions):
        raise RuntimeError(
            f"No older version available to roll back to (current: {active})"
        )

    previous = versions[idx + 1]
    logger.info("Rolling back from %s to %s", active, previous)
    switch_version(previous, containers_dir, use_sudo=use_sudo)
    return previous


_DEPLOY_COPY = """
set -euo pipefail
umask 022

# Walk from a trusted directory. Each next name is checked while its parent
# is still the working directory, so later operations use that directory.
cd /
if (( EUID == 0 )); then
    read -r owner mode <<< "$(stat -c '%u %a' .)"
    [[ $owner == 0 ]] && (( (8#$mode & 022) == 0 )) || exit 1
fi
remaining=${1#/}
while [[ -n $remaining ]]; do
    part=${remaining%%/*}
    remaining=${remaining#"$part"}
    remaining=${remaining#/}
    [[ -n $part && $part != . ]] || continue
    [[ $part != .. ]] || exit 1
    if [[ ! -e ./$part && ! -L ./$part ]]; then
        mkdir -- "./$part" || [[ -d ./$part ]]
    fi
    [[ -d ./$part && ! -L ./$part ]] || exit 1
    read -r owner mode <<< "$(stat -c '%u %a' -- "./$part")"
    [[ $owner == 0 || $owner == "$EUID" ]] || exit 1
    if [[ -z $remaining ]]; then
        [[ $owner == "$EUID" ]] && (( (8#$mode & 022) == 0 )) || exit 1
    else
        # A sticky system directory permits only the entry owner or the
        # directory owner to replace an entry, including /tmp.
        (( (8#$mode & 022) == 0 || (8#$mode & 01000) != 0 )) || exit 1
    fi
    cd -- "./$part"
done

stage=$(mktemp -d -- .scitex-deploy.XXXXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
cat > "$stage/image"
read -r digest _ < <(sha256sum -- "$stage/image")
[[ $digest == "$3" ]]
chmod -- "$4" "$stage/image"
mv -Tf -- "$stage/image" "./$2"
if [[ $5 == yes ]]; then
    ln -s -- "$2" "$stage/current.sif"
    mv -Tf -- "$stage/current.sif" ./current.sif
fi
"""


def _deploy_file(
    source: Path, target_dir: Path, *, activate: bool = False, use_sudo: bool = True
) -> None:
    """Copy one image, then replace its destination after checking the copy."""
    logger.info("Deploying %s to %s", source.name, target_dir)
    try:
        with source.open("rb", buffering=0) as image:
            digest = hashlib.sha256()
            while chunk := image.read(1024 * 1024):
                digest.update(chunk)
            image.seek(0)
            mode = os.fstat(image.fileno()).st_mode & 0o755
            prefix = ["sudo"] if use_sudo else []
            subprocess.run(
                [
                    *prefix,
                    "/bin/bash",
                    "-c",
                    _DEPLOY_COPY,
                    "scitex-container deploy",
                    os.path.abspath(target_dir),
                    source.name,
                    digest.hexdigest(),
                    f"{mode:o}",
                    "yes" if activate else "no",
                ],
                stdin=image,
                check=True,
            )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"Could not deploy {source.name} to {target_dir}") from exc


@supports_return_as
def deploy(
    source_dir: Path,
    target_dir: Path = Path("/opt/scitex/singularity"),
) -> None:
    """Copy active SIF and base SIF to target directory.

    Copies the currently active ``scitex-v*.sif`` and the latest
    ``scitex-base-v*.sif`` to *target_dir*, then recreates the
    ``current.sif`` symlink there. Uses sudo for the copy. An image that is
    already there stays in place until the new copy is complete and checked.
    The target must be owned by root and writable only by its owner.

    Parameters
    ----------
    source_dir : Path
        Directory containing the built SIF files.
    target_dir : Path
        Deployment target directory (default: /opt/scitex/singularity).

    Raises
    ------
    RuntimeError
        If no active version is set or copy fails.
    FileNotFoundError
        If the active SIF or base SIF is missing.
    """
    source_dir = Path(source_dir)
    target_dir = Path(target_dir)

    active = get_active_version(source_dir)
    if active is None:
        raise RuntimeError("No active version in source directory")

    active_sif = source_dir / f"scitex-v{active}.sif"
    if not active_sif.exists():
        raise FileNotFoundError(f"Active SIF not found: {active_sif}")

    base_sifs = sorted(
        (p for p in source_dir.glob("scitex-base-v*.sif") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    if base_sifs:
        _deploy_file(base_sifs[0], target_dir)

    _deploy_file(active_sif, target_dir, activate=True)
    logger.info("Deploy complete: version %s", active)


@supports_return_as
def cleanup(
    containers_dir: Path,
    keep: int = 3,
) -> list[Path]:
    """Remove old scitex-v*.sif files, keeping the N most recent.

    Never removes the active version, any other file that a link points to, or
    any ``scitex-base-v*.sif`` base images.

    Parameters
    ----------
    containers_dir : Path
        Directory containing SIF files.
    keep : int
        Number of most-recent versioned SIFs to keep (default: 3).

    Returns
    -------
    list[Path]
        Paths of removed SIF files.

    Raises
    ------
    ValueError
        If ``keep`` is negative.
    """
    if keep < 0:
        raise ValueError(f"keep must be 0 or more, not {keep}")
    containers_dir = Path(containers_dir)
    linked = linked_paths(containers_dir)
    sifs = _versioned_sifs(containers_dir)
    removed: list[Path] = []

    kept = 0
    for sif in sifs:
        link = link_to(sif, linked)
        if link is not None:
            logger.info("Kept %s: %s points to it", sif.name, link)
            continue

        if kept < keep:
            kept += 1
            continue

        logger.info("Removing old SIF: %s", sif.name)
        sif.unlink()
        removed.append(sif)

    return removed


# EOF

# Changelog

All notable changes to `scitex-container` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.7.0] - 2026-12-31

### Added

- **`scitex-container forward-port INSTANCE SOCKET`** and `forward_port()`: reach a server in a
  `network="none"` instance. A TCP port outside is passed on to one Unix socket in a private
  bound folder, and to nothing else. Listens on 127.0.0.1 unless `--host` is given, ends with
  the instance and removes the socket file.

### Fixed

- The tests leave coverage of child processes to coverage's own setting in
  `pyproject.toml` (`patch = ["subprocess"]`). Until now `tests/conftest.py` put a
  temporary `sitecustomize` on `PYTHONPATH` and overwrote `COVERAGE_PROCESS_START`
  and `COVERAGE_FILE` of the caller. The `.pth` file was already gone since 0.4.2.
- `sandbox purge-sifs` / `cleanup_sifs()` remove only versioned scitex images (`scitex-v*.sif`)
  and their backups, and never one that a link points to. Until now they also deleted the active
  image, base images and images of other projects, whatever `--keep` said, and `current.sif`.
- Two builds of one image that start in the same second no longer share a file name. Until now
  the clean-up after a failed build could delete the image that the other build had just
  published.
- Retention after a build keeps every build that a link points to, the inner boot link
  `<layer>/<layer>.sif` included. Until now only the top link counted, and the boot link could
  be left dangling. If the links cannot be read, nothing is removed and the log says so.
- `cleanup()` and `cleanup_sandboxes()` keep whatever a link points to, and `keep` below 0 is
  refused. Until now an active version behind a second link was not recognised and was deleted,
  and `--keep -1` deleted everything else.
- `deploy()` checks each image copy before replacing it and requires a root-owned
  deployment directory writable only by its owner. An interrupted copy leaves
  the previous image available.
- Source and wheel distributions omit generated Sphinx output. The online documentation
  remains available.
- `docker rebuild`, `restart` and `status` search only in `project_dir` when it is given. Until
  now a wrong or empty folder made them take the compose file of the current folder, so
  `restart` could stop another project.
- `rollback()` goes to the next lower version number and `rollback_sandbox()` to the sandbox
  built before. Until now the file date decided, so after a copy or a restore a roll-back could
  go to a newer version.
- `capture_lock()` raises an error when the image cannot be run, when `pip`, `dpkg-query` or
  `npm` in it fails, or when nothing is listed at all. Until now each of these gave an empty
  lock, and two empty locks counted as a verified, identical rebuild. `npm list` output is also
  kept when npm only complains about peer packages.
- `verify` says `not-checked` (exit code 1) when there was nothing to compare the image with.
  Until now it said `pass`. It also reads the lock that the build itself writes
  (`<name>-<ts>.lock`); it only knew the file names of `freeze`.
- `build`, `status` and `verify --def` compare the recipe with that of the image in use. Each
  build now records the hash of its recipe beside its image (`<name>-<ts>.def-hash`). Until now
  one hash per folder described the last build: after a roll-back `build` returned the old image
  as up to date, and `status` always asked for a rebuild.
- A sandbox whose rebuild failed is built again next time. Until now the hash of the build
  before it stayed, and the half-built folder was reported as up to date.
- `sandbox create` with an output folder elsewhere sets `current-sandbox` to its full path.
  Until now the link held only the folder name and led nowhere.

## [0.6.0] - 2026-12-23

### Added

- **GPU option for Apptainer sessions.** `build_exec_args()`, `build_srun_command()` and
  `build_instance_start_script()` accept `gpu=True` (`--nv`), also with `network="none"`.

### Changed

- Without `gpu=True` these builders now pass `--nv=false --rocm=false --no-nv --no-rocm`. A session gets no GPU by way of
  `APPTAINER_NV=1` in the caller's environment, or of the site's Apptainer configuration, any more;
  callers that relied on it pass `gpu=True`.

## [0.5.0] - 2026-12-22

### Added

- **Network policy for Apptainer sessions.** `build_exec_args()`,
  `build_srun_command()` and `build_instance_start_script()` accept `network="host"` (default, output
  unchanged) or `network="none"` (loopback only, no name lookup, no root
  needed). With `"none"` the start script checks the network of the started
  instance from inside and from the host; if that fails or cannot run, it stops the instance and exits
  non-zero without printing `INSTANCE_READY`.
- `NETWORK_POLICIES`, exported from the package, lists the supported policies,
  so a caller can refuse to start when `"none"` is missing.
- `instance_network_status()`, `list_instance_network_status()` and an
  `instances` section in `show-status` report the requested policy, whether it
  was verified at start, and when. Instances started without the option read
  `unknown`.

### Fixed

- Route Apptainer/Singularity temporary and cache storage deterministically:
  preserve explicit runtime overrides, promote an explicit `TMPDIR`, otherwise
  colocate build storage with the physical artifact filesystem, and preserve
  it through `sudo -E`. Reproducible replay now fails before launching when
  the selected temp filesystem cannot hold even the rough SIF lower bound.

## [0.4.3]

### Fixed

- **Reproducible Apptainer builds now publish safely to symlinked artifact
  stores on another filesystem.** Rough and verification builds are placed on
  the canonical artifact filesystem instead of filling the filesystem that
  hosts the logical store path. If a relocation still crosses devices, the
  completed SIF is copied to a destination-local temporary file, synced, and
  atomically published; a failed copy leaves the previous canonical SIF intact.

- **Only verified reproducible builds become active.** Stable boot symlinks are
  updated after round-trip verification succeeds, so a failed verification
  cannot expose an unverified image as the current version.

- **Locked replay preserves distribution packages as well as Python packages.**
  The generated definition installs the captured distro package set during the
  verification rebuild rather than silently replaying only pip dependencies.

- **The optional cross-package import gate now detects missing peer submodules.**
  It still skips an absent optional peer package, but fails when an installed
  peer no longer provides a required import path.

## [0.4.2]

### Changed

- **The test suite no longer writes anything into site-packages.** 0.4.1
  guarded the subprocess-coverage `.pth` so it stopped tracebacking; this
  removes the `.pth` mechanism altogether, because guarding it fixed the
  symptom and left the real defect standing.

  That defect: the shim was **machine-wide state produced as a side effect of
  collecting tests**, and the writer rewrote it whenever its content differed
  — idempotent with respect to its own text, but **not monotonic with respect
  to time**. Every checkout older than the fix is also a writer, so the rule
  was last-writer-wins. Measured 2026-08-12: a freshly fixed shim was reverted
  minutes later by a baseline checkout one commit behind, with no commit to
  blame and no error to read. A fix whose precondition is "nobody runs an old
  worktree" is not a fix — that condition is neither achievable nor checkable.

  Subprocess coverage is now **session-scoped**: a temp directory holding a
  `sitecustomize.py` is prepended to `PYTHONPATH` for the run and removed at
  interpreter exit. Children inherit it; nothing else on the machine is
  touched; there is no shared file for two checkouts to fight over.

  It is also a **no-op when `coverage` is not importable** — there is nothing
  to start, and putting a `sitecustomize` in front of every child process to
  accomplish nothing is the cost being removed. (Note `pytest-cov` 7.x ships
  no `.pth` of its own, so this shim *is* the subprocess-coverage mechanism;
  deleting it outright would have silently dropped child-process coverage
  rather than fixing anything.)

  The generated `sitecustomize` **chains to any `sitecustomize` it shadows**.
  Being first on `PYTHONPATH` puts it ahead of the stdlib directory, and
  Debian/Ubuntu ship `/etc/python3.12/sitecustomize.py` (it installs apport's
  crash handler). Shadowing that silently would have been a fresh instance of
  the same family of bug: something that stops working with no error.

### Note for operators

Machines that ran an older suite still carry a stale
`site-packages/_scitex_container_subprocess_coverage.pth`. Nothing in this
release deletes it — deliberately, since removing it from `conftest` would
mean this code still mutates site-packages, which is the practice being
retired. Delete it once per environment, or let the next image rebuild clear
it:

```
rm -f "$(python -c 'import sysconfig;print(sysconfig.get_paths()["purelib"])')/_scitex_container_subprocess_coverage.pth"
```

## [0.4.1]

### Fixed

- **The subprocess-coverage `.pth` shim printed a traceback from every Python
  process on the machine.** It opened with an unconditional `import coverage`,
  and a `.pth` runs at interpreter startup inside `site` — before any
  application code exists to catch anything. On an interpreter without
  coverage installed, `site` printed a `ModuleNotFoundError` traceback to
  stderr and carried on. Every command in every container carried it; one
  `curl | python3` emitted four tracebacks before two lines of real output.

  The cost was never the noise. It is that people learn to skim past stderr,
  which is precisely where the next real error appears.

  The shim now checks `COVERAGE_PROCESS_START` **first** and only then imports
  coverage, guarded:

  ```python
  import os
  if os.environ.get('COVERAGE_PROCESS_START'):
      try:
          import coverage
      except ImportError:
          pass
      else:
          coverage.process_startup()
  ```

  Ordering the env check before the import is not just a tidier spelling of
  the guard: a non-test process now imports *nothing*, rather than paying for
  a coverage import it was never going to use. A `.pth` should be the cheapest
  and quietest thing in the process.

  Fixed in the GENERATOR (`tests/conftest.py::_ensure_subprocess_coverage_shim`),
  which rewrites the artifact whenever its content differs — so the file is
  corrected on the next test run rather than needing a manual edit. Existing
  installs keep the old shim until then.

## [0.4.0]

### Added

- **`build_reproducible()` / `verify_roundtrip()` accept `cwd`** — the build
  context apptainer resolves a recipe's relative `%files` sources and
  `From: ./<other>.sif` layer references against. Forwarded to *both* the
  rough build and the verify rebuild, so the replay resolves the same staged
  inputs the rough build did.

  Without it the round-trip was **unreachable** for any consumer whose recipe
  reads from a staged build context rather than from the containers dir: the
  relative `%files` do not exist relative to `root`, and apptainer FATALs
  before running a line of `%post`. That was the entire reason this
  round-trip shipped with no callers — `scitex-agent-container` stages its
  own source tree beside the `.def` so the SIF pins the source that shipped
  the recipe, and could not call in.

- **`_store.publish()`** — publishes a build through *both* stable symlinks
  (the inner `<layer>/<layer>.sif` boot path and the top-level
  `<layer>.sif`). `_build._publish_atomic` now delegates to it, so the plain
  build and the reproducible round-trip publish identically.

### Fixed

- **`build_reproducible` left the boot symlink stale.** It published via
  `point_latest`, which writes only the TOP-level link, so a consumer that
  boots off the inner `<layer>/<layer>.sif` kept resolving the PREVIOUS
  build while the store advertised the new one — a reproducible build nobody
  ran. It now publishes through `_store.publish`.

- **The recipe snapshot could describe a build that never finished.**
  `_build` copied the `.def` beside the artifact at build START while writing
  `.def-hash` only on SUCCESS, so an interrupted or failing build left a
  snapshot permanently disagreeing with the hash next to it. (Measured on a
  live host 2026-08-12: the `.def` hashed `b7564978…`, `.def-hash` said
  `47c7bbfc…`, and the live SIF was neither.) Both are now written together,
  on success; a failed build leaves the previous build's pair intact.

- **Auto-freeze is artifact-scoped.** After a successful build the version
  set is captured to `<image_dir>/<name>-<ts>.lock` via `capture_lock`,
  replacing the three fixed-name files (`requirements-lock.txt` /
  `dpkg-lock.txt` / `node-lock.txt`) written at the containers ROOT. That
  layout had three faults: a second layer's build overwrote the first
  layer's record (nothing tied a lock to the SIF it described); `freeze`
  execs without `--cleanenv --no-home`, so apptainer auto-mounted `$HOME`
  and `pip freeze` captured the HOST environment; and root-level fixed names
  outlived every retention sweep. `<name>-<ts>.lock` is host-isolated and is
  exactly the path `_store._remove_build` already prunes. The explicit
  `container freeze` verb and `_freeze.freeze` itself are unchanged.

### Changed

- The use-time gate (`check_verified`, `VerifyStatus`, `VerifyError`) moved
  from `_reproducible` into a new `_verify_gate` module — the read side, run
  on every image use, split from the write side that runs once per build.
  Re-exported from `_reproducible`, so every existing import still resolves.

## [0.3.0]

### Added

- `apptainer.build()` is now the SSOT for **safe SIF builds**: it builds
  into a fresh timestamped `<name>/<name>-<ts>.sif` and, on success,
  atomically repoints two stable symlinks (temp symlink + `os.replace`,
  via the new `_store.atomic_symlink` primitive) — the inner
  `<name>/<name>.sif` (the path consumers boot from) and the top-level
  `<name>.sif` (for cross-layer `From: ./<name>.sif`). A live image is
  never overwritten in place; a failed build leaves the prior symlinks
  and their targets intact.
- `build(..., cwd=...)`: explicit build context — the directory apptainer
  resolves the recipe's relative `%files` and `From: ./<other>.sif`
  against — settable independently of `output_dir` (defaults to
  `output_dir`, fully back-compatible).
- `build(..., retain=N)`: keep the last N *previous* timestamped SIFs for
  rollback (the live build is always kept). Defaults to the image
  config's `retain`; reuses `_store.prune`.
- `_store.atomic_symlink(link, rel_target)`: reusable atomic symlink-swap
  primitive; `point_latest` now builds on it.

### Changed

- A successful SIF `build()` returns the resolved real timestamped SIF
  (`<name>-<ts>.sif`); `<name>/<name>.sif` and `<name>.sif` are stable
  symlinks pointing at it. Consumers booting from the inner
  `<name>/<name>.sif` path are unaffected.

## [0.1.10]

- Initial CHANGELOG entry — see git log for prior history.

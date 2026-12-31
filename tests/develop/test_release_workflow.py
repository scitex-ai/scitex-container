"""Regression tests for the tag-driven release workflow."""

from pathlib import Path

import yaml

WORKFLOW = Path(".github/workflows/pypi-publish-and-github-release-on-tag.yml")


def _workflow() -> dict:
    # PyYAML's YAML 1.1 resolver treats the unquoted key ``on`` as True. That
    # does not affect the jobs inspected by these regression tests.
    return yaml.safe_load(WORKFLOW.read_text())


def test_release_jobs_do_not_depend_on_legacy_runner_state():
    # Arrange
    text = WORKFLOW.read_text()
    workflow = _workflow()

    # Act
    legacy_tokens = (
        "SCITEX_CI_APPTAINER",
        "SCITEX_CI_SIF",
        "exec-in-sif.sh",
        "vars.CI_RUNS_ON",
    )
    release_runners = {job["runs-on"] for job in workflow["jobs"].values()}

    # Assert
    assert all(token not in text for token in legacy_tokens) and release_runners == {
        "ubuntu-24.04"
    }


def test_release_publish_remains_gated_by_tests_and_build():
    # Arrange
    jobs = _workflow()["jobs"]

    # Act
    dependencies = {
        "build": {jobs["build"]["needs"]},
        "inspect": {jobs["inspect"]["needs"]},
        "install": set(jobs["install"]["needs"]),
        "publish": set(jobs["publish"]["needs"]),
        "github-release": set(jobs["github-release"]["needs"]),
    }
    proof = next(
        step
        for step in jobs["prove"]["steps"]
        if "actions/runs?head_sha=" in step.get("run", "")
    )
    publish_action = jobs["publish"]["steps"][-1]["uses"].split("@", 1)[0]

    # Assert
    assert (
        dependencies
        == {
            "build": {"prove"},
            "inspect": {"build"},
            "install": {"build", "inspect"},
            "publish": {"prove", "build", "inspect", "install"},
            "github-release": {"prove", "build", "inspect", "publish"},
        }
        and all(jobs[name].get("if") is None for name in dependencies)
        and not jobs["prove"].get("continue-on-error")
        and not proof.get("continue-on-error")
        and proof.get("if") is None
        and "if bad or missing:" in proof["run"]
        and 'sys.exit(f"not green:' in proof["run"]
        and publish_action == "pypa/gh-action-pypi-publish"
    )


def test_manual_rerun_checks_out_requested_existing_tag():
    # Arrange
    jobs = _workflow()["jobs"]

    # Act
    refs = {
        name: step["with"]["ref"]
        for name, job in jobs.items()
        for step in job["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    }
    proof = next(step for step in jobs["prove"]["steps"] if step.get("id") == "commit")
    tag_checks = {
        name: step["env"]["COMMIT"]
        for name in ("publish", "github-release")
        for step in jobs[name]["steps"]
        if "commits/refs/tags/$TAG" in step.get("run", "")
        and '= "$COMMIT"' in step["run"]
    }

    # Assert
    assert (
        refs
        == {
            "prove": "refs/tags/${{ inputs.tag || github.ref_name }}",
            "build": "${{ needs.prove.outputs.commit }}",
        }
        and "commit=$(git rev-parse HEAD)" in proof["run"]
        and jobs["prove"]["outputs"]["commit"] == "${{ steps.commit.outputs.commit }}"
        and tag_checks
        == {
            "publish": "${{ needs.prove.outputs.commit }}",
            "github-release": "${{ needs.prove.outputs.commit }}",
        }
    )

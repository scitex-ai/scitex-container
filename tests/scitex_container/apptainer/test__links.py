#!/usr/bin/env python3
# File: tests/scitex_container/apptainer/test__links.py
"""Tests for scitex_container.apptainer._links, with real files and links."""

from __future__ import annotations

import pytest

from scitex_container.apptainer._links import link_into, link_to, linked_paths


@pytest.fixture
def image(tmp_path):
    """A real image file in ``<tmp>/containers/base/``."""
    path = tmp_path / "containers" / "base" / "base-1.sif"
    path.parent.mkdir(parents=True)
    path.write_text("image")
    return path


def test_link_beside_the_image_is_found(image):
    # Arrange
    link = image.parent / "base.sif"
    link.symlink_to(image.name)
    # Act
    found = link_to(image, linked_paths(image.parent))
    # Assert
    assert found == link


def test_link_one_folder_higher_is_found(image):
    # Arrange
    link = image.parent.parent / "base.sif"
    link.symlink_to("base/base-1.sif")
    # Act
    found = link_to(image, linked_paths(image.parent))
    # Assert
    assert found == link


def test_link_one_folder_lower_is_found(image):
    # Arrange
    link = image.parent / "consumer" / "boot.sif"
    link.parent.mkdir()
    link.symlink_to("../base-1.sif")
    # Act
    found = link_to(image, linked_paths(image.parent))
    # Assert
    assert found == link


def test_step_in_the_middle_of_a_chain_is_found(image):
    # Arrange
    middle = image.parent / "middle.sif"
    middle.symlink_to(image.name)
    first = image.parent.parent / "first.sif"
    first.symlink_to("base/middle.sif")
    # Act
    found = link_to(middle, linked_paths(image.parent))
    # Assert
    assert found == first


def test_link_beside_a_linked_folder_is_found(image, tmp_path):
    # Arrange
    front = tmp_path / "front"
    front.mkdir()
    (front / "base").symlink_to(image.parent)
    link = front / "base.sif"
    link.symlink_to("base/base-1.sif")
    # Act
    found = link_to(image, linked_paths(front / "base"))
    # Assert
    assert found == link


def test_links_in_a_circle_come_to_an_end(image):
    # Arrange
    (image.parent / "a").symlink_to("b")
    (image.parent / "b").symlink_to("a")
    # Act
    found = link_to(image, linked_paths(image.parent))
    # Assert
    assert found is None


def test_image_without_a_link_is_free(image):
    # Arrange
    linked = linked_paths(image.parent)
    # Act
    found = link_to(image, linked)
    # Assert
    assert found is None


def test_link_into_a_folder_is_found(image):
    # Arrange
    link = image.parent.parent / "base.sif"
    link.symlink_to("base/base-1.sif")
    # Act
    found = link_into(image.parent, linked_paths(image.parent.parent))
    # Assert
    assert found == link


def test_links_of_a_folder_itself_do_not_count(image):
    # Arrange
    (image.parent / "base.sif").symlink_to(image.name)
    # Act
    found = link_into(image.parent, linked_paths(image.parent.parent))
    # Assert
    assert found is None


def test_missing_folder_has_no_links(tmp_path):
    # Arrange
    missing = tmp_path / "none"
    # Act
    found = linked_paths(missing)
    # Assert
    assert found == {}


# EOF

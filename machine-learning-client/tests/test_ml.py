"""Unit tests for object categorization and furniture filtering."""

import pytest

from categories import CATEGORIES, DEFAULT_CATEGORY, IGNORED, categorize, is_furniture


@pytest.mark.parametrize(
    "label, expected",
    [
        ("chair", "seating"),
        ("couch", "seating"),
        ("bench", "seating"),
        ("bed", "bed"),
        ("dining table", "table"),
        ("tv", "electronics"),
        ("laptop", "desk item"),
        ("keyboard", "desk item"),
        ("mouse", "desk item"),
        ("cell phone", "desk item"),
        ("book", "desk item"),
        ("clock", "decor"),
        ("vase", "decor"),
        ("potted plant", "decor"),
        ("teddy bear", "decor"),
        ("refrigerator", "appliance"),
        ("microwave", "appliance"),
        ("oven", "appliance"),
        ("sink", "fixture"),
        ("toilet", "fixture"),
    ],
)
def test_categorize_known_labels(label, expected):
    """Verify that each supported label maps to the correct category."""
    assert categorize(label) == expected


@pytest.mark.parametrize(
    "label",
    ["unknown", "airplane", "banana", "car", "", None],
)
def test_categorize_unknown_labels(label):
    """Verify that unsupported labels return the default category."""
    assert categorize(label) == DEFAULT_CATEGORY


@pytest.mark.parametrize("label", sorted(CATEGORIES))
def test_is_furniture_supported(label):
    """Verify that all supported objects become stickers."""
    assert is_furniture(label) is True


@pytest.mark.parametrize("label", sorted(IGNORED))
def test_is_furniture_ignored(label):
    """Verify that ignored objects cannot become stickers."""
    assert is_furniture(label) is False


@pytest.mark.parametrize(
    "label",
    ["airplane", "banana", "car", "unknown", "", None],
)
def test_is_furniture_unsupported(label):
    """Verify that unsupported objects cannot become stickers."""
    assert is_furniture(label) is False


def test_ignored_not_in_categories():
    """Verify that ignored labels are excluded from supported categories."""
    assert IGNORED.isdisjoint(CATEGORIES)


def test_default_category():
    """Verify the default category is other."""
    assert DEFAULT_CATEGORY == "other"


@pytest.mark.parametrize("label", ["Chair", "BED", " chair", "chair "])
def test_case_and_whitespace(label):
    """Verify that category matching requires an exact label."""
    assert categorize(label) == DEFAULT_CATEGORY
    assert is_furniture(label) is False

"""Exercise vision.py with synthetic images and no downloaded model weights."""

import base64
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest


@pytest.fixture(scope="module", name="vision")
def load_vision():
    """Load the adjacent ML service even when pytest runs from the repo root."""
    path = Path(__file__).resolve().parents[1] / "vision.py"
    spec = spec_from_file_location("vision", path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(autouse=True)
def mock_image_constructor(vision, monkeypatch):
    """Inspect RGB data without initializing the native MediaPipe runtime."""
    monkeypatch.setattr(vision.mp, "Image", Mock())


@pytest.fixture(name="photo")
def sample_photo():
    """Use a non-square image with different pixel values to expose axis swaps."""
    return np.arange(50 * 100 * 3, dtype=np.uint8).reshape(50, 100, 3)


def test_detector_cache(vision, monkeypatch):
    """Build the detector once with the configured model and thresholds."""
    factory = Mock()
    monkeypatch.setattr(vision, "_DETECTOR", None)
    monkeypatch.setattr(vision.vision.ObjectDetector, "create_from_options", factory)
    assert vision.get_detector() is factory.return_value
    assert vision.get_detector() is factory.return_value
    factory.assert_called_once()
    options = factory.call_args.args[0]
    assert (
        Path(options.base_options.model_asset_path).name == "efficientdet_lite0.tflite"
    )
    assert options.score_threshold == vision.SCORE_THRESHOLD
    assert options.max_results == vision.MAX_RESULTS


def test_segmenter_cache(vision, monkeypatch):
    """Request a category mask and reuse the same segmenter between calls."""
    factory = Mock()
    monkeypatch.setattr(vision, "_SEGMENTER", None)
    monkeypatch.setattr(
        vision.vision.InteractiveSegmenterLegacy, "create_from_options", factory
    )
    assert vision.get_segmenter() is factory.return_value
    assert vision.get_segmenter() is factory.return_value
    factory.assert_called_once()
    options = factory.call_args.args[0]
    assert Path(options.base_options.model_asset_path).name == "magic_touch.tflite"
    assert options.output_category_mask is True


@pytest.mark.parametrize("prefix", ["", "data:image/png;base64,"])
def test_png_round_trip(vision, photo, prefix):
    """A PNG upload preserves every BGR pixel with or without a data URL."""
    encoded = vision.to_png_base64(photo)
    assert base64.b64decode(encoded).startswith(b"\x89PNG\r\n\x1a\n")
    np.testing.assert_array_equal(vision.decode_image(prefix + encoded), photo)


@pytest.mark.parametrize(
    "encoded, reason",
    [
        ("%%%", "not valid base64"),
        ("data:image/png;base64,!", "not valid base64"),
        (base64.b64encode(b"plain text").decode("ascii"), "not an image"),
    ],
)
def test_bad_upload(vision, encoded, reason):
    """Distinguish invalid Base64 from valid Base64 containing non-image data."""
    with pytest.raises(ValueError, match=reason):
        vision.decode_image(encoded)


def test_encoding_failure(vision, photo, monkeypatch):
    """Return None when OpenCV reports an unsuccessful encode."""
    monkeypatch.setattr(vision.cv2, "imencode", Mock(return_value=(False, None)))
    assert vision.to_png_base64(photo) is None

    tiles = list(vision.generate_tiles(photo))
    assert [(x, y) for _, x, y in tiles] == [(0, 0), (40, 0), (0, 20), (40, 20)]
    for tile, x, y in tiles:
        np.testing.assert_array_equal(tile, photo[y : y + 30, x : x + 60])


def test_tiny_tile(vision):
    """Rounding down must never produce an empty tile for a single pixel."""
    pixel = np.zeros((1, 1, 3), dtype=np.uint8)
    for tile, x, y in vision.generate_tiles(pixel):
        assert (x, y) == (0, 0)
        assert tile.shape == (1, 1, 3)


def test_tile_duplicate(vision, photo, monkeypatch):
    """A bed seen again in the bottom-right tile produces one full-photo box."""
    original = {"label": "bed", "confidence": 0.65, "bbox": [43, 24, 58, 39]}
    local = {"label": "bed", "confidence": 0.91, "bbox": [3, 4, 18, 19]}
    detect = Mock(side_effect=[[original], [], [], [], [local]])
    monkeypatch.setattr(vision, "detect_objects", detect)
    assert vision.detect_with_tiles(None, photo) == [
        {"label": "bed", "confidence": 0.91, "bbox": [43, 24, 58, 39]}
    ]


def test_separate_objects(vision):
    """Keep two distinct chairs and a different class at the same coordinates."""
    objects = [
        {"label": "chair", "confidence": 0.95, "bbox": [0, 0, 20, 20]},
        {"label": "chair", "confidence": 0.80, "bbox": [30, 0, 50, 20]},
        {"label": "book", "confidence": 0.75, "bbox": [0, 0, 20, 20]},
    ]
    result = vision.remove_duplicates(objects)
    assert len(result) == 3
    assert all(obj in result for obj in objects)


@pytest.mark.parametrize("threshold, count", [(0.1, 1), (0.5, 2)])
def test_overlap_threshold(vision, threshold, count):
    """Boxes with IoU 1/3 should merge only at the lower threshold."""
    objects = [
        {"label": "bed", "confidence": 0.90, "bbox": [0, 0, 20, 20]},
        {"label": "bed", "confidence": 0.60, "bbox": [10, 0, 30, 20]},
    ]
    assert vision.remove_duplicates(objects, iou_threshold=threshold) == objects[:count]


@pytest.mark.parametrize(
    "box, expected, edges",
    [
        ([10, 10, 50, 30], (8, 9, 52, 31), ()),
        ([1, 1, 41, 21], (0, 0, 43, 22), ("left", "top")),
        ([59, 29, 99, 49], (57, 28, 100, 50), ("right", "bottom")),
        ([0, 0, 100, 50], (0, 0, 100, 50), ("left", "top", "right", "bottom")),
    ],
)
def test_crop_geometry(vision, photo, box, expected, edges):
    """Clip padding to the image and report the correct photo edges."""
    assert vision.padded_box(photo.shape, box) == expected
    assert set(vision.crop_edges(photo, box)) == set(edges)
    x1, y1, x2, y2 = expected
    np.testing.assert_array_equal(vision.crop_item(photo, box), photo[y1:y2, x1:x2])


def test_segment_point(vision):
    """Send a normalized keypoint and select only category zero."""
    segmenter = Mock()
    mask = segmenter.segment.return_value.category_mask
    mask.numpy_view.return_value = np.array([[0, 1], [2, 0]], dtype=np.uint8)
    image = object()
    selected = vision.segment_point(segmenter, image, 0.3, 0.7)
    passed_image, roi = segmenter.segment.call_args.args
    assert passed_image is image
    assert (roi.keypoint.x, roi.keypoint.y) == pytest.approx((0.3, 0.7))
    np.testing.assert_array_equal(selected, [[True, False], [False, True]])


def test_border_coverage(vision):
    """Ignore actual photo edges when deciding whether a mask is background."""
    mask = np.zeros((4, 6), dtype=bool)
    mask[0, 1:5] = True
    assert vision.border_coverage(mask) == pytest.approx(4 / 20)
    assert vision.border_coverage(mask, ("top",)) == 0
    assert vision.border_coverage(mask, ("left", "right", "top", "bottom")) == 0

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

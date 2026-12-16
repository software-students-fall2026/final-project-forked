"""Exercise vision.py with synthetic images and no downloaded model weights."""

import base64
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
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


def test_tile_pixels_and_offsets(vision, photo):
    """Check the four overlapping tiles against the original photo."""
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


def test_mask_cleanup(vision):
    """Fill an interior hole, retain the item and discard a tiny stray patch."""
    mask = np.zeros((60, 60), dtype=bool)
    mask[10:40, 10:40] = True
    mask[20:30, 20:30] = False
    mask[50:52, 50:52] = True
    cleaned = vision.clean_mask(mask)
    assert cleaned.dtype == np.bool_
    assert cleaned[10:40, 10:40].all()
    assert not cleaned[50:52, 50:52].any()
    assert not cleaned[0, 0]


def test_grid_union(vision, photo, monkeypatch):
    """Combine valid pieces and reject oversized masks and background borders."""
    left = np.zeros(photo.shape[:2], dtype=bool)
    left[10:30, 10:30] = True
    right = np.zeros_like(left)
    right[10:30, 60:80] = True
    border = np.zeros_like(left)
    border[0, :] = True
    large = np.ones_like(left)
    large[[0, -1], :] = False
    large[:, [0, -1]] = False
    point = Mock(side_effect=[left, right, border] + [large] * 6)
    monkeypatch.setattr(vision, "segment_point", point)
    result = vision.sticker_mask(None, photo)
    assert point.call_count == 9
    np.testing.assert_array_equal(result, left | right)


def test_grid_fallback(vision, photo, monkeypatch):
    """Retry the center point if every grid mask is rejected."""
    background = np.ones(photo.shape[:2], dtype=bool)
    center = np.zeros_like(background)
    center[10:30, 40:60] = True
    point = Mock(side_effect=[background] * 9 + [center])
    monkeypatch.setattr(vision, "segment_point", point)
    np.testing.assert_array_equal(vision.sticker_mask(None, photo), center)
    assert point.call_count == 10
    assert point.call_args.args[-2:] == (0.5, 0.5)


def test_sticker_transparency(vision, photo, monkeypatch):
    """Preserve color channels and transparency through PNG encoding."""
    mask = np.zeros(photo.shape[:2], dtype=bool)
    mask[10:40, :30] = True
    select = Mock(return_value=mask)
    monkeypatch.setattr(vision, "sticker_mask", select)
    sticker = vision.make_sticker(None, photo, ("left",))
    select.assert_called_once_with(None, photo, ("left",))
    np.testing.assert_array_equal(sticker[..., :3], photo)
    np.testing.assert_array_equal(sticker[..., 3], mask.astype(np.uint8) * 255)
    png = base64.b64decode(vision.to_png_base64(sticker))
    decoded = vision.cv2.imdecode(
        np.frombuffer(png, np.uint8), vision.cv2.IMREAD_UNCHANGED
    )
    np.testing.assert_array_equal(decoded, sticker)


def test_rgb_conversion(vision, photo):
    """Convert even a noncontiguous crop to MediaPipe RGB."""
    crop = photo[:, ::2]
    converted = vision.to_mp_image(crop)
    assert converted is vision.mp.Image.return_value
    arguments = vision.mp.Image.call_args.kwargs
    assert arguments["image_format"] == vision.mp.ImageFormat.SRGB
    assert arguments["data"].flags.c_contiguous
    np.testing.assert_array_equal(arguments["data"], crop[..., ::-1])


def test_detection_format(vision, photo):
    """Convert width and height to endpoint coordinates and round the score."""
    detector = Mock()
    detector.detect.return_value.detections = [
        SimpleNamespace(
            bounding_box=SimpleNamespace(origin_x=12, origin_y=5, width=20, height=9),
            categories=[SimpleNamespace(category_name="bed", score=0.8357)],
        )
    ]
    assert vision.detect_objects(detector, photo) == [
        {"label": "bed", "confidence": 0.836, "bbox": [12, 5, 32, 14]}
    ]


def test_no_detections(vision, photo):
    """An empty photo result stays empty across all five passes."""
    detector = Mock()
    detector.detect.return_value.detections = []
    assert vision.detect_with_tiles(detector, photo) == []
    assert detector.detect.call_count == 5

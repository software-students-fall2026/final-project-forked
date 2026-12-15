"""Test the ML Flask routes and sticker fallback without MongoDB or model files."""

import sys
from datetime import timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest
from bson import ObjectId


@pytest.fixture(name="service")
def load_service(monkeypatch):
    """Load the ML client with real categories and isolated database and vision mocks."""
    root = Path(__file__).resolve().parents[1]
    monkeypatch.syspath_prepend(str(root))
    monkeypatch.setitem(sys.modules, "db", Mock())
    monkeypatch.setitem(sys.modules, "vision", Mock())

    spec = spec_from_file_location("client", root / "client.py")
    module = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "client", module)
    spec.loader.exec_module(module)
    module.app.config["TESTING"] = True
    module.decode_image.return_value = np.zeros((40, 80, 3), dtype=np.uint8)
    module.detect_with_tiles.return_value = []
    return module


@pytest.fixture(name="api")
def flask_client(service):
    """Send requests directly to Flask without starting a server."""
    return service.app.test_client()


def test_health(api):
    """The health endpoint reports that the service is running."""
    response = api.get("/health")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_categories(api, service):
    """The editor receives sorted unique categories including the fallback."""
    response = api.get("/categories")
    assert response.status_code == 200
    expected = sorted(set(service.CATEGORIES.values()) | {"other"})
    assert response.get_json() == {"categories": expected}


@pytest.mark.parametrize(
    "body", [{}, {"image": []}, {"image": "photo"}, {"image": None}]
)
def test_invalid_image_list(api, service, body):
    """Reject an absent or malformed image list before loading the model."""
    response = api.post("/predict", json=body)
    assert response.status_code == 400
    assert "non-empty list" in response.get_json()["error"]
    service.decode_image.assert_not_called()
    service.get_detector.assert_not_called()
    service.get_db.assert_not_called()


@pytest.mark.parametrize("error", [ValueError("bad image"), TypeError("bad type")])
def test_invalid_second_image(api, service, error):
    """A decoding failure in a batch prevents saving even the first image."""
    service.decode_image.side_effect = [service.decode_image.return_value, error]
    response = api.post("/predict", json={"image": ["first", "invalid"]})
    assert response.status_code == 400
    assert response.get_json() == {"error": str(error)}
    service.get_db.assert_not_called()


def test_prediction_document(api, service):
    """Save two chairs together, skip the person and preserve original predictions."""
    first = {"label": "chair", "bbox": [1, 2, 10, 20], "confidence": 0.91}
    second = {"label": "chair", "bbox": [40, 5, 70, 35], "confidence": 0.82}
    service.detect_with_tiles.return_value = [first, {"label": "person"}, second]
    service.crop_item.return_value = np.ones((8, 8, 3), dtype=np.uint8)
    service.make_sticker.return_value = np.ones((8, 8, 4), dtype=np.uint8)
    service.to_png_base64.side_effect = ["first-png", "second-png"]

    payload = {"image": ["photo"], "user_id": "user1", "room_id": "room1"}
    response = api.post("/predict", json=payload)
    assert response.status_code == 200
    (items,) = response.get_json()["results"]
    assert len(items) == 2
    assert len({item["id"] for item in items}) == 2
    for item, original, png in zip(items, [first, second], ["first-png", "second-png"]):
        assert ObjectId.is_valid(item["id"])
        assert item["detected"] == original
        assert item["category"] == "seating"
        assert item["source"] == "model"
        assert item["image"] == png
        for key, value in original.items():
            assert item[key] == value

    insert = service.get_db.return_value.predictions.insert_one
    insert.assert_called_once()
    document = insert.call_args.args[0]
    assert document["items"] == items
    assert document["user_id"] == "user1"
    assert document["room_id"] == "room1"
    assert document["image_size"] == [80, 40]
    assert document["created_at"].tzinfo == timezone.utc


def test_multiple_photos(api, service):
    """Keep each photo separate, including a photo with no detections."""
    service.decode_image.side_effect = [
        np.zeros((10, 20, 3), dtype=np.uint8),
        np.zeros((30, 50, 3), dtype=np.uint8),
    ]
    bed = {"label": "bed", "bbox": [1, 1, 15, 8], "confidence": 0.88}
    service.detect_with_tiles.side_effect = [[bed], []]
    service.sticker_png = Mock(return_value="bed-png")
    response = api.post("/predict", json={"image": ["one", "two"]})
    assert response.status_code == 200
    first, second = response.get_json()["results"]
    assert len(first) == 1
    assert first[0]["label"] == "bed"
    assert second == []

    insert = service.get_db.return_value.predictions.insert_one
    documents = [call.args[0] for call in insert.call_args_list]
    assert [doc["image_size"] for doc in documents] == [[20, 10], [50, 30]]
    assert [doc["items"] for doc in documents] == [first, second]


def test_empty_crop(service):
    """Skip segmentation when the crop contains no pixels."""
    crop = np.empty((0, 0, 3), dtype=np.uint8)
    assert service.sticker_png(None, crop) is None
    service.make_sticker.assert_not_called()
    service.to_png_base64.assert_not_called()


@pytest.mark.parametrize("error", [ValueError("bad mask"), RuntimeError("failed")])
def test_segmentation_error(service, error):
    """Encode the original crop when segmentation fails."""
    crop = np.ones((4, 4, 3), dtype=np.uint8)
    service.make_sticker.side_effect = error
    service.to_png_base64.return_value = "plain"
    assert service.sticker_png(None, crop) == "plain"
    service.to_png_base64.assert_called_once_with(crop)


@pytest.mark.parametrize("alpha", [0, 255])
def test_sticker_mask(service, alpha):
    """Use the segmented image only when its alpha channel has visible pixels."""
    crop = np.ones((4, 4, 3), dtype=np.uint8)
    sticker = np.ones((4, 4, 4), dtype=np.uint8)
    sticker[..., 3] = alpha
    service.make_sticker.return_value = sticker
    service.to_png_base64.return_value = "png"
    segmenter = object()
    edges = ("left",)
    assert service.sticker_png(segmenter, crop, edges) == "png"
    service.make_sticker.assert_called_once_with(segmenter, crop, edges)
    assert service.to_png_base64.call_args.args[0] is (sticker if alpha else crop)

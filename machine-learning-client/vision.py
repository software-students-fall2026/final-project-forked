"""Find objects in a room photo with MediaPipe."""

import base64
import binascii
from pathlib import Path
from collections import defaultdict

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision
from mediapipe.tasks.python.components.containers.keypoint import NormalizedKeypoint

MODEL_DIR = Path(__file__).parent / "models"
SCORE_THRESHOLD = 0.35
MAX_RESULTS = 25

_DETECTOR = None
_SEGMENTER = None


def load_detector():
    """Load the MediaPipe object detector from models/."""
    return vision.ObjectDetector.create_from_options(
        vision.ObjectDetectorOptions(
            base_options=BaseOptions(
                model_asset_path=str(MODEL_DIR / "efficientdet_lite0.tflite")
            ),
            score_threshold=SCORE_THRESHOLD,
            max_results=MAX_RESULTS,
        )
    )


def get_detector():
    """Load the detector on first use and reuse it afterwards."""
    global _DETECTOR  # pylint: disable=global-statement
    if _DETECTOR is None:
        _DETECTOR = load_detector()
    return _DETECTOR


ROI = vision.InteractiveSegmenterLegacyRegionOfInterest


def load_segmenter():
    """Load the MediaPipe interactive segmenter from models/."""
    return vision.InteractiveSegmenterLegacy.create_from_options(
        vision.InteractiveSegmenterLegacyOptions(
            base_options=BaseOptions(
                model_asset_path=str(MODEL_DIR / "magic_touch.tflite")
            ),
            output_category_mask=True,
        )
    )


def make_sticker(segmenter, crop):
    """Return a BGRA crop where everything except the item is transparent."""
    roi = ROI(format=ROI.Format.KEYPOINT, keypoint=NormalizedKeypoint(0.5, 0.5))
    mask = segmenter.segment(to_mp_image(crop), roi).category_mask.numpy_view()
    # In the category mask, 0 is the selected item and other values are background.
    alpha = np.where(mask == 0, 255, 0).astype(np.uint8)
    return np.dstack([crop, alpha])


def get_segmenter():
    """Load the segmenter on first use and reuse it afterwards."""
    global _SEGMENTER  # pylint: disable=global-statement
    if _SEGMENTER is None:
        _SEGMENTER = load_segmenter()
    return _SEGMENTER


def decode_image(encoded):
    """Base64 (optionally a data URL) to a BGR image. ValueError if invalid."""
    if "," in encoded and encoded.startswith("data:"):
        encoded = encoded.split(",", 1)[1]
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("image is not valid base64") from exc
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("data is not an image")
    return image


def to_mp_image(bgr):
    """BGR numpy image to a MediaPipe RGB image."""
    rgb = np.ascontiguousarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
    return mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)


def detect_objects(detector, bgr):
    """Return [{label, confidence, bbox: [x1, y1, x2, y2]}, ...]."""
    result = detector.detect(to_mp_image(bgr))
    found = []
    for detection in result.detections:
        box = detection.bounding_box
        best = detection.categories[0]
        found.append(
            {
                "label": best.category_name,
                "confidence": round(float(best.score), 3),
                "bbox": [
                    box.origin_x,
                    box.origin_y,
                    box.origin_x + box.width,
                    box.origin_y + box.height,
                ],
            }
        )
    return found


def generate_tiles(image):
    """Generate four overlapping sections of an image."""
    height, width = image.shape[:2]

    tile_width = max(1, int(width * 0.6))
    tile_height = max(1, int(height * 0.6))

    for y in (0, height - tile_height):
        for x in (0, width - tile_width):
            tile = image[
                y : y + tile_height,
                x : x + tile_width,
            ]

            yield tile, x, y


def detect_with_tiles(detector, image):
    """Detect objects using the full image and overlapping crops."""
    detections = detect_objects(detector, image)

    for tile, offset_x, offset_y in generate_tiles(image):
        tile_detections = detect_objects(detector, tile)

        for obj in tile_detections:
            x1, y1, x2, y2 = obj["bbox"]

            obj["bbox"] = [
                x1 + offset_x,
                y1 + offset_y,
                x2 + offset_x,
                y2 + offset_y,
            ]

            detections.append(obj)

    return remove_duplicates(detections)


def remove_duplicates(detections, iou_threshold=0.3):
    """Remove overlapping detections of the same object class."""
    grouped = defaultdict(list)
    filtered = []

    for obj in detections:
        grouped[obj["label"]].append(obj)

    for objects in grouped.values():
        boxes = []
        scores = []

        for obj in objects:
            x1, y1, x2, y2 = obj["bbox"]

            boxes.append([x1, y1, x2 - x1, y2 - y1])
            scores.append(obj["confidence"])

        indices = cv2.dnn.NMSBoxes(
            boxes,
            scores,
            score_threshold=0.0,
            nms_threshold=iou_threshold,
        )

        for index in np.asarray(indices).flatten():
            filtered.append(objects[index])

    return filtered


def crop_item(bgr, bbox, pad=0.05):
    """Cut an item out of the photo using its bounding box, with a little padding."""
    h, w = bgr.shape[:2]
    x1, y1, x2, y2 = bbox
    px, py = int((x2 - x1) * pad), int((y2 - y1) * pad)
    x1, y1 = max(0, x1 - px), max(0, y1 - py)
    x2, y2 = min(w, x2 + px), min(h, y2 + py)
    return bgr[y1:y2, x1:x2]


def to_png_base64(image):
    """Encode an image as a base64 PNG string, or None if encoding fails."""
    ok, buf = cv2.imencode(".png", image)
    return base64.b64encode(buf).decode("ascii") if ok else None
